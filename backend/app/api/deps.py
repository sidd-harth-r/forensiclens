"""
FastAPI dependency injection utilities.

Enforces case isolation, identifier validation, and safe resource cleanup.
"""

from __future__ import annotations

import hmac
import os
import sqlite3
from pathlib import Path
from typing import Generator, Optional

from fastapi import Header, HTTPException, status

from app.cases.database import close_case_db, open_case_db, open_case_db_readonly
from app.config import (
    SAFE_ID_REGEX,
    get_api_token,
    get_cases_dir,
    get_legal_kb_path,
    is_auth_required,
)
from app.legal.schema import get_legal_kb_connection


def is_production_mode() -> bool:
    """Return True if running in production mode where dev headers are strictly prohibited."""
    env = os.environ.get("ENVIRONMENT", os.environ.get("FORENSICLENS_ENV", "development")).lower()
    return env in ("production", "prod")


def _extract_bearer_or_custom_token(
    authorization: Optional[str],
    x_forensiclens_token: Optional[str],
) -> Optional[str]:
    """Extract token from Authorization Bearer header or X-ForensicLens-Token header."""
    if x_forensiclens_token and x_forensiclens_token.strip():
        return x_forensiclens_token.strip()
    if authorization and authorization.strip():
        parts = authorization.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    return None


def require_api_auth(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_forensiclens_token: Optional[str] = Header(default=None, alias="X-ForensicLens-Token"),
) -> Optional[str]:
    """
    Enforce local authentication token verification on case-bound endpoints.

    Security behavior:
    - In production mode (`is_production_mode() == True`): strictly fails closed.
      If `FORENSICLENS_API_TOKEN` is unset, raises HTTP 503 Service Unavailable.
      If token is missing or invalid, raises HTTP 401/403.
    - In development mode: when `FORENSICLENS_API_TOKEN` or `REQUIRE_AUTH=true` is set,
      enforces constant-time HMAC verification against `Authorization: Bearer <token>`
      or `X-ForensicLens-Token`. When unset in local dev mode, allows local UI workflows.
    """
    if not is_auth_required():
        return "dev-local"

    expected = get_api_token()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication misconfiguration: FORENSICLENS_API_TOKEN must be configured in production.",
        )

    supplied = _extract_bearer_or_custom_token(authorization, x_forensiclens_token)
    if not supplied:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: provide Authorization Bearer token or X-ForensicLens-Token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid authentication token.",
        )

    return "authenticated-token"


def validate_identifier(ident: str, name: str = "identifier") -> str:
    """Validate identifier contains only safe alphanumeric/hyphen/underscore characters."""
    if not ident or not SAFE_ID_REGEX.match(ident) or ".." in ident:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {name} format: must be alphanumeric, hyphen, or underscore without path traversal.",
        )
    return ident


def get_current_examiner(
    x_examiner_id: Optional[str] = Header(default=None, alias="X-Examiner-Id"),
) -> str:
    """
    Return the authenticated examiner principal ID.

    SECURITY ARCHITECTURE & FAIL-CLOSED ENFORCEMENT:
    - The current development-only `X-Examiner-Id` header mechanism is NOT production
      authentication. It is strictly scoped to local testing and isolated development environments.
    - Production operations are strictly fail-closed: When `is_production_mode()` is True,
      this dependency rejects all caller-supplied identity headers with HTTP 403 Forbidden.
    - Production deployments require an external authenticated identity provider (e.g.,
      OIDC/OAuth2 proxy, mutual TLS, or verified gateway session) that authenticates the user
      before request handling. Caller-controlled headers must never be trusted in production.
    - Implicit fallbacks ('system', 'anonymous') are permanently disabled and raise
      HTTP 401 Unauthorized or HTTP 400 Bad Request.
    """
    if not x_examiner_id or not x_examiner_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: Examiner identity must be provided.",
        )

    if is_production_mode():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Header-based examiner authentication is disabled in production environments. An authenticated identity provider is required.",
        )

    examiner = validate_identifier(x_examiner_id.strip(), "examiner_id")
    if examiner.lower() in ("system", "anonymous", "none"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reserved or unauthenticated identity cannot be used for human examiner operations.",
        )
    return examiner


