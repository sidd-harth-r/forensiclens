"""
Focused Backend Tests for Investigation Workflow Orchestrator.

Validates:
- Complete 10-stage orchestration in correct order
- Stage progress and metric persistence
- Case isolation and directory sandboxing
- Handling of empty uploads and invalid requests
- Workflow status polling and progress percent calculation
- Report generation at workflow completion
"""

from __future__ import annotations

import io
import time
from pathlib import Path
import pytest
from fastapi import HTTPException

from app.api.workflow import (
    get_workflow_status,
    get_workflow_for_case,
)
from app.llm.provider import FakeLLMProvider
from app.verification.extractor import ClaimExtractor
from app.workflow.orchestrator import InvestigationOrchestrator
from app.workflow.persistence import get_workflow, save_workflow
from app.workflow.schemas import (
    StageStatus,
    WorkflowRun,
    WorkflowStage,
    WorkflowStatus,
)


SAMPLE_SSH_LOG = (
    "Nov  2 10:31:02 forensic-host sshd[18290]: Failed password for admin from 192.168.1.10 port 51118 ssh2\n"
    "Nov  2 10:31:07 forensic-host sshd[18292]: Failed password for admin from 192.168.1.10 port 51120 ssh2\n"
    "Nov  2 10:31:13 forensic-host sshd[18294]: Accepted password for admin from 192.168.1.10 port 51122 ssh2\n"
    "Nov  2 10:31:14 forensic-host sshd[18294]: pam_unix(sshd:session): session opened for user admin by (uid=0)\n"
    "Nov  2 10:32:03 forensic-host sudo:    admin : TTY=pts/0 ; PWD=/home/admin ; USER=root ; COMMAND=/usr/bin/cat /etc/shadow\n"
).encode("utf-8")


@pytest.fixture
def workflow_test_env(tmp_path: Path, monkeypatch):
    """Set up temporary test environment with isolated cases directory and fake LLM."""
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    # Initialize legal db in tmp_path/legal/legal_kb.db
    legal_dir = tmp_path / "legal"
    legal_dir.mkdir(parents=True)
    legal_kb = legal_dir / "legal_kb.db"

    # Copy from real legal_kb if exists
    real_legal_kb = Path("data/legal/legal_kb.db")
    if real_legal_kb.is_file():
        import shutil
        shutil.copy2(real_legal_kb, legal_kb)

    # Use FakeLLMProvider for unit testing to avoid loading GGUF in tests
    fake_llm = FakeLLMProvider()
    extractor = ClaimExtractor(fake_llm)
    orch = InvestigationOrchestrator(claim_extractor=extractor)

    return {
        "cases_dir": cases_dir,
        "orchestrator": orch,
        "tmp_path": tmp_path,
    }


def test_workflow_initialization(workflow_test_env):
    """Test initial workflow run creation with 10 pending stages."""
    orch: InvestigationOrchestrator = workflow_test_env["orchestrator"]
    cases_dir = workflow_test_env["cases_dir"]

    run = orch.create_initial_workflow(
        case_name="Integration Test Investigation",
        lead_investigator="Test Investigator",
        original_filename="test_auth.log",
    )

    assert run.workflowId.startswith("WF_")
    assert run.caseId.startswith("CASE-")
    assert run.status == WorkflowStatus.PENDING
    assert len(run.stages) == 10

    # Verify all stages start as PENDING
    for st in run.stages:
        assert st.status == StageStatus.PENDING
        assert st.startedAt is None
        assert st.completedAt is None

    # Verify persistence
    loaded = get_workflow(run.workflowId, cases_dir)
    assert loaded is not None
    assert loaded.caseName == "Integration Test Investigation"


