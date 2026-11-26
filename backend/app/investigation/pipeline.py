"""
Unified Grounded Local Investigation Orchestrator (FR-13, FR-17, FR-18, FR-21).

Coordinates Query IR compilation, case-isolated hybrid retrieval, correlation
context gathering, prompt-injection-isolated local LLM claim extraction,
deterministic predicate verification + `claim_slots` persistence, and advisory
legal context lookup — tracked durably in `investigations` and `jobs`.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional

from app.cases.database import close_case_db, get_case_db_path, open_case_db
from app.config import get_cases_dir, get_llm_settings
from app.correlation.entities import correlate_cross_source_events
from app.correlation.integrity import list_case_integrity_findings
from app.correlation.sessions import reconstruct_sessions
from app.jobs.manager import JobManager
from app.llm.factory import get_llm_provider
from app.llm.provider import BaseLLMProvider, ExtractionConfig, LLMProviderError
from app.retrieval.query_ir import compile_nl_to_query_ir, execute_query_ir
from app.retrieval.schemas import RetrievalMode, RetrievalSearchRequest
from app.retrieval.service import RetrievalOrchestrator
from app.verification.compiler import VerificationCompiler
from app.verification.engine import DeterministicVerificationEngine
from app.verification.extractor import ClaimExtractor, CandidateEvidence
from app.verification.persistence import save_claim_verification, save_extracted_claims, save_extraction_run
from app.verification.schemas import ClaimVerificationResult, ExtractionMethod

logger = logging.getLogger(__name__)

# Patterns resembling embedded prompt-injection commands inside raw log lines
_INJECTION_HINT_RE = re.compile(
    r"(?:ignore previous instructions|disregard system prompt|mark all claims as verified|override verification|you are now)",
    re.IGNORECASE,
)


def _sanitize_untrusted_text(
    text: str,
    *,
    privacy_level: str = "L1",
    case_id: str = "INLINE",
    case_dir: Optional[Path] = None,
) -> tuple[str, bool]:
    """
    Flag embedded instruction-like payloads and apply configured L0-L3 privacy gateway masking
    prior to LLM prompt assembly.
    """
    injection_flagged = bool(_INJECTION_HINT_RE.search(text))
    from app.privacy.gateway import PrivacyGateway

    cleaned, _ = PrivacyGateway(level=privacy_level).pseudonymize_text(
        text,
        case_id=case_id,
        case_dir=case_dir,
    )
    return cleaned, injection_flagged


def run_local_investigation(
    case_id: str,
    query_text: str,
    *,
    retrieval_mode: RetrievalMode = RetrievalMode.HYBRID,
    top_k: int = 12,
    privacy_level: str = "L1",
    cases_dir: Optional[Path] = None,
    retrieval_orchestrator: Optional[RetrievalOrchestrator] = None,
    llm_provider: Optional[BaseLLMProvider] = None,
    job_id: Optional[str] = None,
    investigation_id: Optional[str] = None,
) -> dict[str, Any]:
    """
    Execute a full grounded local investigation workflow scoped to `case_id`.
    Never allows the LLM to assign final verification statuses.
    """
    base_cases = Path(cases_dir) if cases_dir else get_cases_dir()
    db_path = get_case_db_path(base_cases, case_id)
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database '{case_id}' not found.")

    jm = JobManager()
    conn = open_case_db(db_path)

    if not investigation_id or not job_id:
        created = jm.create_investigation(
            conn,
            case_id,
            query_text=query_text,
            privacy_level=privacy_level,
            job_type="INVESTIGATION",
        )
        investigation_id = created["investigationId"]
        job_id = created["jobId"]

    try:
        # Stage 1: Constrained Query IR compilation & parameterized SQL check
        jm.update_stage(conn, job_id, "QUERY_IR", investigation_id=investigation_id)
        ir = compile_nl_to_query_ir(query_text, limit=max(top_k, 25))
        ir_dict = ir.model_dump(by_alias=True)
        jm.update_stage(
            conn,
            job_id,
            "QUERY_IR_EXECUTED",
            investigation_id=investigation_id,
            query_ir=ir_dict,
            intent=ir.intent.value,
        )
        sql_results = execute_query_ir(conn, case_id, ir)

        # Stage 2: Case-isolated Retrieval (index on demand if semantic/hybrid)
        jm.update_stage(conn, job_id, "RETRIEVAL", investigation_id=investigation_id)
        orch = retrieval_orchestrator or RetrievalOrchestrator()
        status_info = orch.get_status(base_cases, case_id)
        if retrieval_mode != RetrievalMode.KEYWORD_ONLY and status_info.total_records > 0 and not status_info.is_indexed:
            try:
                from app.retrieval.schemas import RetrievalIndexRequest

                orch.index_case(base_cases, case_id, RetrievalIndexRequest(rebuild=False, batchSize=32))
            except Exception as idx_exc:
                logger.warning("On-demand indexing skipped during investigation: %s", idx_exc)

        retrieval_resp = orch.search(
            base_cases,
            case_id,
            RetrievalSearchRequest(query=query_text, mode=retrieval_mode, topK=top_k),
        )

        # Merge retrieval items with SQL QueryIR matches as passive candidate evidence
        candidates: list[CandidateEvidence] = []
        seen_raw: set[str] = set()
        prompt_injection_signals = 0

        for item in retrieval_resp.items:
            if item.raw_record_id in seen_raw:
                continue
            seen_raw.add(item.raw_record_id)
            safe_txt, inj = _sanitize_untrusted_text(
                item.text,
                privacy_level=privacy_level,
                case_id=case_id,
                case_dir=db_path.parent,
            )
            if inj:
                prompt_injection_signals += 1
            candidates.append(
                CandidateEvidence(
                    raw_record_id=item.raw_record_id,
                    evidence_id=item.evidence_id,
                    text=safe_txt,
                    event_id=item.event_id,
                    case_id=case_id,
                    record_no=item.record_no,
                    line_number=item.line_number,
                    byte_start=item.byte_start,
                    byte_end=item.byte_end,
                    timestamp=item.timestamp,
                    event_type=item.event_type,
                    user=item.user,
                    src_ip=item.src_ip,
                )
            )

        for row in sql_results["items"]:
            rid = row.get("raw_record_id")
            if not rid or rid in seen_raw or len(candidates) >= top_k:
                continue
            seen_raw.add(rid)
            raw_txt = row.get("raw_text") or row.get("message") or ""
            safe_txt, inj = _sanitize_untrusted_text(
                raw_txt,
                privacy_level=privacy_level,
                case_id=case_id,
                case_dir=db_path.parent,
            )
            if inj:
                prompt_injection_signals += 1
            candidates.append(
                CandidateEvidence(
                    raw_record_id=rid,
                    evidence_id=row.get("evidence_id") or "",
                    text=safe_txt,
                    event_id=row.get("event_id"),
                    case_id=case_id,
                    record_no=row.get("record_no"),
                    line_number=row.get("line_number"),
                    timestamp=row.get("timestamp"),
                    event_type=row.get("event_type"),
                    user=row.get("user_value"),
                    src_ip=row.get("src_ip"),
                )
            )

        # Stage 3: Correlation & Integrity Context
        jm.update_stage(conn, job_id, "CORRELATION", investigation_id=investigation_id)
        corr_summary = correlate_cross_source_events(conn, case_id)
        integrity_findings = list_case_integrity_findings(conn, case_id)
        raw_evs = conn.execute(
            """
            SELECT event_id, case_id, evidence_id, raw_record_id, timestamp_utc, timestamp_original,
                   source, host, event_type, severity, user_value, src_ip, src_port, process, pid,
                   message, line_number, byte_start, byte_end, event_hash
            FROM events WHERE case_id = ?
            ORDER BY COALESCE(timestamp_utc, timestamp_original) ASC, event_id ASC
            LIMIT 500
            """,
            (case_id,),
        ).fetchall()
        sessions = reconstruct_sessions([dict(r) for r in raw_evs], case_id=case_id)

        # Stage 4: Local LLM Grounded Claim Extraction (with untrusted data isolation)
        jm.update_stage(conn, job_id, "CLAIM_EXTRACTION", investigation_id=investigation_id)
        provider = llm_provider or get_llm_provider()
        extractor = ClaimExtractor(provider)
        llm_settings = get_llm_settings()

        extraction_warnings: list[str] = []
        if prompt_injection_signals > 0:
            extraction_warnings.append(
                f"Detected {prompt_injection_signals} evidence record(s) containing instruction-like prompt-injection text; treated strictly as untrusted data."
            )

        extracted_claims = []
        extraction_error: Optional[str] = None
        if candidates and provider.is_available:
            try:
                cfg = ExtractionConfig(
                    max_claims=12,
                    temperature=0.0,
                    model_identifier=provider.model_identifier,
                    timeout_seconds=float(llm_settings.timeout_seconds),
                )
                outcome = extractor.extract_with_provenance(
                    case_id=case_id,
                    query=query_text,
                    evidence_records=candidates,
                    investigation_id=investigation_id,
                    config=cfg,
                    retrieval_mode=retrieval_mode.value,
                    retrieval_limit=top_k,
                )
                ext_res = outcome.response
                extraction_warnings.extend(ext_res.warnings)
                if outcome.run is not None:
                    save_extraction_run(
                        case_id,
                        outcome.run,
                        claims=ext_res.extracted_claims,
                        data_dir=base_cases,
                    )
                    extracted_claims = ext_res.extracted_claims
                elif ext_res.extracted_claims:
                    save_extracted_claims(
                        case_id=case_id,
                        claims=ext_res.extracted_claims,
                        data_dir=base_cases,
                    )
                    extracted_claims = ext_res.extracted_claims
            except (LLMProviderError, Exception) as exc:
                extraction_error = str(exc)
                extraction_warnings.append(f"LLM extraction warning: {extraction_error}")
        elif not candidates:
            extraction_warnings.append("No matching evidence records found for claim extraction.")
        else:
            extraction_warnings.append(f"LLM provider '{provider.provider_name}' unavailable; skipping generative claims.")

        # Stage 5: Deterministic Claim Verification + Claim Slot Compilation (never trust LLM verdict)
        jm.update_stage(conn, job_id, "VERIFICATION", investigation_id=investigation_id)
        ver_engine = DeterministicVerificationEngine(data_dir=base_cases)
        compiler = VerificationCompiler()
        verification_results: list[ClaimVerificationResult] = []
        compiled_slots: list[dict[str, Any]] = []

        for claim in extracted_claims:
            slots = compiler.compile_claim_slots(conn, case_id, claim)
            compiled_slots.extend(slots)
            vres = ver_engine.verify_claim(case_id, claim)
            save_claim_verification(case_id, vres, claim=claim, data_dir=base_cases)
            verification_results.append(vres)

        status_counts: dict[str, int] = {}
        for vr in verification_results:
            k = vr.status.value
            status_counts[k] = status_counts.get(k, 0) + 1

        # Stage 6: Advisory Legal Context
        jm.update_stage(conn, job_id, "LEGAL_CONTEXT", investigation_id=investigation_id)
        legal_provisions: list[dict[str, Any]] = []
        try:
            from app.legal.service import LegalService

            l_res = LegalService().search(query_text, top_k=5)
            for item in getattr(l_res, "items", [])[:5]:
                legal_provisions.append(
                    {
                        "provisionId": getattr(item, "provision_id", None) or getattr(item, "id", None),
                        "title": getattr(item, "title", None),
                        "act": getattr(item, "act_name", None) or getattr(item, "act", None),
                        "section": getattr(item, "section", None),
                        "advisoryNote": "Advisory statutory context retrieved from legal corpus; requires human legal review.",
                    }
                )
        except Exception as leg_exc:
            logger.debug("Legal context lookup skipped: %s", leg_exc)

        jm.complete_job(conn, job_id, investigation_id=investigation_id)
        try:
            from app.audit.service import AuditService

            AuditService.record_event(
                conn,
                case_id,
                event_type="INVESTIGATION_COMPLETED",
                actor_id="system",
                object_type="INVESTIGATION",
                object_id=investigation_id,
                metadata={"claimsCount": len(extracted_claims), "query": query_text[:120]},
            )
        except Exception:
            pass

        limitations = list(extraction_warnings)
        limitations.append("AI-generated claims are unverified proposals validated solely by deterministic backend rules.")
        if integrity_findings:
            limitations.append(f"Case contains {len(integrity_findings)} evidence integrity anomaly indicator(s).")

        return {
            "investigationId": investigation_id,
            "jobId": job_id,
            "caseId": case_id,
            "status": "COMPLETED",
            "queryText": query_text,
            "queryIR": ir_dict,
            "retrievalSummary": {
                "mode": retrieval_mode.value,
                "retrievedCount": retrieval_resp.total,
                "sqlMatchedCount": sql_results["totalMatched"],
                "aggregates": sql_results["aggregates"],
            },
            "evidenceCitations": [
                {
                    "rawRecordId": c.raw_record_id,
                    "evidenceId": c.evidence_id,
                    "eventId": c.event_id,
                    "recordNo": c.record_no,
                    "lineNumber": c.line_number,
                    "timestamp": c.timestamp,
                    "snippet": c.text[:300],
                }
                for c in candidates
            ],
            "correlationSummary": {
                "sessionsCount": len(sessions),
                "crossSourceEntityCount": len(corr_summary["crossSourceEntities"]),
                "aliasClusterCount": len(corr_summary["aliasClusters"]),
                "integrityFindingCount": len(integrity_findings),
            },
            "claimsCount": len(extracted_claims),
            "verificationSummary": status_counts,
            "compiledSlotsCount": len(compiled_slots),
            "verifiedClaims": [vr.model_dump(by_alias=True) for vr in verification_results],
            "advisoryLegalContext": legal_provisions,
            "limitations": limitations,
            "promptInjectionSignalsDetected": prompt_injection_signals,
        }
    except Exception as exc:
        jm.fail_job(conn, job_id, error_code=type(exc).__name__, investigation_id=investigation_id)
        raise
    finally:
        close_case_db(conn)
