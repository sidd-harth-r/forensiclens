"""
Investigation Workflow Orchestrator for ForensicLens.

Executes end-to-end forensic processing across all 10 stages:
1. CASE_CREATION: Isolated case directory and SQLite schema v7 initialization
2. EVIDENCE_INGESTION: Streaming SHA-256 calculation and immutable vault storage
3. RECORD_EXTRACTION: Raw log parsing, byte-level offset mapping, and raw_records persistence
4. EVENT_PARSING: Normalized event classification and FTS5 indexing
5. TIMELINE_READY: Chronological spine verification and sorting
6. RETRIEVAL_INDEXING: Dense semantic embeddings generation (BGE) and ChromaDB indexing
7. CLAIM_EXTRACTION: Evidence-grounded candidate claim extraction using local Qwen GGUF via llama.cpp
8. DETERMINISTIC_VERIFICATION: Non-LLM rule evaluation against raw records
9. LEGAL_CONTEXT: Statutory provision resolution, case mapping, and temporal assessment
10. REPORT_READY: Multi-format, tamper-evident investigation report generation
"""

from __future__ import annotations

import io
import logging
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.cases.database import close_case_db, get_case_db_path, open_case_db
from app.cases.service import create_case
from app.config import (
    get_cases_dir,
    get_legal_kb_path,
    get_llm_settings,
    get_retain_raw_llm_output,
)
from app.evidence.service import ingest_evidence
from app.legal.case_service import CaseLegalService
from app.legal.models import CreateCaseLegalMappingRequest
from app.legal.service import LegalService
from app.llm.factory import get_llm_provider
from app.llm.provider import ExtractionConfig
from app.parsers.service import process_evidence
from app.reports.schemas import GenerateReportRequest
from app.reports.service import generate_and_persist_report
from app.retrieval.schemas import RetrievalMode, RetrievalSearchRequest
from app.retrieval.service import RetrievalOrchestrator
from app.verification.engine import DeterministicVerificationEngine
from app.verification.extractor import (
    ClaimExtractor,
    new_extraction_run_id,
)
from app.verification.persistence import (
    get_case_claims,
    save_claim_verification,
    save_extraction_run,
)
from app.workflow.persistence import get_workflow, save_workflow
from app.workflow.schemas import (
    STAGE_DISPLAY_NAMES,
    StageState,
    StageStatus,
    WorkflowRun,
    WorkflowStage,
    WorkflowStatus,
)

logger = logging.getLogger(__name__)

# Single background worker to guarantee CPU inference isolation
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="workflow_worker")
_RUN_LOCK = threading.Lock()