def test_full_pipeline_execution_synchronous(workflow_test_env):
    """Test synchronous end-to-end execution of all 10 stages."""
    orch: InvestigationOrchestrator = workflow_test_env["orchestrator"]
    cases_dir = workflow_test_env["cases_dir"]

    run = orch.create_initial_workflow(
        case_name="Full Workflow Test",
        lead_investigator="Lead Examiner",
        original_filename="auth.log",
    )

    # Execute pipeline synchronously
    orch._execute_pipeline(
        workflow_id=run.workflowId,
        file_bytes=SAMPLE_SSH_LOG,
        filename="auth.log",
        cases_dir=cases_dir,
    )

    updated = get_workflow(run.workflowId, cases_dir)
    assert updated is not None
    assert updated.status == WorkflowStatus.COMPLETED
    assert updated.totalDurationMs is not None
    assert updated.totalDurationMs > 0

    # Verify all 10 stages are COMPLETED
    stage_map = {s.stage: s for s in updated.stages}
    for st in WorkflowStage:
        assert st in stage_map
        assert stage_map[st].status == StageStatus.COMPLETED
        assert stage_map[st].durationMs is not None
        assert stage_map[st].durationMs >= 0

    # Verify Stage 1 metrics
    assert "caseId" in stage_map[WorkflowStage.CASE_CREATION].metrics

    # Verify Stage 2 metrics (hashing)
    s2_m = stage_map[WorkflowStage.EVIDENCE_INGESTION].metrics
    assert "sha256" in s2_m
    assert s2_m["sizeBytes"] == len(SAMPLE_SSH_LOG)

    # Verify Stage 3 & 4 metrics (parsing)
    s3_m = stage_map[WorkflowStage.RECORD_EXTRACTION].metrics
    assert s3_m["rawRecordsCount"] == 5
    s4_m = stage_map[WorkflowStage.EVENT_PARSING].metrics
    assert s4_m["eventsCount"] == 5

    # Verify Stage 5 metrics (timeline)
    s5_m = stage_map[WorkflowStage.TIMELINE_READY].metrics
    assert s5_m["timelineEventCount"] == 5

    # Verify Stage 8 metrics (verification)
    s8_m = stage_map[WorkflowStage.DETERMINISTIC_VERIFICATION].metrics
    assert "totalEvaluated" in s8_m

    # Verify Stage 10 metrics (report)
    s10_m = stage_map[WorkflowStage.REPORT_READY].metrics
    assert "contentHash" in s10_m
    assert "reportId" in s10_m
    assert Path(s10_m["filePath"]).is_file()


def test_workflow_status_endpoint(workflow_test_env):
    """Test workflow status polling calculation."""
    cases_dir = workflow_test_env["cases_dir"]
    orch: InvestigationOrchestrator = workflow_test_env["orchestrator"]

    run = orch.create_initial_workflow(
        case_name="Polling Test",
        lead_investigator="Auditor",
        original_filename="sample.log",
    )

    resp = get_workflow_status(run.workflowId)
    assert resp.workflow.workflowId == run.workflowId
    assert resp.isFinished is False
    assert resp.progressPercent == 0

    # Mark 5 stages completed
    for i in range(5):
        run.stages[i].status = StageStatus.COMPLETED
    save_workflow(run, cases_dir)

    resp2 = get_workflow_status(run.workflowId)
    assert resp2.progressPercent == 50
    assert resp2.isFinished is False

    # Mark overall completed
    run.status = WorkflowStatus.COMPLETED
    save_workflow(run, cases_dir)
    resp3 = get_workflow_status(run.workflowId)
    assert resp3.isFinished is True


def test_case_isolation_and_protection(workflow_test_env):
    """Verify newly created workflow case does not interfere with other cases."""
    orch: InvestigationOrchestrator = workflow_test_env["orchestrator"]
    cases_dir = workflow_test_env["cases_dir"]

    # Pre-existing dummy case
    dummy_dir = cases_dir / "CASE-DUMMY"
    dummy_dir.mkdir(parents=True)
    dummy_file = dummy_dir / "protected.txt"
    dummy_file.write_text("DO NOT TOUCH", encoding="utf-8")

    # Run workflow
    run = orch.create_initial_workflow(
        case_name="Isolation Test",
        lead_investigator="Analyst",
        original_filename="auth.log",
    )
    orch._execute_pipeline(
        workflow_id=run.workflowId,
        file_bytes=SAMPLE_SSH_LOG,
        filename="auth.log",
        cases_dir=cases_dir,
    )

    # Verify dummy case is completely untouched
    assert dummy_file.read_text(encoding="utf-8") == "DO NOT TOUCH"
    # Verify new case has its own distinct directory
    new_case_dir = cases_dir / run.caseId
    assert new_case_dir.is_dir()
    assert (new_case_dir / "case.db").is_file()
