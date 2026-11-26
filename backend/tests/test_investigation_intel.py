"""
Comprehensive tests for Milestone 4 Investigation Intelligence (FR-14, FR-15, FR-16, FR-24, FR-25, FR-26, FR-35):
- Offline IP/GeoIP/ASN enrichment
- Entity extraction, SQL persistence, and cross-source alias correlation
- Configurable session grouping keys and SQL persistence
- Temporal pattern matching (presets, custom steps, edge cases)
- Integrity anomaly detection (time reversal, log gap, clock skew, truncated/partial file)
- Timeline uncertainty and integrity markers
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from pathlib import Path

import pytest

from app.api.intelligence import (
    get_case_entities,
    get_case_ip_enrichments,
    get_cross_source_correlation,
    get_integrity_findings,
    run_entity_extraction,
    run_integrity_analysis,
    run_pattern_detection,
)
from app.api.sessions import reconstruct_and_persist_sessions
from app.api.timeline import get_case_timeline
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.correlation.enrichment import OfflineGeoASNStore, classify_ip_scope_detailed, enrich_ip
from app.correlation.entities import canonicalize_entity_value
from app.correlation.patterns import PatternDetectRequest, PatternStep, detect_temporal_patterns
from app.correlation.sessions import reconstruct_sessions
from app.evidence.service import ingest_evidence
from app.parsers.json_parser import JSONLogParser
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result


def test_offline_ip_classification_and_local_geo_store(tmp_path: Path):
    assert classify_ip_scope_detailed("8.8.8.8")["scope"] == "PUBLIC"
    assert classify_ip_scope_detailed("192.168.1.10")["scope"] == "PRIVATE"
    assert classify_ip_scope_detailed("127.0.0.1")["scope"] == "LOOPBACK"
    assert classify_ip_scope_detailed("169.254.10.5")["scope"] == "LINK_LOCAL"
    assert classify_ip_scope_detailed("100.64.5.1")["scope"] == "CGNAT"
    assert classify_ip_scope_detailed("203.0.113.5")["scope"] == "DOCUMENTATION"
    assert classify_ip_scope_detailed("not-an-ip")["scope"] == "INVALID"

    # Without local GeoIP DB: explicit honest status, no fabrication
    no_db = enrich_ip("8.8.8.8", store=OfflineGeoASNStore(entries=[]))
    assert no_db["geoStatus"] == "NO_LOCAL_GEOIP_DB"
    assert no_db["asn"] is None

    # With local JSON prefix dataset: longest-prefix wins
    geo_file = tmp_path / "asn_geo.json"
    geo_file.write_text(
        json.dumps([
            {"cidr": "8.8.0.0/16", "asn": "AS15169", "as_org": "Google LLC", "country": "United States", "country_code": "US", "city": "Mountain View"},
            {"cidr": "8.8.8.0/24", "asn": "AS15169", "as_org": "Google Public DNS", "country": "United States", "country_code": "US", "city": "Anycast"},
        ]),
        encoding="utf-8",
    )
    store = OfflineGeoASNStore(dataset_path=geo_file)
    hit = enrich_ip("8.8.8.8", store=store)
    assert hit["geoStatus"] == "MATCHED"
    assert hit["asn"] == "AS15169"
    assert hit["asOrg"] == "Google Public DNS"
    assert hit["countryCode"] == "US"


@pytest.fixture
def intel_case(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    case_id = "CASE-INTEL-1"
    case_dir = cases_dir / case_id
    case_dir.mkdir(parents=True)
    db_path = case_dir / "case.db"
    conn = initialize_case_db(db_path, case_id, "Intelligence Case")

    # File 1: OpenSSH auth log with brute force -> success -> sudo + reversal + gap + trailing garbage
    ssh_log = (
        "Jan 15 10:00:00 app01 sshd[100]: Failed password for invalid user alice from 8.8.8.8 port 40001 ssh2\n"
        "Jan 15 10:00:20 app01 sshd[100]: Failed password for invalid user alice from 8.8.8.8 port 40002 ssh2\n"
        "Jan 15 10:01:00 app01 sshd[101]: Accepted publickey for alice from 8.8.8.8 port 40003 ssh2\n"
        "Jan 15 10:02:00 app01 sudo: alice : TTY=pts/0 ; PWD=/home/alice ; USER=root ; COMMAND=/usr/bin/cat /etc/shadow\n"
        "Jan 15 10:01:10 app01 sshd[102]: Accepted password for bob from 10.0.0.5 port 40004 ssh2\n"
        "Jan 15 12:30:00 app01 sshd[103]: Failed password for bob from 10.0.0.5 port 40005 ssh2\n"
        "CORRUPT_TRUNCATED_TRAILING_LINE\n"
    ).encode("utf-8")

    ev1 = ingest_evidence(
        conn=conn,
        case_dir=case_dir,
        case_id=case_id,
        source=io.BytesIO(ssh_log),
        original_name="auth.log",
        format_name="OPENSSH",
    )
    p1 = OpenSSHParser().parse(
        ev1.storage_path,
        evidence_id=ev1.evidence_id,
        reference_time=datetime(2026, 1, 15, 13, 0, tzinfo=timezone.utc),
        assumed_tz="UTC",
    )
    persist_parse_result(case_id=case_id, parse_result=p1, conn=conn)

    # File 2: JSON log with Windows-domain alias + FQDN host + ~180s inter-source clock skew for anchor alice/8.8.8.8
    json_lines = "\n".join([
        json.dumps({
            "timestamp": "2026-01-15T10:04:00Z",
            "event_type": "AUTH_SUCCESS",
            "user": "CORP\\alice",
            "src_ip": "8.8.8.8",
            "host": "app01.corp.local",
            "process": "/usr/sbin/sshd",
            "message": "SSO token issued for CORP\\alice",
        }),
        json.dumps({
            "timestamp": "",
            "event_type": "CONFIG_CHANGE",
            "user": "alice",
            "host": "app01",
            "message": "Event lacking timestamp for missing-ts edge case",
        }),
    ]).encode("utf-8")

    ev2 = ingest_evidence(
        conn=conn,
        case_dir=case_dir,
        case_id=case_id,
        source=io.BytesIO(json_lines),
        original_name="app.jsonl",
        format_name="JSON",
    )
    p2 = JSONLogParser().parse(ev2.storage_path, evidence_id=ev2.evidence_id)
    persist_parse_result(case_id=case_id, parse_result=p2, conn=conn)

    yield {"case_id": case_id, "conn": conn, "ev1": ev1, "ev2": ev2}
    close_case_db(conn)


def test_entity_extraction_and_cross_source_correlation(intel_case):
    case_id = intel_case["case_id"]
    conn = intel_case["conn"]

    assert canonicalize_entity_value("PROCESS", "/usr/sbin/sshd") == "sshd"
    res = run_entity_extraction(case_id=case_id, conn=conn)
    assert res["entitiesExtracted"] >= 5
    assert res["eventLinksCreated"] >= 10

    entities = get_case_entities(case_id=case_id, entity_type="USER", auto_extract=False, conn=conn)
    canonical_users = {e["canonicalValue"] for e in entities["items"]}
    assert "alice" in canonical_users
    assert "corp\\alice" in canonical_users

    corr = get_cross_source_correlation(case_id=case_id, conn=conn)
    cross_ips = [c for c in corr["crossSourceEntities"] if c["entityType"] == "IP"]
    assert any(c["canonicalValue"] == "8.8.8.8" and len(c["sources"]) >= 2 for c in cross_ips)

    alias_types = {(a["entityType"], a["rootIdentifier"]) for a in corr["aliasClusters"]}
    assert ("USER", "alice") in alias_types
    assert ("HOST", "app01") in alias_types


def test_session_grouping_keys_and_persistence(intel_case):
    case_id = intel_case["case_id"]
    conn = intel_case["conn"]

    events = [
        {
            "event_id": "E1",
            "timestamp_utc": "2026-01-15T10:00:00Z",
            "event_type": "AUTH_SUCCESS",
            "user_value": "alice",
            "src_ip": "1.1.1.1",
            "host": "h1",
        },
        {
            "event_id": "E2",
            "timestamp_utc": "2026-01-15T10:01:00Z",
            "event_type": "PROCESS_EXECUTION",
            "user_value": "alice",
            "src_ip": "2.2.2.2",
            "host": "h1",
        },
    ]
    # USER_IP splits conflicting IPs; USER merges roaming IP
    assert len(reconstruct_sessions(events, case_id, grouping_key="USER_IP")) == 2
    assert len(reconstruct_sessions(events, case_id, grouping_key="USER")) == 1

    persisted = reconstruct_and_persist_sessions(case_id=case_id, gap_seconds=300, grouping_key="USER_IP", conn=conn)
    assert persisted["sessionsPersisted"] >= 2
    row_cnt = conn.execute("SELECT COUNT(*) FROM sessions WHERE case_id = ?", (case_id,)).fetchone()[0]
    link_cnt = conn.execute("SELECT COUNT(*) FROM session_events WHERE session_id IN (SELECT session_id FROM sessions WHERE case_id = ?)", (case_id,)).fetchone()[0]
    assert row_cnt == persisted["sessionsPersisted"]
    assert link_cnt == persisted["sessionEventLinksPersisted"]


def test_temporal_pattern_presets_and_custom_sequences(intel_case):
    case_id = intel_case["case_id"]
    conn = intel_case["conn"]

    # Persist sessions first so pattern matcher annotates session boundaries
    reconstruct_and_persist_sessions(case_id=case_id, conn=conn)

    bf = run_pattern_detection(
        case_id=case_id,
        payload=PatternDetectRequest(preset="BRUTE_FORCE_THEN_SUCCESS", withinSeconds=600),
        conn=conn,
    )
    assert bf["totalMatches"] >= 1
    assert bf["diagnostics"]["skippedNoTimestampCount"] >= 1
    assert bf["diagnostics"]["outOfOrderEventsDetected"] >= 1

    priv = run_pattern_detection(
        case_id=case_id,
        payload=PatternDetectRequest(preset="AUTH_THEN_PRIV_ESC", withinSeconds=300),
        conn=conn,
    )
    assert priv["totalMatches"] >= 1
    assert any(m["events"][-1]["eventType"] == "PROCESS_EXECUTION" for m in priv["matches"])

    # Tight window rejects 10:01 -> 10:02 sequence when limited to 30s
    tight = detect_temporal_patterns(
        conn,
        case_id,
        PatternDetectRequest(
            steps=[PatternStep(eventType="AUTH_SUCCESS"), PatternStep(eventType="PROCESS_EXECUTION")],
            withinSeconds=30.0,
            equalityFields=["user_value"],
        ),
    )
    assert tight["totalMatches"] == 0


def test_integrity_anomalies_and_timeline_uncertainty_markers(intel_case):
    case_id = intel_case["case_id"]
    conn = intel_case["conn"]

    analysis = run_integrity_analysis(
        case_id=case_id,
        gap_threshold_seconds=3600.0,
        skew_threshold_seconds=60.0,
        conn=conn,
    )
    finding_types = {f["findingType"] for f in analysis["findings"]}
    assert "TIME_REVERSAL" in finding_types
    assert "LOG_GAP" in finding_types
    assert "TRUNCATED_OR_PARTIAL_FILE" in finding_types
    assert "INTER_SOURCE_CLOCK_SKEW" in finding_types

    persisted = get_integrity_findings(case_id=case_id, auto_analyze=False, conn=conn)
    assert persisted["total"] == analysis["totalFindings"]

    # Raw timestamps must not be rewritten despite detected skew
    tl = get_case_timeline(case_id=case_id, page=1, page_size=50, conn=conn)
    assert tl.summary is not None
    assert tl.summary["integrityFindingCount"] == analysis["totalFindings"]
    assert len(tl.summary["limitations"]) >= 1
    assert any(item.integrityWarnings for item in tl.items)
    assert any(item.timestampUncertain for item in tl.items)

    # IP enrichment summary on the case
    ip_summary = get_case_ip_enrichments(case_id=case_id, conn=conn)
    scopes = {item["canonicalIp"]: item["scope"] for item in ip_summary["items"]}
    assert scopes.get("8.8.8.8") == "PUBLIC"
    assert scopes.get("10.0.0.5") == "PRIVATE"