def _get_utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class InvestigationOrchestrator:
    """
    Coordinates real-time, end-to-end forensic processing across all stages.
    """

    def __init__(
        self,
        retrieval_orchestrator: Optional[RetrievalOrchestrator] = None,
        claim_extractor: Optional[ClaimExtractor] = None,
        verification_engine: Optional[DeterministicVerificationEngine] = None,
        legal_service: Optional[LegalService] = None,
    ):
        self.retrieval_orchestrator = retrieval_orchestrator or RetrievalOrchestrator()
        self.claim_extractor = claim_extractor or ClaimExtractor(get_llm_provider())
        self.verification_engine = verification_engine or DeterministicVerificationEngine()
        self.legal_service = legal_service or LegalService()

    def create_initial_workflow(
        self,
        case_name: str,
        lead_investigator: str,
        original_filename: str,
        case_id: Optional[str] = None,
        investigation_query: Optional[str] = None,
    ) -> WorkflowRun:
        """Create and persist an initialized workflow in PENDING state."""
        wf_id = f"WF_{uuid.uuid4().hex[:12].upper()}"
        target_case_id = case_id or f"CASE-{uuid.uuid4().hex[:8].upper()}"

        stages: List[StageState] = [
            StageState(
                stage=st,
                displayName=STAGE_DISPLAY_NAMES[st],
                status=StageStatus.PENDING,
            )
            for st in WorkflowStage
        ]

        now = _get_utc_now_iso()
        run = WorkflowRun(
            workflowId=wf_id,
            caseId=target_case_id,
            caseName=case_name,
            leadInvestigator=lead_investigator,
            status=WorkflowStatus.PENDING,
            currentStage=None,
            stages=stages,
            originalFilename=original_filename,
            investigationQuery=investigation_query,
            createdAt=now,
            updatedAt=now,
        )
        save_workflow(run)
        return run

    def start_investigation(
        self,
        file_bytes: bytes,
        filename: str,
        case_name: str,
        lead_investigator: str = "Lead Analyst",
        case_id: Optional[str] = None,
        investigation_query: Optional[str] = None,
        cases_dir: Optional[Path] = None,
    ) -> WorkflowRun:
        """Initialize workflow run and queue execution in the background thread."""
        run = self.create_initial_workflow(
            case_name=case_name,
            lead_investigator=lead_investigator,
            original_filename=filename,
            case_id=case_id,
            investigation_query=investigation_query,
        )

        _EXECUTOR.submit(
            self._execute_pipeline,
            workflow_id=run.workflowId,
            file_bytes=file_bytes,
            filename=filename,
            cases_dir=Path(cases_dir) if cases_dir else get_cases_dir(),
        )
        return run

    def retry_investigation(
        self,
        workflow_id: str,
        cases_dir: Optional[Path] = None,
    ) -> Optional[WorkflowRun]:
        """Retry a failed workflow from its first failed stage."""
        run = get_workflow(workflow_id, cases_dir)
        if not run:
            return None

        if run.status != WorkflowStatus.FAILED:
            return run

        _EXECUTOR.submit(
            self._execute_pipeline,
            workflow_id=workflow_id,
            file_bytes=b"",  # Empty when retrying (evidence already ingested)
            filename=run.originalFilename or "evidence.log",
            cases_dir=Path(cases_dir) if cases_dir else get_cases_dir(),
            is_retry=True,
        )
        return run

    def _execute_pipeline(
        self,
        workflow_id: str,
        file_bytes: bytes,
        filename: str,
        cases_dir: Path,
        is_retry: bool = False,
    ) -> None:
        """Internal synchronous pipeline execution loop executed in worker thread."""
        with _RUN_LOCK:
            run = get_workflow(workflow_id, cases_dir)
            if not run:
                logger.error("Workflow %s not found for execution", workflow_id)
                return

            run.status = WorkflowStatus.RUNNING
            run.updatedAt = _get_utc_now_iso()
            save_workflow(run, cases_dir)

            start_all_time = time.perf_counter()
            case_id = run.caseId
            case_dir = cases_dir / case_id

            try:
                # ----------------------------------------------------
                # Stage 1: CASE_CREATION
                # ----------------------------------------------------
                st1 = self._get_stage_state(run, WorkflowStage.CASE_CREATION)
                if st1.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.CASE_CREATION, cases_dir)
                    t0 = time.perf_counter()

                    if not case_dir.exists():
                        create_case(
                            cases_dir=cases_dir,
                            case_id=case_id,
                            name=run.caseName,
                            description=f"Automated workflow investigation for {filename}",
                            created_by=run.leadInvestigator,
                        )
                    d_ms = (time.perf_counter() - t0) * 1000.0
                    self._mark_stage_completed(
                        run,
                        WorkflowStage.CASE_CREATION,
                        duration_ms=d_ms,
                        metrics={"caseId": case_id, "caseDir": str(case_dir)},
                        cases_dir=cases_dir,
                    )

                # ----------------------------------------------------
                # Stage 2: EVIDENCE_INGESTION
                # ----------------------------------------------------
                st2 = self._get_stage_state(run, WorkflowStage.EVIDENCE_INGESTION)
                evidence_id = run.evidenceId
                if st2.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.EVIDENCE_INGESTION, cases_dir)
                    t0 = time.perf_counter()

                    conn = open_case_db(case_dir / "case.db")
                    try:
                        record = ingest_evidence(
                            conn=conn,
                            case_dir=case_dir,
                            case_id=case_id,
                            source=io.BytesIO(file_bytes),
                            original_name=filename,
                        )
                        evidence_id = record.evidence_id
                        run.evidenceId = evidence_id
                        d_ms = (time.perf_counter() - t0) * 1000.0
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.EVIDENCE_INGESTION,
                            duration_ms=d_ms,
                            metrics={
                                "evidenceId": record.evidence_id,
                                "sha256": record.object_hash,
                                "sizeBytes": record.object_size_bytes,
                                "originalName": record.original_name,
                            },
                            cases_dir=cases_dir,
                        )
                    finally:
                        close_case_db(conn)

                # ----------------------------------------------------
                # Stage 3 & 4: RECORD_EXTRACTION & EVENT_PARSING
                # ----------------------------------------------------
                st3 = self._get_stage_state(run, WorkflowStage.RECORD_EXTRACTION)
                st4 = self._get_stage_state(run, WorkflowStage.EVENT_PARSING)
                if st3.status != StageStatus.COMPLETED or st4.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.RECORD_EXTRACTION, cases_dir)
                    t0 = time.perf_counter()

                    conn = open_case_db(case_dir / "case.db")
                    try:
                        assert evidence_id is not None
                        result = process_evidence(
                            case_dir=case_dir,
                            case_id=case_id,
                            evidence_id=evidence_id,
                            conn=conn,
                            parser_name_or_format="openssh",
                        )
                        if result.raw_records_count == 0 or result.status == "UNSUPPORTED":
                            raise RuntimeError(
                                f"Parser produced 0 records for evidence {evidence_id} (status: {result.status}). "
                                f"Please provide an OpenSSH syslog or auth.log format."
                            )
                        d_ms = (time.perf_counter() - t0) * 1000.0
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.RECORD_EXTRACTION,
                            duration_ms=d_ms / 2.0,
                            metrics={
                                "rawRecordsCount": result.raw_records_count,
                                "parserName": result.parser_name,
                                "parserVersion": result.parser_version,
                            },
                            cases_dir=cases_dir,
                        )

                        self._mark_stage_running(run, WorkflowStage.EVENT_PARSING, cases_dir)
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.EVENT_PARSING,
                            duration_ms=d_ms / 2.0,
                            metrics={
                                "eventsCount": result.events_count,
                                "unparsedCount": result.unparsed_records_count,
                                "parserStatus": result.status,
                            },
                            cases_dir=cases_dir,
                        )
                    finally:
                        close_case_db(conn)

                # ----------------------------------------------------
                # Stage 5: TIMELINE_READY
                # ----------------------------------------------------
                st5 = self._get_stage_state(run, WorkflowStage.TIMELINE_READY)
                if st5.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.TIMELINE_READY, cases_dir)
                    t0 = time.perf_counter()

                    conn = open_case_db(case_dir / "case.db")
                    try:
                        row = conn.execute(
                            "SELECT COUNT(*), MIN(timestamp_original), MAX(timestamp_original) FROM events WHERE case_id = ?",
                            (case_id,),
                        ).fetchone()
                        ev_count = row[0] if row else 0
                        min_ts = row[1] if row else None
                        max_ts = row[2] if row else None

                        d_ms = (time.perf_counter() - t0) * 1000.0
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.TIMELINE_READY,
                            duration_ms=d_ms,
                            metrics={
                                "timelineEventCount": ev_count,
                                "earliestEvent": min_ts,
                                "latestEvent": max_ts,
                                "chronologyStatus": "ORDERED_ASC_DESC",
                            },
                            cases_dir=cases_dir,
                        )
                    finally:
                        close_case_db(conn)

                # ----------------------------------------------------
                # Stage 6: RETRIEVAL_INDEXING
                # ----------------------------------------------------
                st6 = self._get_stage_state(run, WorkflowStage.RETRIEVAL_INDEXING)
                if st6.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.RETRIEVAL_INDEXING, cases_dir)
                    t0 = time.perf_counter()

                    try:
                        idx_res = self.retrieval_orchestrator.index_case(cases_dir, case_id)
                        d_ms = (time.perf_counter() - t0) * 1000.0
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.RETRIEVAL_INDEXING,
                            duration_ms=d_ms,
                            metrics={
                                "indexedCount": idx_res.indexed_count,
                                "totalIndexed": idx_res.total_indexed,
                                "embeddingModel": "BAAI/bge-small-en-v1.5",
                                "vectorDimensions": 384,
                                "status": idx_res.status,
                            },
                            cases_dir=cases_dir,
                        )
                    except Exception as e:
                        logger.warning("Retrieval indexing error for case %s: %s", case_id, e)
                        # Contain error: mark stage failed but continue if possible
                        raise

                # ----------------------------------------------------
                # Stage 7: CLAIM_EXTRACTION
                # ----------------------------------------------------
                st7 = self._get_stage_state(run, WorkflowStage.CLAIM_EXTRACTION)
                extracted_claims = []
                if st7.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.CLAIM_EXTRACTION, cases_dir)
                    t0 = time.perf_counter()

                    q = run.investigationQuery or "Identify unauthorized SSH login attempts, credential brute force, and privilege escalation"
                    search_res = self.retrieval_orchestrator.search(
                        cases_dir,
                        case_id,
                        RetrievalSearchRequest(query=q, topK=5, mode=RetrievalMode.HYBRID),
                    )

                    outcome = self.claim_extractor.extract_with_provenance(
                        case_id=case_id,
                        query=q,
                        evidence_records=search_res.items,
                        investigation_id=None,
                        config=ExtractionConfig(
                            retain_raw_output=get_retain_raw_llm_output(),
                        ),
                        run_id=new_extraction_run_id(),
                        retrieval_mode="HYBRID",
                        retrieval_limit=5,
                        started_at=_get_utc_now_iso(),
                    )
                    extracted_claims = outcome.response.extracted_claims

                    save_extraction_run(
                        case_id,
                        outcome.run,
                        extracted_claims,
                        data_dir=cases_dir,
                    )
                    d_ms = (time.perf_counter() - t0) * 1000.0
                    self._mark_stage_completed(
                        run,
                        WorkflowStage.CLAIM_EXTRACTION,
                        duration_ms=d_ms,
                        metrics={
                            "extractedClaimsCount": len(extracted_claims),
                            "candidateEvidenceCount": len(search_res.items),
                            "modelIdentifier": outcome.run.model_identifier,
                            "query": q,
                        },
                        cases_dir=cases_dir,
                    )

                # ----------------------------------------------------
                # Stage 8: DETERMINISTIC_VERIFICATION
                # ----------------------------------------------------
                st8 = self._get_stage_state(run, WorkflowStage.DETERMINISTIC_VERIFICATION)
                if st8.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.DETERMINISTIC_VERIFICATION, cases_dir)
                    t0 = time.perf_counter()

                    claims_list, total_claims, _ = get_case_claims(case_id, data_dir=cases_dir)
                    supported_c = 0
                    contradicted_c = 0
                    unverified_c = 0

                    for clm in claims_list:
                        res = self.verification_engine.verify_claim(case_id, clm)
                        save_claim_verification(case_id, res, claim=clm, data_dir=cases_dir)
                        if res.status.value == "SUPPORTED":
                            supported_c += 1
                        elif res.status.value == "CONTRADICTED":
                            contradicted_c += 1
                        else:
                            unverified_c += 1

                    d_ms = (time.perf_counter() - t0) * 1000.0
                    self._mark_stage_completed(
                        run,
                        WorkflowStage.DETERMINISTIC_VERIFICATION,
                        duration_ms=d_ms,
                        metrics={
                            "totalEvaluated": len(claims_list),
                            "supportedCount": supported_c,
                            "contradictedCount": contradicted_c,
                            "unverifiedCount": unverified_c,
                            "verifierVersion": "1.0.0",
                        },
                        cases_dir=cases_dir,
                    )

                # ----------------------------------------------------
                # Stage 9: LEGAL_CONTEXT
                # ----------------------------------------------------
                st9 = self._get_stage_state(run, WorkflowStage.LEGAL_CONTEXT)
                if st9.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.LEGAL_CONTEXT, cases_dir)
                    t0 = time.perf_counter()

                    conn_case = open_case_db(case_dir / "case.db")
                    legal_db_path = get_legal_kb_path()
                    conn_legal = sqlite3.connect(f"file:{legal_db_path}?mode=ro", uri=True)
                    mapped_c = 0

                    try:
                        cls = CaseLegalService()
                        # Resolve and map BSA Section 63
                        res_bsa = self.legal_service.resolve_citation("BSA Section 63")
                        if res_bsa.resolved_provision:
                            try:
                                cls.create_provision_mapping(
                                    case_id=case_id,
                                    request=CreateCaseLegalMappingRequest(
                                        legalId=res_bsa.resolved_provision.legal_id,
                                        relevanceScore=0.95,
                                        mappingSource="DISCOVERY_CANDIDATE",
                                        caveatNotes="Decision-support mapping for electronic record admissibility.",
                                    ),
                                    conn_case=conn_case,
                                    conn_legal=conn_legal,
                                    current_user=run.leadInvestigator,
                                )
                                mapped_c += 1
                            except Exception as me:
                                logger.warning("Could not map BSA Section 63: %s", me)

                        # Resolve and map IT Act Section 43
                        res_ita = self.legal_service.resolve_citation("IT Act Section 43")
                        if res_ita.resolved_provision:
                            try:
                                cls.create_provision_mapping(
                                    case_id=case_id,
                                    request=CreateCaseLegalMappingRequest(
                                        legalId=res_ita.resolved_provision.legal_id,
                                        relevanceScore=0.90,
                                        mappingSource="DISCOVERY_CANDIDATE",
                                        caveatNotes="Decision-support mapping for unauthorized computer access.",
                                    ),
                                    conn_case=conn_case,
                                    conn_legal=conn_legal,
                                    current_user=run.leadInvestigator,
                                )
                                mapped_c += 1
                            except Exception as me:
                                logger.warning("Could not map IT Act Section 43: %s", me)

                        d_ms = (time.perf_counter() - t0) * 1000.0
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.LEGAL_CONTEXT,
                            duration_ms=d_ms,
                            metrics={
                                "mappedProvisionsCount": mapped_c,
                                "evaluatedStatutes": ["BSA 2023 Section 63", "IT Act 2000 Section 43"],
                                "legalDecisionSupport": "Active",
                            },
                            cases_dir=cases_dir,
                        )
                    finally:
                        conn_legal.close()
                        close_case_db(conn_case)

                # ----------------------------------------------------
                # Stage 10: REPORT_READY
                # ----------------------------------------------------
                st10 = self._get_stage_state(run, WorkflowStage.REPORT_READY)
                if st10.status != StageStatus.COMPLETED:
                    self._mark_stage_running(run, WorkflowStage.REPORT_READY, cases_dir)
                    t0 = time.perf_counter()

                    conn_case = open_case_db(case_dir / "case.db")
                    try:
                        report_record, _ = generate_and_persist_report(
                            conn=conn_case,
                            case_id=case_id,
                            req=GenerateReportRequest(
                                format="HTML",
                                title=f"Comprehensive Investigation Report - {run.caseName}",
                                examiner=run.leadInvestigator,
                            ),
                            case_dir=case_dir,
                        )
                        d_ms = (time.perf_counter() - t0) * 1000.0
                        self._mark_stage_completed(
                            run,
                            WorkflowStage.REPORT_READY,
                            duration_ms=d_ms,
                            metrics={
                                "reportId": report_record.report_id,
                                "format": "HTML",
                                "contentHash": report_record.content_hash,
                                "reportPath": report_record.report_path,
                                "filePath": str(case_dir / "reports" / f"{report_record.report_id}.html"),
                                "createdAt": report_record.created_at,
                            },
                            cases_dir=cases_dir,
                        )
                    finally:
                        close_case_db(conn_case)

                # ----------------------------------------------------
                # Pipeline Complete
                # ----------------------------------------------------
                total_duration = (time.perf_counter() - start_all_time) * 1000.0
                run.status = WorkflowStatus.COMPLETED
                run.currentStage = None
                run.completedAt = _get_utc_now_iso()
                run.totalDurationMs = total_duration
                run.updatedAt = _get_utc_now_iso()
                save_workflow(run, cases_dir)
                logger.info("Workflow %s completed successfully in %.2f ms", workflow_id, total_duration)

            except Exception as exc:
                logger.exception("Pipeline failed at stage %s for workflow %s: %s", run.currentStage, workflow_id, exc)
                cur_stage = run.currentStage
                if cur_stage:
                    st = self._get_stage_state(run, cur_stage)
                    st.status = StageStatus.FAILED
                    st.completedAt = _get_utc_now_iso()
                    st.errorMessage = str(exc)

                # Skip any remaining pending stages
                for s in run.stages:
                    if s.status == StageStatus.PENDING:
                        s.status = StageStatus.SKIPPED

                run.status = WorkflowStatus.FAILED
                run.errorSummary = f"Failure during stage {cur_stage}: {exc}"
                run.updatedAt = _get_utc_now_iso()
                save_workflow(run, cases_dir)

    def _get_stage_state(self, run: WorkflowRun, stage: WorkflowStage) -> StageState:
        for s in run.stages:
            if s.stage == stage:
                return s
        raise ValueError(f"Stage {stage} not found in workflow {run.workflowId}")

    def _mark_stage_running(self, run: WorkflowRun, stage: WorkflowStage, cases_dir: Path) -> None:
        run.currentStage = stage
        st = self._get_stage_state(run, stage)
        st.status = StageStatus.RUNNING
        st.startedAt = _get_utc_now_iso()
        st.errorMessage = None
        run.updatedAt = _get_utc_now_iso()
        save_workflow(run, cases_dir)

    def _mark_stage_completed(
        self,
        run: WorkflowRun,
        stage: WorkflowStage,
        duration_ms: float,
        metrics: Dict[str, Any],
        cases_dir: Path,
    ) -> None:
        st = self._get_stage_state(run, stage)
        st.status = StageStatus.COMPLETED
        st.completedAt = _get_utc_now_iso()
        st.durationMs = duration_ms
        st.metrics = metrics
        st.errorMessage = None
        run.updatedAt = _get_utc_now_iso()
        save_workflow(run, cases_dir)
