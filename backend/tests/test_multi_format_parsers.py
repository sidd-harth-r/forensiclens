"""
Focused test suite for multi-format parsers, format detection, timestamp rollover,
sudo privilege escalation parsing, and parser coverage metrics (FR-04..FR-07).
"""

from __future__ import annotations

import io
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cases.database import close_case_db, initialize_case_db
from app.evidence.service import ingest_evidence
from app.parsers.apache import ApacheLogParser
from app.parsers.base import normalize_timestamp_detailed
from app.parsers.csv_parser import CSVLogParser
from app.parsers.json_parser import JSONLogParser
from app.parsers.openssh import OpenSSHParser
from app.parsers.registry import get_parser, list_formats, list_parsers
from app.parsers.service import process_evidence
from app.parsers.syslog import GenericSyslogParser


def test_registry_contains_all_supported_parsers():
    names = list_parsers()
    formats = list_formats()
    for n in ("openssh", "syslog", "json", "csv", "apache"):
        assert n in names
    for fmt in ("OPENSSH", "SYSLOG", "JSON", "CSV", "APACHE"):
        assert fmt in formats
    assert isinstance(get_parser("JSON"), JSONLogParser)
    assert isinstance(get_parser("CSV"), CSVLogParser)
    assert isinstance(get_parser("APACHE"), ApacheLogParser)
    assert isinstance(get_parser("SYSLOG"), GenericSyslogParser)


def test_timestamp_year_inference_and_month_rollover():
    # Normal same-year syslog inference
    ref = datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc)
    orig, utc, conf, tz_ass = normalize_timestamp_detailed(
        "Jan 15 10:20:30", reference_time=ref, assumed_tz="UTC"
    )
    assert orig == "Jan 15 10:20:30"
    assert utc == "2026-01-15T10:20:30Z"
    assert conf == "INFERRED_YEAR"
    assert tz_ass == "UTC"

    # Dec->Jan rollover: file metadata from Jan 2 2026, log entry is Dec 31 -> must infer 2025!
    ref_jan = datetime(2026, 1, 2, 8, 0, tzinfo=timezone.utc)
    orig2, utc2, conf2, tz_ass2 = normalize_timestamp_detailed(
        "Dec 31 23:55:00", reference_time=ref_jan, assumed_tz="Asia/Kolkata"
    )
    assert orig2 == "Dec 31 23:55:00"
    assert utc2 == "2025-12-31T18:25:00Z"  # 23:55+05:30 -> 18:25Z
    assert conf2 == "INFERRED_YEAR"
    assert tz_ass2 == "Asia/Kolkata"

    # Naive ISO without timezone with explicit assumed_tz -> ASSUMED_TZ
    _, utc3, conf3, tz_ass3 = normalize_timestamp_detailed(
        "2026-05-10T12:00:00", assumed_tz="UTC"
    )
    assert utc3 == "2026-05-10T12:00:00Z"
    assert conf3 == "ASSUMED_TZ"
    assert tz_ass3 == "UTC"


def test_openssh_parses_sudo_privilege_escalation():
    line = "Nov  2 10:32:03 forensic-host sudo: admin : TTY=pts/0 ; PWD=/home/admin ; USER=root ; COMMAND=/usr/bin/cat /etc/shadow\n"
    res = OpenSSHParser().parse(line, evidence_id="EV_SUDO")
    assert res.parsed_lines == 1
    assert res.coverage_ratio == 1.0
    ev = res.records[0].event
    assert ev is not None
    assert ev.event_type == "PROCESS_EXECUTION"
    assert ev.severity == "WARNING"
    assert ev.user_value == "admin"
    assert ev.resource == "root"
    assert ev.command_value == "/usr/bin/cat /etc/shadow"


def test_json_csv_apache_and_syslog_parsers_end_to_end(tmp_path: Path):
    cases_dir = tmp_path / "cases"
    c_dir = cases_dir / "CASE-FMT"
    conn = initialize_case_db(c_dir / "case.db", "CASE-FMT", "Multi-format test")
    try:
        # 1. JSONL (extensionless auto-sniffed!)
        jsonl_bytes = (
            '{"timestamp": "2026-10-01T10:00:00Z", "event_type": "AUTH_FAILURE", "user": "root", "src_ip": "203.0.113.5", "message": "SSH fail"}\n'
            'CORRUPT_JSON_LINE\n'
        ).encode("utf-8")
        ev_json = ingest_evidence(conn, c_dir, "CASE-FMT", io.BytesIO(jsonl_bytes), "events_dump")
        r_json = process_evidence(c_dir, "CASE-FMT", ev_json.evidence_id, conn=conn)
        assert r_json.parser_name == "json"
        assert r_json.raw_records_count == 2
        assert r_json.events_count == 1
        assert r_json.unparsed_records_count == 1
        assert r_json.status == "PARTIAL"

        # 2. CSV (with header row preserved cleanly)
        csv_bytes = (
            "timestamp,user,src_ip,event_type,message\n"
            "2026-10-01T11:00:00Z,alice,10.0.0.5,AUTH_SUCCESS,Login OK\n"
            "bad,row\n"
        ).encode("utf-8")
        ev_csv = ingest_evidence(conn, c_dir, "CASE-FMT", io.BytesIO(csv_bytes), "export.csv")
        r_csv = process_evidence(c_dir, "CASE-FMT", ev_csv.evidence_id, conn=conn)
        assert r_csv.parser_name == "csv"
        assert r_csv.raw_records_count == 3
        assert r_csv.events_count == 1
        assert r_csv.unparsed_records_count == 1

        # 3. Apache access log (auto-detected)
        apache_bytes = (
            '203.0.113.99 - bob [15/Jan/2026:10:20:30 +0000] "POST /admin/login HTTP/1.1" 401 512\n'
        ).encode("utf-8")
        ev_ap = ingest_evidence(conn, c_dir, "CASE-FMT", io.BytesIO(apache_bytes), "web_access.log")
        r_ap = process_evidence(c_dir, "CASE-FMT", ev_ap.evidence_id, conn=conn)
        assert r_ap.parser_name == "apache"
        assert r_ap.events_count == 1
        assert r_ap.status == "PARSED"

        # 4. Generic Linux syslog (cron / systemd)
        sys_bytes = (
            "Jan 15 10:20:30 srv01 cron[555]: (root) CMD (/usr/local/bin/backup.sh)\n"
        ).encode("utf-8")
        ev_sys = ingest_evidence(conn, c_dir, "CASE-FMT", io.BytesIO(sys_bytes), "messages.log")
        r_sys = process_evidence(
            c_dir,
            "CASE-FMT",
            ev_sys.evidence_id,
            conn=conn,
            reference_time=datetime(2026, 2, 1, tzinfo=timezone.utc),
            assumed_tz="UTC",
        )
        assert r_sys.parser_name == "syslog"
        assert r_sys.events_count == 1

        # 5. Explicitly unsupported random binary format
        unk_bytes = b"\x00\x01\x02BINARY_PROPRIETARY_HEADER\xff\xfe\n"
        ev_unk = ingest_evidence(conn, c_dir, "CASE-FMT", io.BytesIO(unk_bytes), "blob.dat")
        r_unk = process_evidence(c_dir, "CASE-FMT", ev_unk.evidence_id, conn=conn)
        assert r_unk.status == "UNSUPPORTED"
        assert r_unk.raw_records_count == 0
    finally:
        close_case_db(conn)
