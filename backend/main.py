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
from app.config import get_llm_settings
from app.llm.factory import shutdown_llm_provider

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Validate the LLM configuration at startup (an unsupported provider name or an
    # invalid value stops the server). No model is loaded here.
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


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "forensiclens-backend",
    }
