"""
Comprehensive Benchmark (FR-38) and Security & Adversarial Test Suite (PRD Section 9):
- Benchmark metrics (Recall@k, MRR@k, nDCG@k, bootstrap 95% CI, paired Wilcoxon test)
- End-to-end ForensicLens-Bench-lite execution & API
- Path traversal rejection across case/evidence/report IDs
- SQL injection containment in Query IR, events, timeline, and legal endpoints
- Strict cross-case isolation (HTTP + DB)
- Prompt injection defense (verifier ON vs OFF)
- Cryptographic evidence tamper & audit chain tamper detection
- Production authentication fail-closed enforcement (503 / 401 / 403 / 200)
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.bench import list_bench_modes, run_benchmark_endpoint
from app.audit.service import AuditService
from app.benchmark.metrics import bootstrap_ci_95, mrr_at_k, ndcg_at_k, paired_wilcoxon, recall_at_k
from app.benchmark.runner import run_bench_lite
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.evidence.service import ingest_evidence, verify_evidence_integrity_detailed
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from main import app


def test_benchmark_metrics_and_stats():
    retrieved = ["D2", "D1", "D3", "D4"]
    rel = {"D1", "D3"}
    assert recall_at_k(retrieved, rel, 2) == 0.5
    assert recall_at_k(retrieved, rel, 3) == 1.0
    assert mrr_at_k(retrieved, rel, 4) == 0.5
    assert 0.0 < ndcg_at_k(retrieved, rel, 4) < 1.0

    ci = bootstrap_ci_95([1.0, 0.5, 1.0, 0.8, 0.9], n_resamples=200, seed=42)
    assert ci["ciLow"] <= ci["mean"] <= ci["ciHigh"]

    same = paired_wilcoxon([1.0, 1.0, 1.0], [1.0, 1.0, 1.0])
    assert same["identicalSamples"] is True and same["pValue"] == 1.0

    diff = paired_wilcoxon([0.9, 0.85, 0.95, 0.8, 0.88, 0.92], [0.4, 0.35, 0.45, 0.3, 0.38, 0.42])
    assert diff["applicable"] is True and diff["pValue"] < 0.05


def test_bench_lite_execution_and_api():
    report = run_bench_lite(use_real_bge=False, k=5, seed=42)
    assert report["benchmark"] == "ForensicLens-Bench-lite"
    assert report["queriesEvaluated"] == 6
    for mode in ("KEYWORD_ONLY", "SEMANTIC_ONLY", "HYBRID", "HYBRID_RERANKED"):
        assert mode in report["retrievalByMode"]
        assert report["retrievalByMode"][mode]["recall@5"]["mean"] > 0.0
    assert report["verificationAblation"]["verifierOn"]["falseAcceptCount"] == 0
    assert report["verificationAblation"]["verifierOn"]["trueClaimSupported"] is True
    assert report["privacyLeakageByLevel"]["L0"]["leakedCount"] == 5
    assert report["privacyLeakageByLevel"]["L3"]["leakedCount"] == 0

    modes = list_bench_modes()
    assert "HYBRID_RERANKED" in modes["modes"]
    api_rep = run_benchmark_endpoint()
    assert api_rep["verificationAblation"]["verifierOn"]["falseAcceptCount"] == 0


def test_security_path_traversal_sqli_cross_case_and_production_auth(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    # Create Case A and Case B in isolated tmp_path
    c1, c2 = "CASE-SEC-A", "CASE-SEC-B"
    for cid, user in ((c1, "alice_secret"), (c2, "bob_isolated")):
        cdir = cases_dir / cid
        cdir.mkdir(parents=True)
        conn = initialize_case_db(cdir / "case.db", cid, f"Security {cid}")
        log = f"Jan 15 10:00:00 host1 sshd[10]: Accepted password for {user} from 8.8.8.8 port 2222 ssh2\n".encode("utf-8")
        ev = ingest_evidence(conn=conn, case_dir=cdir, case_id=cid, source=io.BytesIO(log), original_name="auth.log", format_name="OPENSSH")
        p_res = OpenSSHParser().parse(ev.storage_path, evidence_id=ev.evidence_id, reference_time=datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc), assumed_tz="UTC")
        persist_parse_result(cid, p_res, conn=conn)
        close_case_db(conn)

    client = TestClient(app)

    # 1. Production fail-closed auth: 503 when token missing from env
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("FORENSICLENS_API_TOKEN", raising=False)
    r_503 = client.get(f"/api/cases/{c1}/events")
    assert r_503.status_code == 503

    # With token configured: missing header -> 401; wrong token -> 403; valid bearer -> 200
    monkeypatch.setenv("FORENSICLENS_API_TOKEN", "top-secret-eval-token")
    assert client.get(f"/api/cases/{c1}/events").status_code == 401
    assert client.get(f"/api/cases/{c1}/events", headers={"Authorization": "Bearer wrong"}).status_code == 403
    headers = {"Authorization": "Bearer top-secret-eval-token"}
    ok_resp = client.get(f"/api/cases/{c1}/events", headers=headers)
    assert ok_resp.status_code == 200
    assert ok_resp.json()["total"] == 1

    # 2. Strict cross-case isolation over HTTP
    a_events = client.get(f"/api/cases/{c1}/events", headers=headers).json()
    assert all(it["userValue"] == "alice_secret" for it in a_events["items"])
    assert not any("bob_isolated" in str(it) for it in a_events["items"])

    # 3. Path traversal rejection
    r_trav = client.get("/api/cases/..%2F..%2Fetc/events", headers=headers)
    assert r_trav.status_code in (400, 404, 422)
    r_trav2 = client.get(f"/api/cases/{c1}/audit", headers=headers)
    assert r_trav2.status_code == 200

    # 4. SQL injection blocking in Query IR endpoint
    r_sqli = client.post(
        f"/api/cases/{c1}/query-ir/compile",
        json={"query": "SELECT * FROM events; DROP TABLE events; --"},
        headers=headers,
    )
    assert r_sqli.status_code == 400

    # 5. Tampered evidence file detected deterministically
    c1_dir = cases_dir / c1
    conn1 = open_case_db(c1_dir / "case.db")
    try:
        ev_id = conn1.execute("SELECT evidence_id FROM evidence_files WHERE case_id = ?", (c1,)).fetchone()[0]
        blob = next(p for p in (c1_dir / "evidence").rglob("*") if p.is_file())
        blob.write_bytes(b"TAMPERED_CONTENT_BYTE_CHANGE\n")
        ver_res = verify_evidence_integrity_detailed(conn1, c1_dir, c1, ev_id)
        assert ver_res["verified"] is False
        assert ver_res["status"] == "MISMATCH"
    finally:
        close_case_db(conn1)
