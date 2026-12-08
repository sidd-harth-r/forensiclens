"""
ForensicLens Backend application entrypoint.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.cases import router as cases_router
from app.api.evidence import router as evidence_router
from app.api.events import router as events_router
from app.api.timeline import router as timeline_router
from app.api.sessions import router as sessions_router
from app.api.retrieval import router as retrieval_router
from app.api.claims import router as claims_router
from app.api.legal import router as legal_router, case_router as case_legal_router
from app.api.reports import router as reports_router
from app.api.intelligence import router as intelligence_router
from app.api.investigation import router as investigation_router
from app.api.privacy import router as privacy_router
from app.api.behaviour import router as behaviour_router
from app.api.audit import router as audit_router
from app.api.bench import router as bench_router
from app.api.workflow import router as workflow_router
from pathlib import Path

from app.config import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_RERANKER_MODEL,
    OFFLINE_MODE,
    SOFTWARE_VERSION,
    get_cases_dir,
    get_data_dir,
    get_legal_dir,
    get_legal_kb_path,
    get_llm_settings,
    is_auth_required,
)
from app.legal.elements_engine import import_extended_statutes
from app.legal.importer import import_curated_corpus
from app.llm.factory import get_llm_provider, shutdown_llm_provider

logger = logging.getLogger(__name__)


def _ensure_runtime_storage_and_legal_kb() -> None:
    """Create required runtime directories and initialize legal_kb.db on fresh clones."""
    settings = get_llm_settings()
    for directory in (get_data_dir(), get_cases_dir(), get_legal_dir(), settings.models_dir):
        directory.mkdir(parents=True, exist_ok=True)

    kb_path = get_legal_kb_path()
    if not kb_path.is_file():
        curated_path = Path(__file__).resolve().parent / "app" / "legal" / "data" / "curated_corpus.json"
        if curated_path.is_file():
            logger.info("Initializing legal knowledge base at %s", kb_path)
            import_curated_corpus(curated_path, kb_path)
            import_extended_statutes(kb_path)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Initialize storage directories & legal KB if absent, and validate LLM config.
    _ensure_runtime_storage_and_legal_kb()
    settings = get_llm_settings()
    logger.info("Configured LLM provider: %s", settings.provider)
    try:
        yield
    finally:
        # Release the local model (if one was loaded) on shutdown.
        shutdown_llm_provider()


app = FastAPI(
    title="ForensicLens Backend",
    description="Privacy-Preserving, Verifiable Digital Forensics API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware for local Vite frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(cases_router)
app.include_router(evidence_router)
app.include_router(events_router)
app.include_router(timeline_router)
app.include_router(sessions_router)
app.include_router(retrieval_router)
app.include_router(claims_router)
app.include_router(legal_router)
app.include_router(case_legal_router)
app.include_router(reports_router)
app.include_router(intelligence_router)
app.include_router(investigation_router)
app.include_router(privacy_router)
app.include_router(behaviour_router)
app.include_router(audit_router)
app.include_router(bench_router)
app.include_router(workflow_router)


@app.get("/health")
@app.get("/api/health")
def health_check():
    """Return service, local AI model, offline-mode, and authentication readiness."""
    llm_settings = get_llm_settings()
    model_file_exists = False
    if llm_settings.provider == "llama_cpp" and llm_settings.model_path:
        p = llm_settings.models_dir / llm_settings.model_path
        model_file_exists = p.is_file()
    return {
        "status": "ok",
        "service": "forensiclens-backend",
        "version": SOFTWARE_VERSION,
        "offlineMode": OFFLINE_MODE,
        "authRequired": is_auth_required(),
        "models": {
            "llmProvider": llm_settings.provider,
            "llmModelPath": llm_settings.model_path,
            "llmModelAvailable": model_file_exists if llm_settings.provider == "llama_cpp" else True,
            "embeddingModel": DEFAULT_EMBEDDING_MODEL,
            "rerankerModel": DEFAULT_RERANKER_MODEL,
        },
    }
