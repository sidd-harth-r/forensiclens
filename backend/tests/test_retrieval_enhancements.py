"""
Unit & Integration tests for Milestone 3 Retrieval Enhancements:
- Configurable weighted fusion strategy vs RRF
- Extended metadata filters (src_ip_scope, host, source) in both Events API and Retrieval
- Retrieval diagnostics and non-calibrated reranker score note
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from app.api.events import list_case_events
from app.api.retrieval import search_case_evidence
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.evidence.service import ingest_evidence
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.retrieval.documents import RetrievalDocument
from app.retrieval.embeddings import FakeEmbeddingModel
from app.retrieval.fusion import weighted_fusion
from app.retrieval.lexical import LexicalSearchResult
from app.retrieval.reranker import FakeReranker
from app.retrieval.schemas import (
    FusionStrategy,
    RetrievalFilters,
    RetrievalMode,
    RetrievalSearchRequest,
)
from app.retrieval.service import RetrievalOrchestrator
from app.retrieval.vector_store import SemanticSearchResult


def _make_doc(doc_id: str, text: str) -> RetrievalDocument:
    return RetrievalDocument(
        document_id=doc_id,
        raw_record_id=f"RAW_{doc_id}",
        case_id="CASE-ENH",
        evidence_id="EV_1",
        record_no=1,
        line_number=1,
        byte_start=0,
        byte_end=len(text),
        raw_text=text,
        original_filename="auth.log",
    )


def test_weighted_fusion_formula_and_ordering():
    """Weighted fusion respects normalized lexical/semantic weights."""
    doc_lex = _make_doc("DOC_LEX", "lexical top")
    doc_sem = _make_doc("DOC_SEM", "semantic top")

    lexical = [
        LexicalSearchResult(document_id="DOC_LEX", rank=1, score=5.0, document=doc_lex),
        LexicalSearchResult(document_id="DOC_SEM", rank=2, score=1.0, document=doc_sem),
    ]
    semantic = [
        SemanticSearchResult(document_id="DOC_SEM", rank=1, score=0.95, distance=0.05, metadata={}, document=doc_sem),
        SemanticSearchResult(document_id="DOC_LEX", rank=2, score=0.50, distance=0.50, metadata={}, document=doc_lex),
    ]

    # Semantic heavy -> DOC_SEM wins
    sem_heavy = weighted_fusion(lexical, semantic, lexical_weight=0.2, semantic_weight=0.8)
    assert [r.document_id for r in sem_heavy] == ["DOC_SEM", "DOC_LEX"]
    assert pytest.approx(sem_heavy[0].rrf_score, rel=1e-6) == 0.2 * 0.5 + 0.8 * 1.0

    # Lexical heavy -> DOC_LEX wins
    lex_heavy = weighted_fusion(lexical, semantic, lexical_weight=0.9, semantic_weight=0.1)
    assert [r.document_id for r in lex_heavy] == ["DOC_LEX", "DOC_SEM"]
    assert pytest.approx(lex_heavy[0].rrf_score, rel=1e-6) == 0.9 * 1.0 + 0.1 * 0.5

    # Zero weights fallback safely to 0.5 / 0.5 and obey limit
    fallback = weighted_fusion(lexical, semantic, lexical_weight=0.0, semantic_weight=0.0, limit=1)
    assert len(fallback) == 1
    assert pytest.approx(fallback[0].rrf_score, rel=1e-6) == 0.5 * 1.0 + 0.5 * 0.5


@pytest.fixture
def multi_scope_case(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    case_id = "CASE-RET-ENH"
    case_dir = cases_dir / case_id
    case_dir.mkdir(parents=True)
    db_path = case_dir / "case.db"
    conn = initialize_case_db(db_path, case_id, "Retrieval Enhancement Case")

    log_bytes = (
        "Jan 15 10:00:01 bastion-01 sshd[101]: Failed password for invalid user admin from 8.8.8.8 port 44110 ssh2\n"
        "Jan 15 10:01:02 db-host-02 sshd[102]: Accepted publickey for ops from 10.20.30.40 port 55112 ssh2\n"
        "Jan 15 10:02:03 db-host-02 sudo: ops : TTY=pts/0 ; PWD=/home/ops ; USER=root ; COMMAND=/usr/bin/systemctl restart postgres\n"
    ).encode("utf-8")

    ev = ingest_evidence(
        conn=conn,
        case_dir=case_dir,
        case_id=case_id,
        source=io.BytesIO(log_bytes),
        original_name="auth.log",
        format_name="OPENSSH",
    )
    parse_res = OpenSSHParser().parse(ev.storage_path, evidence_id=ev.evidence_id)
    persist_parse_result(case_id=case_id, parse_result=parse_res, conn=conn)
    close_case_db(conn)

    orch = RetrievalOrchestrator(
        embedding_model=FakeEmbeddingModel(),
        reranker=FakeReranker(),
    )
    return {"case_id": case_id, "db_path": db_path, "orch": orch}


def test_events_api_extended_filters(multi_scope_case):
    case_id = multi_scope_case["case_id"]
    conn = open_case_db(multi_scope_case["db_path"])
    try:
        pub_events = list_case_events(case_id=case_id, src_ip_scope="PUBLIC", conn=conn)
        assert pub_events.total == 1
        assert pub_events.items[0].srcIp == "8.8.8.8"

        priv_events = list_case_events(case_id=case_id, src_ip_scope="PRIVATE", conn=conn)
        assert priv_events.total == 1
        assert priv_events.items[0].srcIp == "10.20.30.40"

        host_events = list_case_events(case_id=case_id, host="db-host-02", conn=conn)
        assert host_events.total == 2

        src_events = list_case_events(case_id=case_id, source="OpenSSH", conn=conn)
        assert src_events.total == 3
    finally:
        close_case_db(conn)


@pytest.mark.parametrize(
    "mode",
    [
        RetrievalMode.KEYWORD_ONLY,
        RetrievalMode.SEMANTIC_ONLY,
        RetrievalMode.HYBRID,
        RetrievalMode.HYBRID_RERANKED,
    ],
)
def test_retrieval_filters_and_diagnostics_across_all_modes(multi_scope_case, mode):
    case_id = multi_scope_case["case_id"]
    orch = multi_scope_case["orch"]

    req = RetrievalSearchRequest(
        query="password",
        mode=mode,
        fusionStrategy=FusionStrategy.WEIGHTED,
        lexicalWeight=0.7,
        semanticWeight=0.3,
        filters=RetrievalFilters(srcIpScope="PUBLIC", host="bastion-01", source="OpenSSH"),
        topK=5,
    )
    resp = search_case_evidence(case_id, payload=req, orchestrator=orch)
    assert resp.total == 1
    assert resp.items[0].src_ip == "8.8.8.8"
    assert resp.items[0].src_ip_scope == "PUBLIC"
    assert resp.items[0].host == "bastion-01"
    assert resp.items[0].source == "OpenSSH"
    assert resp.diagnostics is not None
    assert "latencyMs" in resp.diagnostics
    if mode in (RetrievalMode.HYBRID, RetrievalMode.HYBRID_RERANKED):
        assert resp.diagnostics.get("fusionStrategy") == FusionStrategy.WEIGHTED.value
    else:
        assert resp.diagnostics.get("fusionStrategy") == "NONE"
    if mode == RetrievalMode.HYBRID_RERANKED:
        assert "not a calibrated probability" in (resp.diagnostics.get("rerankerScoreNote") or "").lower()
