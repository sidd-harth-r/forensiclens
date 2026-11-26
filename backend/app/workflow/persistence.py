"""
Workflow Persistence Layer for ForensicLens.

Provides thread-safe in-memory caching and durable on-disk persistence for
investigation workflow execution state.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Dict, List, Optional

from app.config import get_cases_dir
from app.workflow.schemas import WorkflowRun

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_ACTIVE_WORKFLOWS: Dict[str, WorkflowRun] = {}


def _get_global_workflows_dir(cases_dir: Optional[Path] = None) -> Path:
    base = Path(cases_dir) if cases_dir else get_cases_dir()
    wf_dir = base.parent / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    return wf_dir


def save_workflow(run: WorkflowRun, cases_dir: Optional[Path] = None) -> None:
    """Save workflow state to in-memory registry and disk."""
    with _LOCK:
        _ACTIVE_WORKFLOWS[run.workflowId] = run

    c_dir = Path(cases_dir) if cases_dir else get_cases_dir()

    # 1. Save to global workflows directory
    try:
        g_dir = _get_global_workflows_dir(c_dir)
        g_path = g_dir / f"{run.workflowId}.json"
        g_path.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    except Exception as e:
        logger.warning("Failed to save global workflow %s: %s", run.workflowId, e)

    # 2. Save inside isolated case directory if case exists
    if run.caseId:
        try:
            case_dir = c_dir / run.caseId
            if case_dir.is_dir():
                c_path = case_dir / f"workflow_{run.workflowId}.json"
                c_path.write_text(run.model_dump_json(indent=2), encoding="utf-8")
        except Exception as e:
            logger.warning("Failed to save case workflow %s in %s: %s", run.workflowId, run.caseId, e)


def get_workflow(workflow_id: str, cases_dir: Optional[Path] = None) -> Optional[WorkflowRun]:
    """Retrieve workflow state by workflow_id from memory or disk."""
    with _LOCK:
        if workflow_id in _ACTIVE_WORKFLOWS:
            return _ACTIVE_WORKFLOWS[workflow_id]

    c_dir = Path(cases_dir) if cases_dir else get_cases_dir()

    # Try global workflows directory
    g_path = _get_global_workflows_dir(c_dir) / f"{workflow_id}.json"
    if g_path.is_file():
        try:
            data = json.loads(g_path.read_text(encoding="utf-8"))
            run = WorkflowRun.model_validate(data)
            with _LOCK:
                _ACTIVE_WORKFLOWS[workflow_id] = run
            return run
        except Exception as e:
            logger.warning("Error reading workflow file %s: %s", g_path, e)

    # Search case directories if not found in global
    for case_folder in c_dir.glob("CASE-*"):
        candidate = case_folder / f"workflow_{workflow_id}.json"
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                run = WorkflowRun.model_validate(data)
                with _LOCK:
                    _ACTIVE_WORKFLOWS[workflow_id] = run
                return run
            except Exception as e:
                logger.warning("Error reading case workflow file %s: %s", candidate, e)

    return None


def get_case_workflow(case_id: str, cases_dir: Optional[Path] = None) -> Optional[WorkflowRun]:
    """Retrieve the most recent workflow for a case."""
    with _LOCK:
        for wf in reversed(list(_ACTIVE_WORKFLOWS.values())):
            if wf.caseId == case_id:
                return wf

    c_dir = Path(cases_dir) if cases_dir else get_cases_dir()
    case_dir = c_dir / case_id
    if not case_dir.is_dir():
        return None

    # Check for workflow files in case dir
    wf_files = sorted(case_dir.glob("workflow_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if wf_files:
        try:
            data = json.loads(wf_files[0].read_text(encoding="utf-8"))
            return WorkflowRun.model_validate(data)
        except Exception as e:
            logger.warning("Error reading workflow file %s: %s", wf_files[0], e)

    return None
