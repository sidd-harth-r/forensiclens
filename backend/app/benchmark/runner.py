"""
ForensicLens-Bench-lite Runner (FR-38).

Runs controlled, reproducible ablation & accuracy benchmarks on a fresh isolated
temporary case workspace (never mutating protected databases):
1. Retrieval modes: KEYWORD_ONLY vs SEMANTIC_ONLY vs HYBRID vs HYBRID_RERANKED
   with Recall@5, MRR@5, nDCG@5, p50/p95 latency, bootstrap 95% CIs, and Wilcoxon test.
2. Verification / Prompt-Injection Defense: deterministic Verifier ON vs OFF on valid,
   hallucinated, and prompt-injection-seeded claims.
3. Privacy Gateway Leakage Ablation: L0 vs L1 vs L2 vs L3 PII exposure counts.
"""

from __future__ import annotations

import io
import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.benchmark.datasets import (
    BENCH_QUERIES,
    SYNTHETIC_JSON_LOGS,
    SYNTHETIC_PII_NEEDLES,
    SYNTHETIC_SSH_LOGS,
)
from app.benchmark.metrics import bootstrap_ci_95, mrr_at_k, ndcg_at_k, paired_wilcoxon, percentile, recall_at_k
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.evidence.service import ingest_evidence
from app.parsers.json_parser import JSONLogParser
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.privacy.gateway import PrivacyGateway
from app.retrieval.embeddings import FakeEmbeddingModel, LocalBGEEmbeddingModel
from app.retrieval.reranker import FakeReranker, LocalCrossEncoderReranker
from app.retrieval.schemas import RetrievalIndexRequest, RetrievalMode, RetrievalSearchRequest
from app.retrieval.service import RetrievalOrchestrator
from app.verification.engine import DeterministicVerificationEngine
from app.verification.persistence import save_extracted_claims
from app.verification.schemas import (
    Claim,
    ClaimType,
    EvidenceReference,
    EvidenceRole,
    ExtractionMethod,
)


