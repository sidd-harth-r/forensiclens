"""
Case-Isolated Entity-Event Graph Retrieval via NetworkX (FR-40).

Builds an isolated in-memory graph per `case_id` over events, entities
(USER, IP, HOST, PROCESS), sessions, and evidence files, executes bounded
multi-hop BFS traversal from query-matched seed nodes, and optionally fuses
graph proximity scores with FTS5/BGE hybrid RRF retrieval.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Optional

import networkx as nx

from app.cases.database import close_case_db, get_case_db_path, open_case_db
from app.retrieval.schemas import RetrievalMode, RetrievalSearchRequest
from app.retrieval.service import RetrievalOrchestrator


def build_case_graph(conn: sqlite3.Connection, case_id: str) -> nx.Graph:
    """
    Construct a case-isolated NetworkX bipartite/heterogeneous entity-event graph.
    Never loads nodes or edges outside `case_id`.
    """
    conn.row_factory = sqlite3.Row
    g = nx.Graph()

    events = conn.execute(
        """
        SELECT event_id, raw_record_id, evidence_id, event_type, severity,
               user_value, src_ip, host, process, message,
               COALESCE(timestamp_utc, timestamp_original) AS ts
        FROM events
        WHERE case_id = ?
        """,
        (case_id,),
    ).fetchall()

    for ev in events:
        ev_node = f"EVENT:{ev['event_id']}"
        g.add_node(
            ev_node,
            kind="EVENT",
            eventId=ev["event_id"],
            rawRecordId=ev["raw_record_id"],
            evidenceId=ev["evidence_id"],
            eventType=ev["event_type"],
            label=ev["event_type"],
            timestamp=ev["ts"],
            message=ev["message"],
        )

        pairs = [
            ("USER", ev["user_value"].strip().lower() if ev["user_value"] else None),
            ("IP", ev["src_ip"].strip() if ev["src_ip"] else None),
            ("HOST", ev["host"].strip().lower() if ev["host"] else None),
            ("PROCESS", ev["process"].strip().lower() if ev["process"] else None),
        ]
        for kind, val in pairs:
            if not val:
                continue
            ent_node = f"{kind}:{val}"
            if ent_node not in g:
                g.add_node(ent_node, kind=kind, label=val)
            g.add_edge(ev_node, ent_node, relation=f"HAS_{kind}")

    # Link sessions if persisted
    try:
        sess_rows = conn.execute(
            """
            SELECT s.session_id, se.event_id
            FROM sessions s
            JOIN session_events se ON s.session_id = se.session_id
            WHERE s.case_id = ?
            """,
            (case_id,),
        ).fetchall()
        for sr in sess_rows:
            s_node = f"SESSION:{sr['session_id']}"
            ev_node = f"EVENT:{sr['event_id']}"
            if ev_node in g:
                if s_node not in g:
                    g.add_node(s_node, kind="SESSION", label=sr["session_id"])
                g.add_edge(ev_node, s_node, relation="IN_SESSION")
    except sqlite3.OperationalError:
        pass

    return g


def _extract_seed_nodes(g: nx.Graph, query: str) -> list[str]:
    low_tokens = set(re.findall(r"[A-Za-z0-9_.:/-]{2,64}", query.lower()))
    seeds: list[str] = []
    for node_id, attrs in g.nodes(data=True):
        label = str(attrs.get("label") or "").lower()
        kind = attrs.get("kind")
        if kind in ("USER", "IP", "HOST", "PROCESS") and label in low_tokens:
            seeds.append(node_id)
        elif kind == "EVENT":
            msg = str(attrs.get("message") or "").lower()
            if any(tok in msg for tok in low_tokens if len(tok) >= 4):
                seeds.append(node_id)
    return seeds[:15]


def graph_traverse_search(
    conn: sqlite3.Connection,
    case_id: str,
    query: str,
    *,
    max_hops: int = 2,
    limit: int = 20,
) -> dict[str, Any]:
    """
    Execute bounded multi-hop BFS over the case graph from query-matched seeds.
    """
    bounded_hops = max(1, min(int(max_hops), 4))
    bounded_limit = max(1, min(int(limit), 100))

    g = build_case_graph(conn, case_id)
    seeds = _extract_seed_nodes(g, query)

    visited_dist: dict[str, int] = {}
    for seed in seeds:
        lengths = nx.single_source_shortest_path_length(g, seed, cutoff=bounded_hops)
        for nid, dist in lengths.items():
            if nid not in visited_dist or dist < visited_dist[nid]:
                visited_dist[nid] = dist

    ranked_events: list[dict[str, Any]] = []
    related_entities: list[dict[str, Any]] = []
    for nid, dist in visited_dist.items():
        attrs = g.nodes[nid]
        score = round(1.0 / (1.0 + dist), 4)
        if attrs.get("kind") == "EVENT":
            ranked_events.append(
                {
                    "eventId": attrs["eventId"],
                    "rawRecordId": attrs.get("rawRecordId"),
                    "evidenceId": attrs.get("evidenceId"),
                    "eventType": attrs.get("eventType"),
                    "timestamp": attrs.get("timestamp"),
                    "message": attrs.get("message"),
                    "hopDistance": dist,
                    "graphScore": score,
                }
            )
        else:
            related_entities.append(
                {
                    "nodeId": nid,
                    "kind": attrs.get("kind"),
                    "label": attrs.get("label"),
                    "hopDistance": dist,
                    "graphScore": score,
                }
            )

    ranked_events.sort(key=lambda e: (-e["graphScore"], e["hopDistance"], e["eventId"]))
    related_entities.sort(key=lambda e: (-e["graphScore"], e["nodeId"]))

    return {
        "caseId": case_id,
        "query": query,
        "maxHops": bounded_hops,
        "graphStats": {"totalNodes": g.number_of_nodes(), "totalEdges": g.number_of_edges()},
        "seedNodes": seeds,
        "events": ranked_events[:bounded_limit],
        "entities": related_entities[:bounded_limit],
    }


def hybrid_graph_search(
    cases_dir: Path,
    case_id: str,
    query: str,
    *,
    orchestrator: Optional[RetrievalOrchestrator] = None,
    mode: RetrievalMode = RetrievalMode.HYBRID,
    max_hops: int = 2,
    top_k: int = 10,
) -> dict[str, Any]:
    """
    Fuse NetworkX graph traversal scores with hybrid retrieval (RRF/keyword) via
    rank-reciprocal fusion while maintaining strict case isolation.
    """
    db_path = get_case_db_path(cases_dir, case_id)
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database '{case_id}' not found.")

    orch = orchestrator or RetrievalOrchestrator()
    ret_resp = orch.search(
        cases_dir,
        case_id,
        RetrievalSearchRequest(query=query, mode=mode, topK=max(top_k, 15)),
    )

    conn = open_case_db(db_path)
    try:
        graph_res = graph_traverse_search(conn, case_id, query, max_hops=max_hops, limit=max(top_k, 20))
    finally:
        close_case_db(conn)

    # Fuse base retrieval ranks with graph traversal ranks (k=60 RRF)
    combined: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(ret_resp.items, start=1):
        rid = item.raw_record_id
        entry = combined.setdefault(
            rid,
            {
                "rawRecordId": rid,
                "eventId": item.event_id,
                "evidenceId": item.evidence_id,
                "text": item.text,
                "timestamp": item.timestamp,
                "retrievalRank": idx,
                "graphHop": None,
                "fusedScore": 0.0,
            },
        )
        entry["fusedScore"] += 1.0 / (60.0 + idx)

    for g_idx, ev in enumerate(graph_res["events"], start=1):
        rid = ev.get("rawRecordId") or ev["eventId"]
        entry = combined.setdefault(
            rid,
            {
                "rawRecordId": rid,
                "eventId": ev["eventId"],
                "evidenceId": ev.get("evidenceId"),
                "text": ev.get("message") or "",
                "timestamp": ev.get("timestamp"),
                "retrievalRank": None,
                "graphHop": ev["hopDistance"],
                "fusedScore": 0.0,
            },
        )
        entry["graphHop"] = ev["hopDistance"]
        entry["fusedScore"] += 1.0 / (60.0 + g_idx)

    merged = sorted(combined.values(), key=lambda x: (-x["fusedScore"], x["rawRecordId"]))[:top_k]
    for rank, m in enumerate(merged, start=1):
        m["finalRank"] = rank
        m["fusedScore"] = round(m["fusedScore"], 6)

    return {
        "caseId": case_id,
        "query": query,
        "mode": f"{mode.value}+GRAPH",
        "maxHops": max_hops,
        "graphStats": graph_res["graphStats"],
        "seedNodes": graph_res["seedNodes"],
        "items": merged,
    }
