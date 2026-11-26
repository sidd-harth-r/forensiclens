"""
Tests for Milestone 12 Stretch Requirements (FR-39, FR-40, FR-41):
- Competing hypotheses generation with mandatory counter-evidence & ranking
- Case-isolated NetworkX entity-event graph traversal + hybrid fusion
- Multilingual Hindi Devanagari & Hinglish query normalization + honest BGE-M3 availability status
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.api.investigation import generate_hypotheses_endpoint
from app.api.retrieval import (
    GraphSearchRequest,
    MultilingualSearchRequest,
    get_multilingual_status,
    search_case_graph,
    search_case_multilingual,
)
from app.behaviour.mapper import map_case_behaviours
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.evidence.service import ingest_evidence
from app.investigation.hypotheses import HypothesesRequest, generate_competing_hypotheses
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.retrieval.embeddings import FakeEmbeddingModel
from app.retrieval.graph import build_case_graph, graph_traverse_search
from app.retrieval.multilingual import (
    BILINGUAL_EVAL_QUERIES,
    check_bge_m3_local_availability,
    normalize_multilingual_query,
)
from app.retrieval.reranker import FakeReranker
from app.retrieval.schemas import RetrievalMode
from app.retrieval.service import RetrievalOrchestrator


@pytest.fixture
def stretch_env(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    # Case 1
    c1 = "CASE-STR-01"
    c1_dir = cases_dir / c1
    c1_dir.mkdir(parents=True)
    conn1 = initialize_case_db(c1_dir / "case.db", c1, "Stretch Case 1")
    log1 = (
        "Jan 15 10:00:00 bastion1 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41001 ssh2\n"
        "Jan 15 10:00:10 bastion1 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41002 ssh2\n"
        "Jan 15 10:00:20 bastion1 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41003 ssh2\n"
        "Jan 15 10:01:00 bastion1 sshd[102]: Accepted password for alice from 8.8.8.8 port 41004 ssh2\n"
        "Jan 15 10:01:30 bastion1 sudo: alice : TTY=pts/0 ; PWD=/home/alice ; USER=root ; COMMAND=/bin/cat /etc/shadow\n"
    ).encode("utf-8")
    ev1 = ingest_evidence(conn=conn1, case_dir=c1_dir, case_id=c1, source=io.BytesIO(log1), original_name="auth.log", format_name="OPENSSH")
    p1 = OpenSSHParser().parse(ev1.storage_path, ev1.evidence_id, reference_time=datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc), assumed_tz="UTC")
    persist_parse_result(c1, p1, conn=conn1)
    map_case_behaviours(conn1, c1, persist=True)
    close_case_db(conn1)

    # Case 2 (isolated entity/IP that MUST NOT bleed into Case 1 graph)
    c2 = "CASE-STR-02"
    c2_dir = cases_dir / c2
    c2_dir.mkdir(parents=True)
    conn2 = initialize_case_db(c2_dir / "case.db", c2, "Stretch Case 2")
    log2 = "Jan 15 11:00:00 bastion2 sshd[201]: Accepted password for zed_secret from 198.51.100.77 port 50001 ssh2\n".encode("utf-8")
    ev2 = ingest_evidence(conn=conn2, case_dir=c2_dir, case_id=c2, source=io.BytesIO(log2), original_name="auth2.log", format_name="OPENSSH")
    p2 = OpenSSHParser().parse(ev2.storage_path, ev2.evidence_id, reference_time=datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc), assumed_tz="UTC")
    persist_parse_result(c2, p2, conn=conn2)
    close_case_db(conn2)

    orch = RetrievalOrchestrator(embedding_model=FakeEmbeddingModel(), reranker=FakeReranker())
    return {"c1": c1, "c2": c2, "cases_dir": cases_dir, "orch": orch}


def test_competing_hypotheses_always_include_counter_evidence(stretch_env):
    c1 = stretch_env["c1"]
    conn = open_case_db(stretch_env["cases_dir"] / c1 / "case.db")
    try:
        res = generate_hypotheses_endpoint(
            case_id=c1,
            payload=HypothesesRequest(question="Was alice compromised?"),
            conn=conn,
        )
        assert res["eventsAnalyzed"] == 5
        assert len(res["hypotheses"]) == 3
        assert [h["rank"] for h in res["hypotheses"]] == [1, 2, 3]
        assert res["hypotheses"][0]["hypothesisId"] == "HYP_UNAUTHORIZED_COMPROMISE"
        for h in res["hypotheses"]:
            assert len(h["supportingEvidence"]) >= 1
            assert len(h["counterEvidence"]) >= 1
            assert len(h["missingFactsForResolution"]) >= 1
    finally:
        close_case_db(conn)


def test_entity_event_graph_retrieval_and_case_isolation(stretch_env):
    c1 = stretch_env["c1"]
    orch = stretch_env["orch"]

    conn1 = open_case_db(stretch_env["cases_dir"] / c1 / "case.db")
    try:
        g = build_case_graph(conn1, c1)
        assert g.number_of_nodes() >= 6
        assert "USER:zed_secret" not in g.nodes

        # Searching for IP 8.8.8.8 within max_hops=2 traverses IP -> EVENT -> USER:alice -> EVENT(sudo)
        trav = graph_traverse_search(conn1, c1, "8.8.8.8", max_hops=2, limit=20)
        assert "IP:8.8.8.8" in trav["seedNodes"]
        assert any(e["eventType"] == "AUTH_FAILURE" for e in trav["events"])
    finally:
        close_case_db(conn1)

    res = search_case_graph(
        case_id=c1,
        payload=GraphSearchRequest(query="8.8.8.8", mode=RetrievalMode.HYBRID, maxHops=2, topK=5),
        orchestrator=orch,
    )
    assert res["mode"] == "HYBRID+GRAPH"
    assert len(res["items"]) >= 3
    assert all("zed_secret" not in (it.get("text") or "") for it in res["items"])


def test_multilingual_devanagari_and_hinglish_queries(stretch_env):
    c1 = stretch_env["c1"]
    orch = stretch_env["orch"]

    m_status = get_multilingual_status(c1)
    assert "availableLocally" in m_status
    if not m_status["availableLocally"]:
        assert "BAAI/bge-m3" in (m_status["externalDependencyNote"] or "")

    # Hindi Devanagari query preserves originalQuery verbatim while expanding keywords cleanly
    hi_query = "असफल लॉगिन अमान्य उपयोगकर्ता"
    hi_res = search_case_multilingual(
        case_id=c1,
        payload=MultilingualSearchRequest(query=hi_query, mode=RetrievalMode.KEYWORD_ONLY, topK=5),
        orchestrator=orch,
    )
    assert hi_res["originalQuery"] == hi_query
    assert hi_res["detectedScript"] == "DEVANAGARI"
    assert "Failed" in hi_res["normalizedQuery"]
    assert hi_res["total"] >= 1

    # Hinglish query preserves originalQuery verbatim and matches sudo/root or auth events
    hg_res = search_case_multilingual(
        case_id=c1,
        payload=MultilingualSearchRequest(query="alice galat password", mode=RetrievalMode.KEYWORD_ONLY, topK=5),
        orchestrator=orch,
    )
    assert hg_res["detectedScript"] == "HINGLISH_LATIN"
    assert hg_res["total"] >= 1

    # Validate controlled synthetic bilingual eval set
    for case in BILINGUAL_EVAL_QUERIES:
        norm = normalize_multilingual_query(case["query"])
        assert norm["originalQuery"] == case["query"]
        assert any(term in norm["normalizedQuery"] for term in case["expectedTerms"])
