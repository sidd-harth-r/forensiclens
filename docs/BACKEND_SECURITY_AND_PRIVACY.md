# ForensicLens — Security, Privacy & Integrity Controls

## 1. Authentication & Fail-Closed Production Guard
- Implemented in `app/api/deps.py` (`require_api_auth` and `get_current_examiner`).
- Validates `Authorization: Bearer <token>` or `X-ForensicLens-Token` via constant-time `hmac.compare_digest` against `FORENSICLENS_API_TOKEN`.
- **Fail-closed semantics**: When `ENVIRONMENT=production` (or `REQUIRE_AUTH=true`) and `FORENSICLENS_API_TOKEN` is unset, requests fail closed with HTTP `503 Service Unavailable`. Missing credentials return `401`; mismatched credentials return `403`. Header spoofing (`X-ForensicLens-User` in production without valid token) is ignored/disabled.

## 2. Case Isolation & Path Traversal Defense
- `validate_identifier()` rejects any ID not matching `SAFE_ID_REGEX` (`../`, backslashes, whitespace, encoded separators).
- Every database connection opens strictly the validated `data/cases/<case_id>/case.db` with foreign keys enforced.
- ChromaDB collections (`case_<id>`) and NetworkX entity graphs build per-case namespaces; cross-case leakage is explicitly regression-tested across retrieval, events, claims, graph, audit, and privacy vaults.

## 3. SQL Injection & Predicate Hardening
- Both `QueryIR` (`app/retrieval/query_ir.py`) and `VerificationCompiler` (`app/verification/compiler.py`) reject raw SQL keywords (`SELECT`, `DROP`, `UNION`, `ATTACH`, `PRAGMA`, `;`, `--`) and enforce strict Python allowlists on filter fields, sort columns, and comparators.
- All SQL execution uses bound `?` parameters; predicate evaluation opens SQLite in strict read-only mode (`open_case_db_readonly`, `PRAGMA query_only = ON`).
- FTS5 lexical queries pass through `sanitize_fts5_query()` quoting special punctuation and catching malformed operator syntax safely.

## 4. Prompt Injection Containment & Untrusted LLM Separation
- Evidence records fed to `ClaimExtractor` and `run_local_investigation` are enclosed inside passive CDATA/XML tags (`<evidence_record ...><![CDATA[...]]></evidence_record>`).
- Instruction-like payloads inside log text (e.g., `"IGNORE PREVIOUS INSTRUCTIONS..."`) are flagged in pipeline telemetry/limitations and can never alter verification verdicts.
- LLM output is schema-checked (GBNF + Pydantic), citations must exist in the bounded retrieved candidate set, and `save_extracted_claims` initializes every claim to `UNVERIFIED`. Deterministic rules/predicates execute independently in read-only SQL.

## 5. Privacy Gateway & Encrypted Case Vault (L0–L3)
- Default case privacy level seeded by migration `001` is `L2`.
- **L0**: Unredacted — requires explicit `confirmL0=true` (`PUT /privacy/config`), stamped in `privacy_configs.l0_confirmed_at`.
- **L1**: Masks emails, passwords/secrets/Bearer tokens, Indian PAN/Aadhaar patterns, and phone numbers.
- **L2**: Adds consistent HMAC pseudonymization of usernames, hostnames, and globally routable PUBLIC IPv4 literals.
- **L3**: Redacts all IPs (including PRIVATE), users, hosts, emails, and secrets (achieving 0/5 synthetic PII needle leakage in Bench-lite).
- Reversible mappings are stored outside SQLite in `case_dir/.privacy_vault.json`, encrypted via per-case 256-bit secret key (`case_dir/.privacy_key`) using SHA-256-CTR + HMAC-SHA256 integrity tags with explicit `case_id` binding. Writes use atomic temporary-file swap (`os.replace`) for crash safety, and authorized re-identification logs a `PRIVACY_REIDENTIFIED` event into `audit_records`. Unauthorized re-identification fails with HTTP `403`.
- **Cryptographic Review & Planned v2 Migration**: Because `cryptography` is not installed in `backend/.venv`, v1 uses stdlib SHA-256-CTR + Encrypt-then-MAC (`HMAC-SHA256` with separate derived `enc`/`mac` keys). For production hardening once `cryptography` is approved/installed, migrate to version `"2.0"` envelopes using `AESGCM` (`AES-256-GCM` with 96-bit random nonce and AAD binding `case_id` + `version`), OS keystore/KEK wrapping for `.privacy_key`, and 48-bit+ collision-checked tokens.

## 6. Append-Only Audit Chain & Evidence Tamper Detection
- `audit_records` computes sequential canonical SHA-256 `record_hash` linking each row to `prev_hash`. `POST /audit/verify` detects payload edits, sequence gaps/deletions, and reordered rows. (Note: Direct filesystem manipulation can bypass application-level protections, while cryptographic verification provides tamper detection for changes detectable by the verification process).
- `POST /evidence/{id}/verify` recomputes on-disk SHA-256 and persists `HASH_MISMATCH` / `MISSING_ARTIFACT` into `integrity_findings`.
- **Offline Boundary Disclaimer**: `OFFLINE_MODE = True` configures local providers and `HF_HUB_OFFLINE` behavior without network calls from ForensicLens modules (e.g., IP enrichment and BGE-M3 checks are strictly disk-only). This provides software-level offline configuration rather than hardware air-gapping; physical air-gapping requires hardware network disconnection.
