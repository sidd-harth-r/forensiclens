"""
Entity Extraction, Graph Persistence, and Cross-Source Correlation (FR-14, FR-16).

Extracts forensic entities (USER, IP, HOST, PROCESS, COMMAND, RESOURCE) from
persisted normalized events, stores case-isolated records in `entities` and
`event_entities`, resolves explicit heuristic aliases across formats/hosts, and
computes cross-source correlations with provenance and confidence scores.
"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

ENTITY_FIELDS: list[tuple[str, str, str, float]] = [
    ("USER", "user_value", "user_value", 0.95),
    ("IP", "src_ip", "src_ip", 0.98),
    ("HOST", "host", "host", 0.92),
    ("PROCESS", "process", "process", 0.90),
    ("COMMAND", "command_value", "command_value", 0.95),
    ("RESOURCE", "resource", "resource", 0.88),
]


def canonicalize_entity_value(entity_type: str, raw_value: str) -> str:
    """
    Produce a deterministic canonical form for an extracted entity without losing identity.
    """
    cleaned = raw_value.strip()
    if entity_type == "USER":
        return cleaned.lower()
    if entity_type == "HOST":
        return cleaned.lower()
    if entity_type == "IP":
        try:
            return str(ipaddress.ip_address(cleaned))
        except ValueError:
            return cleaned.lower()
    if entity_type == "PROCESS":
        # Normalize path prefixes cleanly while preserving name (e.g. /usr/sbin/sshd -> sshd)
        base = os.path.basename(cleaned.replace("\\", "/")).strip()
        return (base or cleaned).lower()
    return cleaned


def _deterministic_entity_id(case_id: str, entity_type: str, canonical_value: str) -> str:
    digest = hashlib.sha256(f"{case_id}|{entity_type}|{canonical_value}".encode("utf-8")).hexdigest()[:16].upper()
    return f"ENT_{digest}"


def extract_and_persist_entities(conn: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    """
    Idempotently extract entities from `events` and persist into `entities` and `event_entities`.
    """
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT event_id, user_value, src_ip, host, process, command_value, resource
        FROM events
        WHERE case_id = ?
        ORDER BY COALESCE(timestamp_utc, timestamp_original) ASC, event_id ASC
        """,
        (case_id,),
    ).fetchall()

    now_utc = datetime.now(timezone.utc).isoformat()
    entity_map: dict[tuple[str, str], dict[str, Any]] = {}
    links: list[tuple[str, str, str, float]] = []

    for row in rows:
        event_id = row["event_id"]
        for ent_type, col_name, field_name, base_conf in ENTITY_FIELDS:
            val = row[col_name]
            if not val or not isinstance(val, str) or not val.strip():
                continue
            canonical = canonicalize_entity_value(ent_type, val)
            if not canonical:
                continue
            key = (ent_type, canonical)
            if key not in entity_map:
                entity_map[key] = {
                    "entity_id": _deterministic_entity_id(case_id, ent_type, canonical),
                    "entity_type": ent_type,
                    "canonical_value": canonical,
                    "confidence": base_conf,
                }
            ent_id = entity_map[key]["entity_id"]
            links.append((event_id, ent_id, field_name, base_conf))

    with conn:
        # Remove prior entity links belonging to this case before reinserting
        conn.execute(
            """
            DELETE FROM event_entities
            WHERE entity_id IN (SELECT entity_id FROM entities WHERE case_id = ?)
            """,
            (case_id,),
        )
        conn.execute("DELETE FROM entities WHERE case_id = ?", (case_id,))

        for ent in entity_map.values():
            conn.execute(
                """
                INSERT INTO entities (entity_id, case_id, entity_type, canonical_value, confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    ent["entity_id"],
                    case_id,
                    ent["entity_type"],
                    ent["canonical_value"],
                    ent["confidence"],
                    now_utc,
                ),
            )

        # Deduplicate (event_id, entity_id, field_name)
        seen_links: set[tuple[str, str, str]] = set()
        for event_id, entity_id, field_name, conf in links:
            k = (event_id, entity_id, field_name)
            if k in seen_links:
                continue
            seen_links.add(k)
            conn.execute(
                """
                INSERT INTO event_entities (event_id, entity_id, field_name, confidence)
                VALUES (?, ?, ?, ?)
                """,
                (event_id, entity_id, field_name, conf),
            )

    return {
        "caseId": case_id,
        "entitiesExtracted": len(entity_map),
        "eventLinksCreated": len(links),
    }


def list_case_entities(
    conn: sqlite3.Connection,
    case_id: str,
    *,
    entity_type: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    List persisted entities with linked event counts and distinct sources.
    """
    conn.row_factory = sqlite3.Row
    sql = """
        SELECT
            ent.entity_id,
            ent.entity_type,
            ent.canonical_value,
            ent.confidence,
            ent.created_at,
            COUNT(DISTINCT ee.event_id) AS event_count,
            COUNT(DISTINCT e.source) AS source_count,
            COUNT(DISTINCT e.evidence_id) AS evidence_count
        FROM entities ent
        LEFT JOIN event_entities ee ON ent.entity_id = ee.entity_id
        LEFT JOIN events e ON ee.event_id = e.event_id
        WHERE ent.case_id = ?
    """
    params: list[Any] = [case_id]
    if entity_type and entity_type.upper() != "ALL":
        sql += " AND ent.entity_type = ?"
        params.append(entity_type.strip().upper())

    sql += """
        GROUP BY ent.entity_id
        ORDER BY event_count DESC, ent.entity_type ASC, ent.canonical_value ASC
    """
    rows = conn.execute(sql, params).fetchall()
    return [
        {
            "entityId": row["entity_id"],
            "entityType": row["entity_type"],
            "canonicalValue": row["canonical_value"],
            "confidence": float(row["confidence"]) if row["confidence"] is not None else 1.0,
            "eventCount": int(row["event_count"]),
            "sourceCount": int(row["source_count"]),
            "evidenceCount": int(row["evidence_count"]),
            "createdAt": row["created_at"],
        }
        for row in rows
    ]


def _normalize_user_alias_root(user_val: str) -> tuple[str, str]:
    """
    Return (short_name, alias_form) for explicit user alias rules:
    - DOMAIN\\user -> ('user', 'windows_domain_qualified')
    - user@domain -> ('user', 'upn_or_email')
    - plain user -> ('user', 'exact')
    """
    low = user_val.strip().lower()
    if "\\" in low:
        return low.split("\\", 1)[1], "WINDOWS_DOMAIN_QUALIFIED"
    if "@" in low:
        return low.split("@", 1)[0], "UPN_AT_DOMAIN"
    return low, "EXACT"


def _normalize_host_alias_root(host_val: str) -> tuple[str, str]:
    low = host_val.strip().lower()
    if "." in low:
        return low.split(".", 1)[0], "FQDN"
    return low, "SHORTNAME"


def correlate_cross_source_events(conn: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    """
    Correlate entities across heterogeneous log sources/evidence files and discover
    explicit identity/host alias clusters with conservative confidence scores.
    """
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT
            e.event_id, e.evidence_id, e.source, e.event_type,
            e.timestamp_utc, e.timestamp_original,
            e.user_value, e.src_ip, e.host, e.process
        FROM events e
        WHERE e.case_id = ?
        ORDER BY COALESCE(e.timestamp_utc, e.timestamp_original) ASC, e.event_id ASC
        """,
        (case_id,),
    ).fetchall()

    # Cross-source tracker by (entity_type, canonical_value)
    appearances: dict[tuple[str, str], dict[str, Any]] = {}
    user_roots: dict[str, set[str]] = defaultdict(set)
    host_roots: dict[str, set[str]] = defaultdict(set)
    co_occurrences: dict[tuple[str, str], dict[str, Any]] = {}

    for row in rows:
        ev_id = row["event_id"]
        src = row["source"] or "UNKNOWN"
        ev_file = row["evidence_id"]
        ts = row["timestamp_utc"] or row["timestamp_original"]

        for ent_type, col_name in (
            ("USER", "user_value"),
            ("IP", "src_ip"),
            ("HOST", "host"),
            ("PROCESS", "process"),
        ):
            val = row[col_name]
            if not val or not isinstance(val, str) or not val.strip():
                continue
            canon = canonicalize_entity_value(ent_type, val)
            key = (ent_type, canon)
            bucket = appearances.setdefault(
                key,
                {
                    "entityType": ent_type,
                    "canonicalValue": canon,
                    "rawVariants": set(),
                    "sources": set(),
                    "evidenceIds": set(),
                    "eventIds": [],
                    "firstSeen": ts,
                    "lastSeen": ts,
                },
            )
            bucket["rawVariants"].add(val.strip())
            bucket["sources"].add(src)
            bucket["evidenceIds"].add(ev_file)
            bucket["eventIds"].append(ev_id)
            if ts and (not bucket["firstSeen"] or ts < bucket["firstSeen"]):
                bucket["firstSeen"] = ts
            if ts and (not bucket["lastSeen"] or ts > bucket["lastSeen"]):
                bucket["lastSeen"] = ts

            if ent_type == "USER":
                root_name, _ = _normalize_user_alias_root(val)
                if root_name:
                    user_roots[root_name].add(canon)
            elif ent_type == "HOST":
                root_host, _ = _normalize_host_alias_root(val)
                if root_host:
                    host_roots[root_host].add(canon)

        # Track (user, src_ip) co-occurrence across events
        if row["user_value"] and row["src_ip"]:
            u_c = canonicalize_entity_value("USER", row["user_value"])
            ip_c = canonicalize_entity_value("IP", row["src_ip"])
            pair_key = (u_c, ip_c)
            pair_bucket = co_occurrences.setdefault(
                pair_key,
                {"user": u_c, "srcIp": ip_c, "sources": set(), "eventIds": []},
            )
            pair_bucket["sources"].add(src)
            pair_bucket["eventIds"].append(ev_id)

    cross_source_entities = []
    for bucket in appearances.values():
        if len(bucket["sources"]) >= 2 or len(bucket["evidenceIds"]) >= 2:
            cross_source_entities.append(
                {
                    "entityType": bucket["entityType"],
                    "canonicalValue": bucket["canonicalValue"],
                    "rawVariants": sorted(bucket["rawVariants"]),
                    "sources": sorted(bucket["sources"]),
                    "evidenceIds": sorted(bucket["evidenceIds"]),
                    "eventCount": len(bucket["eventIds"]),
                    "eventIds": bucket["eventIds"][:50],
                    "firstSeen": bucket["firstSeen"],
                    "lastSeen": bucket["lastSeen"],
                    "confidence": 0.90 if bucket["entityType"] in ("IP", "USER") else 0.80,
                }
            )
    cross_source_entities.sort(key=lambda x: (-len(x["sources"]), -x["eventCount"], x["canonicalValue"]))

    alias_clusters = []
    for root_name, forms in sorted(user_roots.items()):
        if len(forms) >= 2:
            ev_ids = []
            srcs = set()
            for f in forms:
                b = appearances.get(("USER", f))
                if b:
                    ev_ids.extend(b["eventIds"])
                    srcs.update(b["sources"])
            alias_clusters.append(
                {
                    "entityType": "USER",
                    "rootIdentifier": root_name,
                    "aliases": sorted(forms),
                    "rule": "DOMAIN_OR_UPN_SHORTNAME_MATCH",
                    "confidence": 0.78,
                    "sources": sorted(srcs),
                    "eventCount": len(ev_ids),
                    "note": "Heuristic alias linkage across domain-qualified and short username forms; examiner confirmation recommended.",
                }
            )

    for root_host, forms in sorted(host_roots.items()):
        if len(forms) >= 2:
            ev_ids = []
            srcs = set()
            for f in forms:
                b = appearances.get(("HOST", f))
                if b:
                    ev_ids.extend(b["eventIds"])
                    srcs.update(b["sources"])
            alias_clusters.append(
                {
                    "entityType": "HOST",
                    "rootIdentifier": root_host,
                    "aliases": sorted(forms),
                    "rule": "FQDN_TO_SHORTNAME_MATCH",
                    "confidence": 0.80,
                    "sources": sorted(srcs),
                    "eventCount": len(ev_ids),
                    "note": "Heuristic host linkage between FQDN and short hostname.",
                }
            )

    co_occurrence_links = [
        {
            "user": b["user"],
            "srcIp": b["srcIp"],
            "sources": sorted(b["sources"]),
            "eventCount": len(b["eventIds"]),
            "sampleEventIds": b["eventIds"][:20],
        }
        for b in sorted(co_occurrences.values(), key=lambda x: (-len(x["eventIds"]), x["user"], x["srcIp"]))
    ]

    return {
        "caseId": case_id,
        "totalEventsAnalyzed": len(rows),
        "crossSourceEntities": cross_source_entities,
        "aliasClusters": alias_clusters,
        "userIpCoOccurrences": co_occurrence_links,
    }
