"""
Tests for Milestone 7 Privacy & Pseudonymization Gateway (FR-30):
- L0 confirmation safeguard and L1-L3 redaction tiers
- Case-consistent deterministic token vault encrypted at rest (HMAC + CTR)
- Vault tamper & cross-case isolation checks
- Authorized vs unauthorized re-identification
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.privacy import (
    PseudonymizeRequest,
    ReidentifyRequest,
    UpdatePrivacyConfigRequest,
    get_privacy_config,
    pseudonymize_case_text,
    reidentify_case_text,
    update_privacy_config,
)
from app.cases.database import close_case_db, initialize_case_db
from app.privacy.gateway import PrivacyGateway
from app.privacy.vault import CasePrivacyVault


@pytest.fixture
def privacy_case(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    case_id = "CASE-PRIV-01"
    case_dir = cases_dir / case_id
    case_dir.mkdir(parents=True)
    db_path = case_dir / "case.db"
    conn = initialize_case_db(db_path, case_id, "Privacy Gateway Case")

    yield {"case_id": case_id, "case_dir": case_dir, "conn": conn}
    close_case_db(conn)


def test_l0_confirmation_and_config_persistence(privacy_case):
    case_id = privacy_case["case_id"]
    conn = privacy_case["conn"]

    default_cfg = get_privacy_config(case_id=case_id, conn=conn)
    assert default_cfg["level"] == "L2"

    with pytest.raises(HTTPException) as exc:
        update_privacy_config(
            case_id=case_id,
            payload=UpdatePrivacyConfigRequest(level="L0", confirmL0=False),
            conn=conn,
        )
    assert exc.value.status_code == 400

    l0_cfg = update_privacy_config(
        case_id=case_id,
        payload=UpdatePrivacyConfigRequest(level="L0", confirmL0=True),
        conn=conn,
    )
    assert l0_cfg["level"] == "L0"
    assert l0_cfg["l0ConfirmedAt"] is not None


def test_l0_through_l3_masking_and_case_consistent_reidentification(privacy_case, monkeypatch):
    case_id = privacy_case["case_id"]
    case_dir = privacy_case["case_dir"]
    conn = privacy_case["conn"]

    sample = (
        "Failed password for alice from 8.8.8.8 internal 10.0.0.5 "
        "email alice@corp.example phone +91-9876543210 PAN ABCDE1234F password=TopSecretValue!"
    )

    # L0 leaves unredacted
    raw_out, meta0 = PrivacyGateway("L0").pseudonymize_text(sample, case_id=case_id, case_dir=case_dir)
    assert raw_out == sample
    assert meta0["redactionsApplied"] == 0

    # L1 masks PII/secrets but leaves internal/public IP & username for triage
    l1_out, meta1 = PrivacyGateway("L1").pseudonymize_text(sample, case_id=case_id, case_dir=case_dir)
    assert "alice@corp.example" not in l1_out
    assert "TopSecretValue!" not in l1_out
    assert "ABCDE1234F" not in l1_out
    assert "9876543210" not in l1_out
    assert "8.8.8.8" in l1_out
    assert meta1["redactionsApplied"] >= 4

    # L2 masks username & PUBLIC IP (8.8.8.8), preserves PRIVATE IP (10.0.0.5)
    l2_out, _ = PrivacyGateway("L2").pseudonymize_text(
        sample, case_id=case_id, case_dir=case_dir, known_users=["alice"]
    )
    assert "8.8.8.8" not in l2_out
    assert "10.0.0.5" in l2_out
    assert "alice" not in l2_out

    # L3 masks ALL IPs including 10.0.0.5 + deterministic consistency
    update_privacy_config(case_id=case_id, payload=UpdatePrivacyConfigRequest(level="L3"), conn=conn)
    resp_a = pseudonymize_case_text(case_id=case_id, payload=PseudonymizeRequest(text=sample), conn=conn)
    resp_b = pseudonymize_case_text(case_id=case_id, payload=PseudonymizeRequest(text=sample), conn=conn)
    assert resp_a["transformedText"] == resp_b["transformedText"]
    assert "10.0.0.5" not in resp_a["transformedText"]
    assert "8.8.8.8" not in resp_a["transformedText"]

    # Encrypted vault must not store plaintext PII on disk
    vault_raw = (case_dir / ".privacy_vault.json").read_text(encoding="utf-8")
    assert "alice@corp.example" not in vault_raw
    assert "TopSecretValue!" not in vault_raw
    assert "ABCDE1234F" not in vault_raw

    # Unauthenticated direct call (no examiner identity) fails closed with 401
    # even if caller-supplied payload.authorized=True
    with pytest.raises(HTTPException) as auth_exc:
        reidentify_case_text(
            case_id=case_id,
            payload=ReidentifyRequest(text=resp_a["transformedText"], authorized=True),
            conn=conn,
        )
    assert auth_exc.value.status_code == 401

    # Authorized re-identification with server-verified examiner restores exact original text
    monkeypatch.setenv("FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS", "EXAMINER-1")
    restored = reidentify_case_text(
        case_id=case_id,
        payload=ReidentifyRequest(text=resp_a["transformedText"], authorized=False),
        conn=conn,
        verified_examiner="EXAMINER-1",
    )
    assert restored["restoredText"] == sample
    assert restored["replacements"] >= 5
    assert restored["examinerId"] == "EXAMINER-1"

    from app.audit.service import AuditService

    audit_items = AuditService.list_records(conn, case_id)
    reid_events = [a for a in audit_items if a["eventType"] == "PRIVACY_REIDENTIFIED"]
    assert len(reid_events) == 1
    assert reid_events[0]["actorId"] == "EXAMINER-1"


def test_reidentify_http_auth_authorization_and_cross_case(privacy_case, tmp_path: Path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.privacy import router as privacy_router

    case_id = privacy_case["case_id"]
    case_dir = privacy_case["case_dir"]
    conn = privacy_case["conn"]

    # Create a second isolated case
    other_case_id = "CASE-PRIV-02"
    other_dir = tmp_path / "cases" / other_case_id
    other_dir.mkdir(parents=True)
    other_conn = initialize_case_db(other_dir / "case.db", other_case_id, "Other Case")
    close_case_db(other_conn)

    # Seed token in CASE-PRIV-01
    masked, _ = PrivacyGateway("L2").pseudonymize_text(
        "alice@corp.example logged in", case_id=case_id, case_dir=case_dir
    )

    test_app = FastAPI()
    test_app.include_router(privacy_router)
    client = TestClient(test_app)

    # 1. Missing FORENSICLENS_EXAMINER_TOKENS -> fails closed (503) even with X-Examiner-Id and authorized=True
    monkeypatch.delenv("FORENSICLENS_EXAMINER_TOKENS", raising=False)
    monkeypatch.delenv("FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS", raising=False)
    r_unconfigured = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Id": "EXAMINER-LEAD"},
        json={"text": masked, "authorized": True},
    )
    assert r_unconfigured.status_code == 503

    # Configure server-side examiner credentials
    monkeypatch.setenv("FORENSICLENS_EXAMINER_TOKENS", "EXAMINER-1:tok-examiner-1,EXAMINER-LEAD:tok-examiner-lead")

    # 2. Missing X-Examiner-Token -> 401 even when X-Examiner-Id and authorized=True are supplied
    r_unauth = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Id": "EXAMINER-LEAD"},
        json={"text": masked, "authorized": True},
    )
    assert r_unauth.status_code == 401

    # 3. Invalid X-Examiner-Token -> 403
    r_bad_tok = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Id": "EXAMINER-LEAD", "X-Examiner-Token": "wrong-secret"},
        json={"text": masked, "authorized": True},
    )
    assert r_bad_tok.status_code == 403

    # 4. Missing/invalid API token when FORENSICLENS_API_TOKEN is configured -> 401
    monkeypatch.setenv("FORENSICLENS_API_TOKEN", "secret-token-123")
    r_no_tok = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Token": "tok-examiner-lead"},
        json={"text": masked, "authorized": True},
    )
    assert r_no_tok.status_code == 401

    # 5. Unset FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS -> fails closed (403)
    r_no_allowlist = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Token": "tok-examiner-lead", "X-ForensicLens-Token": "secret-token-123"},
        json={"text": masked, "authorized": True},
    )
    assert r_no_allowlist.status_code == 403

    # 6. Spoofed X-Examiner-Id mismatching credential (EXAMINER-1 token + EXAMINER-LEAD header) -> 403
    monkeypatch.setenv("FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS", "EXAMINER-LEAD")
    r_spoof = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={
            "X-Examiner-Id": "EXAMINER-LEAD",
            "X-Examiner-Token": "tok-examiner-1",
            "X-ForensicLens-Token": "secret-token-123",
        },
        json={"text": masked, "authorized": True},
    )
    assert r_spoof.status_code == 403

    # 7. Valid credential for non-allowlisted examiner -> 403
    r_forbid = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Token": "tok-examiner-1", "X-ForensicLens-Token": "secret-token-123"},
        json={"text": masked, "authorized": True},
    )
    assert r_forbid.status_code == 403

    # 8. Authorized allowlisted examiner via server-verified credential (even without X-Examiner-Id, and payload.authorized=False ignored) -> 200
    r_ok = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Token": "tok-examiner-lead", "X-ForensicLens-Token": "secret-token-123"},
        json={"text": masked, "authorized": False},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["restoredText"] == "alice@corp.example logged in"
    assert r_ok.json()["examinerId"] == "EXAMINER-LEAD"

    # Audit log actor must match credential-verified examiner
    from app.audit.service import AuditService

    audit_items = AuditService.list_records(conn, case_id)
    reid_events = [a for a in audit_items if a["eventType"] == "PRIVACY_REIDENTIFIED"]
    assert len(reid_events) == 1
    assert reid_events[0]["actorId"] == "EXAMINER-LEAD"

    # 9. Cross-case re-identification attempt against CASE-PRIV-02 must NOT decrypt CASE-PRIV-01 tokens
    r_cross = client.post(
        f"/api/cases/{other_case_id}/privacy/reidentify",
        headers={"X-Examiner-Token": "tok-examiner-lead", "X-ForensicLens-Token": "secret-token-123"},
        json={"text": masked},
    )
    assert r_cross.status_code == 200
    assert r_cross.json()["replacements"] == 0
    assert "alice@corp.example" not in r_cross.json()["restoredText"]

    # 10. Production mode fails closed -> 403
    monkeypatch.setenv("ENVIRONMENT", "production")
    r_prod = client.post(
        f"/api/cases/{case_id}/privacy/reidentify",
        headers={"X-Examiner-Token": "tok-examiner-lead", "X-ForensicLens-Token": "secret-token-123"},
        json={"text": masked},
    )
    assert r_prod.status_code == 403


def test_vault_hmac_tamper_and_cross_case_isolation(privacy_case, tmp_path: Path):
    case_id = privacy_case["case_id"]
    case_dir = privacy_case["case_dir"]

    vault = CasePrivacyVault(case_id, case_dir=case_dir)
    tok = vault.tokenize("EMAIL", "secret@example.com")
    assert tok.startswith("[EMAIL_")

    # Wrong case identity accessing same vault file must fail
    wrong_vault = CasePrivacyVault("CASE-OTHER-99", case_dir=case_dir)
    with pytest.raises(ValueError, match="Cross-case privacy vault mismatch"):
        wrong_vault.reidentify(tok)

    # Corrupting ciphertext fails HMAC integrity check
    vault_file = case_dir / ".privacy_vault.json"
    env = json.loads(vault_file.read_text(encoding="utf-8"))
    env["ciphertext"] = "AAAA" + env["ciphertext"][4:]
    vault_file.write_text(json.dumps(env), encoding="utf-8")

    with pytest.raises(ValueError, match="HMAC mismatch"):
        vault.reidentify(tok)