def get_examiner_token_map() -> dict[str, str]:
    """
    Parse server-configured examiner credentials from `FORENSICLENS_EXAMINER_TOKENS`.

    Expected format: comma-separated `examiner_id:secret` pairs
    (e.g. `EXAMINER-LEAD:secret1,EXAMINER-REVIEWER:secret2`).
    """
    raw = os.environ.get("FORENSICLENS_EXAMINER_TOKENS", "").strip()
    if not raw:
        return {}

    token_map: dict[str, str] = {}
    for entry in raw.split(","):
        item = entry.strip()
        if not item or ":" not in item:
            continue
        examiner_id, secret = item.split(":", 1)
        examiner_id = examiner_id.strip()
        secret = secret.strip()
        if not examiner_id or not secret:
            continue
        if not SAFE_ID_REGEX.match(examiner_id) or examiner_id.lower() in ("system", "anonymous", "none"):
            continue
        token_map[examiner_id] = secret
    return token_map


def require_verified_examiner(
    x_examiner_token: Optional[str] = Header(default=None, alias="X-Examiner-Token"),
    x_examiner_id: Optional[str] = Header(default=None, alias="X-Examiner-Id"),
) -> str:
    """
    Authenticate an examiner using a server-verifiable credential (`X-Examiner-Token`).

    `X-Examiner-Id` is never trusted as proof of identity; if supplied alongside a valid
    credential, any mismatch with the credential's bound examiner ID is rejected with HTTP 403.
    Fails closed when `FORENSICLENS_EXAMINER_TOKENS` is unset or in production mode.
    """
    if is_production_mode():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Credential-header examiner authentication is disabled in production environments without an authenticated identity provider.",
        )

    token_map = get_examiner_token_map()
    if not token_map:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Privacy re-identification examiner credentials are not configured (FORENSICLENS_EXAMINER_TOKENS).",
        )

    if not x_examiner_token or not x_examiner_token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: Examiner credential (X-Examiner-Token) must be provided.",
        )

    provided_token = x_examiner_token.strip()
    matched_examiner: Optional[str] = None
    for examiner_id, secret in token_map.items():
        if hmac.compare_digest(provided_token, secret):
            matched_examiner = examiner_id

    if not matched_examiner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid examiner credential.",
        )

    if x_examiner_id is not None and x_examiner_id.strip():
        if x_examiner_id.strip() != matched_examiner:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Examiner identity header does not match authenticated examiner credential.",
            )

    return matched_examiner


def get_verified_case_dir(case_id: str) -> Path:
    """
    Ensure the case ID is valid and the case directory and database exist.

    Raises 400 on malformed ID, 404 if case does not exist.
    """
    validate_identifier(case_id, "case_id")
    cases_dir = get_cases_dir()
    case_dir = cases_dir / case_id
    db_path = case_dir / "case.db"

    if not db_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forensic case '{case_id}' does not exist.",
        )

    return case_dir


def get_case_connection(case_id: str) -> Generator[sqlite3.Connection, None, None]:
    """
    Open an isolated SQLite connection for the specified case.

    Guarantees the connection is closed when the HTTP request finishes.

    FastAPI runs this sync generator's setup and teardown, and the sync
    endpoint that consumes it, on (possibly different) threadpool workers.
    The connection is owned by this single request and used strictly
    sequentially across those steps, so the sqlite3 thread-affinity check is
    relaxed for this connection only (see ``open_case_db``).
    """
    case_dir = get_verified_case_dir(case_id)
    db_path = case_dir / "case.db"

    conn = open_case_db(db_path, check_same_thread=False)
    try:
        yield conn
    finally:
        close_case_db(conn)


def get_readonly_case_connection(case_id: str) -> Generator[sqlite3.Connection, None, None]:
    """
    Open an isolated, read-only SQLite connection (PRAGMA query_only = ON) for the specified case.

    Guarantees evidence immutability during retrieval and verification operations.
    Request-scoped like ``get_case_connection``, so the thread-affinity check is
    relaxed for the same reason.
    """
    case_dir = get_verified_case_dir(case_id)
    db_path = case_dir / "case.db"

    conn = open_case_db_readonly(db_path, check_same_thread=False)
    try:
        yield conn
    finally:
        close_case_db(conn)


def get_legal_db_connection() -> Generator[sqlite3.Connection, None, None]:
    """
    Open an isolated, read-only SQLite connection to the global legal knowledge base.

    Guarantees query_only=ON so statutory corpus cannot be mutated during requests.
    Raises 503 if database file does not exist, 500 on database error.
    """
    db_path = get_legal_kb_path()
    if not db_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Legal knowledge base database not found at {db_path}.",
        )
    try:
        conn = get_legal_kb_connection(db_path, read_only=True)
    except sqlite3.DatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to open legal knowledge base database: {exc}",
        )
    try:
        yield conn
    finally:
        conn.close()