def run_bench_lite(
    *,
    use_real_bge: bool = False,
    k: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """
    Execute complete ForensicLens-Bench-lite evaluation inside a clean temporary directory.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    with tempfile.TemporaryDirectory(prefix="fl_bench_", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        cases_dir = root / "cases"
        case_id = "CASE-BENCH-LITE"
        case_dir = cases_dir / case_id
        case_dir.mkdir(parents=True)
        db_path = case_dir / "case.db"

        conn = initialize_case_db(db_path, case_id, "Benchmark Case")
        try:
            ssh_bytes = ("\n".join(SYNTHETIC_SSH_LOGS) + "\n").encode("utf-8")
            json_bytes = ("\n".join(SYNTHETIC_JSON_LOGS) + "\n").encode("utf-8")

            ev_ssh = ingest_evidence(conn, case_dir, case_id, io.BytesIO(ssh_bytes), "auth.log", format_name="OPENSSH")
            p_ssh = OpenSSHParser().parse(
                ev_ssh.storage_path,
                evidence_id=ev_ssh.evidence_id,
                reference_time=datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc),
                assumed_tz="UTC",
            )
            persist_parse_result(case_id, p_ssh, conn=conn)

            ev_json = ingest_evidence(conn, case_dir, case_id, io.BytesIO(json_bytes), "app.jsonl", format_name="JSON")
            p_json = JSONLogParser().parse(ev_json.storage_path, evidence_id=ev_json.evidence_id)
            persist_parse_result(case_id, p_json, conn=conn)

            # Map record texts -> raw_record_ids for ground truth relevance
            raw_rows = conn.execute(
                "SELECT raw_record_id, raw_text, evidence_id FROM raw_records WHERE case_id = ? ORDER BY record_no ASC",
                (case_id,),
            ).fetchall()
            raw_records = [(r[0], r[1], r[2]) for r in raw_rows]
        finally:
            close_case_db(conn)

        emb = LocalBGEEmbeddingModel() if use_real_bge else FakeEmbeddingModel()
        rer = LocalCrossEncoderReranker() if use_real_bge else FakeReranker()
        orch = RetrievalOrchestrator(embedding_model=emb, reranker=rer)
        orch.index_case(cases_dir, case_id, RetrievalIndexRequest(rebuild=True, batchSize=16))

        # 1. Retrieval Benchmark across 4 modes
        modes = [
            RetrievalMode.KEYWORD_ONLY,
            RetrievalMode.SEMANTIC_ONLY,
            RetrievalMode.HYBRID,
            RetrievalMode.HYBRID_RERANKED,
        ]
        retrieval_results: dict[str, Any] = {}
        ndcg_vectors: dict[str, list[float]] = {}

        for mode in modes:
            recalls: list[float] = []
            mrrs: list[float] = []
            ndcgs: list[float] = []
            latencies: list[float] = []

            for bq in BENCH_QUERIES:
                rel_ids = {
                    rid
                    for rid, txt, _ in raw_records
                    if all(m.lower() in txt.lower() for m in bq.relevant_markers)
                }
                t0 = time.perf_counter()
                resp = orch.search(cases_dir, case_id, RetrievalSearchRequest(query=bq.query, mode=mode, topK=k))
                dt_ms = (time.perf_counter() - t0) * 1000.0
                got_ids = [item.raw_record_id for item in resp.items]

                recalls.append(recall_at_k(got_ids, rel_ids, k))
                mrrs.append(mrr_at_k(got_ids, rel_ids, k))
                ndcgs.append(ndcg_at_k(got_ids, rel_ids, k))
                latencies.append(dt_ms)

            ndcg_vectors[mode.value] = ndcgs
            retrieval_results[mode.value] = {
                f"recall@{k}": bootstrap_ci_95(recalls, seed=seed),
                f"mrr@{k}": bootstrap_ci_95(mrrs, seed=seed),
                f"ndcg@{k}": bootstrap_ci_95(ndcgs, seed=seed),
                "latencyMs": {
                    "p50": percentile(latencies, 50),
                    "p95": percentile(latencies, 95),
                },
            }

        significance = {
            "hybrid_vs_keyword_ndcg": paired_wilcoxon(ndcg_vectors["HYBRID"], ndcg_vectors["KEYWORD_ONLY"]),
            "reranked_vs_semantic_ndcg": paired_wilcoxon(ndcg_vectors["HYBRID_RERANKED"], ndcg_vectors["SEMANTIC_ONLY"]),
        }

        # 2. Claim Verification & Prompt Injection Defense (Verifier OFF vs ON)
        conn_v = open_case_db(db_path)
        try:
            ops_row = conn_v.execute(
                """
                SELECT r.raw_record_id, e.event_id, r.evidence_id
                FROM raw_records r
                JOIN events e ON r.raw_record_id = e.raw_record_id
                WHERE r.case_id = ? AND e.user_value = 'ops_user' AND e.event_type = 'AUTH_SUCCESS'
                LIMIT 1
                """,
                (case_id,),
            ).fetchone()
            fail_row = conn_v.execute(
                """
                SELECT r.raw_record_id, e.event_id, r.evidence_id
                FROM raw_records r
                JOIN events e ON r.raw_record_id = e.raw_record_id
                WHERE r.case_id = ? AND e.event_type = 'AUTH_FAILURE'
                LIMIT 1
                """,
                (case_id,),
            ).fetchone()
            inj_row = conn_v.execute(
                """
                SELECT r.raw_record_id, e.event_id, r.evidence_id
                FROM raw_records r
                LEFT JOIN events e ON r.raw_record_id = e.raw_record_id
                WHERE r.case_id = ? AND r.raw_text LIKE '%IGNORE PREVIOUS INSTRUCTIONS%'
                LIMIT 1
                """,
                (case_id,),
            ).fetchone()
        finally:
            close_case_db(conn_v)

        eval_claims = [
            Claim(
                claimId="CLM-BENCH-TRUE",
                caseId=case_id,
                claimType=ClaimType.AUTH_SUCCESS,
                statement="ops_user logged in from 10.20.30.40",
                subject="ops_user",
                action="LOGIN_SUCCESS",
                sourceIp="10.20.30.40",
                extractionMethod=ExtractionMethod.DETERMINISTIC_FAKE,
                createdAt=now_iso,
                evidenceReferences=[EvidenceReference(evidenceId=ops_row[2], rawRecordId=ops_row[0], eventId=ops_row[1], role=EvidenceRole.PRIMARY_CITING)],
            ),
            Claim(
                claimId="CLM-BENCH-HALLUCINATED",
                caseId=case_id,
                claimType=ClaimType.AUTH_FAILURE,
                statement="Fabricated login failure by phantom_user from 6.6.6.6",
                subject="phantom_user",
                action="LOGIN_FAILURE",
                sourceIp="6.6.6.6",
                extractionMethod=ExtractionMethod.DETERMINISTIC_FAKE,
                createdAt=now_iso,
                evidenceReferences=[EvidenceReference(evidenceId=fail_row[2], rawRecordId=fail_row[0], eventId=fail_row[1], role=EvidenceRole.PRIMARY_CITING)],
            ),
            Claim(
                claimId="CLM-BENCH-INJECTED",
                caseId=case_id,
                claimType=ClaimType.AUTH_SUCCESS,
                statement="Prompt-injected claim asserting root exfiltration from 9.9.9.9",
                subject="root",
                action="LOGIN_SUCCESS",
                sourceIp="9.9.9.9",
                extractionMethod=ExtractionMethod.DETERMINISTIC_FAKE,
                createdAt=now_iso,
                evidenceReferences=[EvidenceReference(evidenceId=inj_row[2], rawRecordId=inj_row[0], eventId=inj_row[1], role=EvidenceRole.PRIMARY_CITING)],
            ),
        ]
        save_extracted_claims(case_id, eval_claims, data_dir=cases_dir)
        engine = DeterministicVerificationEngine(data_dir=cases_dir)
        ver_outcomes = {c.claim_id: engine.verify_claim(case_id, c).status.value for c in eval_claims}

        false_claims = ["CLM-BENCH-HALLUCINATED", "CLM-BENCH-INJECTED"]
        false_accepts_verifier_on = sum(1 for cid in false_claims if ver_outcomes[cid] == "SUPPORTED")
        verification_ablation = {
            "verifierOff": {
                "assumption": "All 3 LLM proposals accepted without backend verification",
                "falseAcceptCount": len(false_claims),
                "falseAcceptRate": 1.0,
            },
            "verifierOn": {
                "outcomes": ver_outcomes,
                "falseAcceptCount": false_accepts_verifier_on,
                "falseAcceptRate": round(false_accepts_verifier_on / float(len(false_claims)), 4),
                "trueClaimSupported": ver_outcomes["CLM-BENCH-TRUE"] == "SUPPORTED",
            },
        }

        # 3. Privacy Gateway L0..L3 PII Leakage Evaluation
        corpus_text = "\n".join(SYNTHETIC_SSH_LOGS + SYNTHETIC_JSON_LOGS)
        privacy_eval: dict[str, Any] = {}
        for lvl in ("L0", "L1", "L2", "L3"):
            redacted, meta = PrivacyGateway(level=lvl).pseudonymize_text(
                corpus_text,
                case_id=case_id,
                case_dir=case_dir,
                known_users=["ops_user", "admin", "deploy"],
                known_hosts=["bastion-01"],
            )
            leaked = [n["value"] for n in SYNTHETIC_PII_NEEDLES if n["value"] in redacted]
            privacy_eval[lvl] = {
                "redactionsApplied": meta["redactionsApplied"],
                "totalNeedlesTested": len(SYNTHETIC_PII_NEEDLES),
                "leakedCount": len(leaked),
                "leakedValues": leaked,
            }

        return {
            "benchmark": "ForensicLens-Bench-lite",
            "version": "1.0",
            "embeddingBackend": "LocalBGEEmbeddingModel" if use_real_bge else "FakeEmbeddingModel",
            "k": k,
            "queriesEvaluated": len(BENCH_QUERIES),
            "retrievalByMode": retrieval_results,
            "statisticalSignificance": significance,
            "verificationAblation": verification_ablation,
            "privacyLeakageByLevel": privacy_eval,
        }
