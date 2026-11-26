"""
Generic Linux Syslog parser (FR-04, FR-05, FR-06, FR-07).

Parses standard BSD syslog and ISO-8601 syslog lines across general Linux services
(`sudo`, `su`, `cron`, `systemd`, `kernel`, `auditd`, etc.) while preserving byte offsets.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Optional

from app.parsers.base import (
    BaseParser,
    ParsedEvent,
    ParsedRecord,
    ParseResult,
    RawRecord,
    classify_ip_scope,
    iter_lines_with_offsets,
    normalize_timestamp_detailed,
)

_SYSLOG_LINE_RE = re.compile(
    r"^(?:"
    r"(?P<ts_bsd>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})|"
    r"(?P<ts_iso>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
    r")\s+"
    r"(?:(?P<host>[a-zA-Z0-9_.-]+)\s+)?"
    r"(?P<process>[a-zA-Z0-9_./-]+)(?:\[(?P<pid>\d{1,10})\])?:\s*"
    r"(?P<message>.*)$"
)
_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_SUDO_RE = re.compile(
    r"^\s*(?P<user>[A-Za-z0-9_.-]+)\s*:\s*(?:[^;]*;\s*)*USER=(?P<target_user>\S+)\s*;\s*COMMAND=(?P<command>.+)$"
)
_CRON_RE = re.compile(r"^\((?P<user>[^)]+)\)\s+CMD\s+\((?P<command>.+)\)$")


class GenericSyslogParser(BaseParser):
    """Modular parser for general Linux syslog artifacts."""

    @property
    def parser_name(self) -> str:
        return "syslog"

    @property
    def parser_version(self) -> str:
        return "1.0.0"

    @property
    def supported_format(self) -> str:
        return "SYSLOG"

    def parse(
        self,
        source: str | bytes | Path | BinaryIO,
        evidence_id: str,
        *,
        encoding: str = "utf-8",
        reference_time: Optional[datetime] = None,
        assumed_tz: Optional[str] = None,
    ) -> ParseResult:
        records: list[ParsedRecord] = []
        parsed_count = 0
        partial_count = 0
        unparsed_count = 0

        for record_no, line_num, byte_start, byte_end, line_text in iter_lines_with_offsets(
            source, encoding=encoding
        ):
            if not line_text or not line_text.strip():
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error="Empty line",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            m = _SYSLOG_LINE_RE.match(line_text)
            if not m:
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error="Unrecognized syslog header",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            raw_ts = m.group("ts_bsd") or m.group("ts_iso")
            ts_orig, ts_utc, ts_conf, tz_ass = normalize_timestamp_detailed(
                raw_ts, reference_time=reference_time, assumed_tz=assumed_tz
            )
            host = m.group("host")
            process = m.group("process")
            pid = int(m.group("pid")) if m.group("pid") and m.group("pid").isdigit() else None
            msg = m.group("message")

            event_type = "SYSTEM_EVENT"
            severity = "INFO"
            user_val: Optional[str] = None
            cmd_val: Optional[str] = None
            resource_val: Optional[str] = None

            sudo_m = _SUDO_RE.match(msg) if process.lower() == "sudo" else None
            cron_m = _CRON_RE.match(msg) if "cron" in process.lower() else None
            if sudo_m:
                event_type = "PROCESS_EXECUTION"
                severity = "WARNING"
                user_val = sudo_m.group("user")
                resource_val = sudo_m.group("target_user")
                cmd_val = sudo_m.group("command").strip()
            elif cron_m:
                event_type = "PROCESS_EXECUTION"
                user_val = cron_m.group("user")
                cmd_val = cron_m.group("command").strip()
            elif "error" in msg.lower() or "fail" in msg.lower() or "denied" in msg.lower():
                severity = "WARNING"

            ip_match = _IP_RE.search(msg)
            src_ip = ip_match.group(0) if ip_match else None

            raw_rec = RawRecord(
                record_no=record_no,
                line_number=line_num,
                byte_start=byte_start,
                byte_end=byte_end,
                raw_text=line_text,
                parse_status="PARSED",
                parse_error=None,
            )
            event = ParsedEvent(
                timestamp_original=ts_orig,
                timestamp_utc=ts_utc,
                tz_assumed=tz_ass,
                timestamp_confidence=ts_conf,
                source="LinuxSyslog",
                host=host,
                event_type=event_type,
                severity=severity,
                user_value=user_val,
                src_ip=src_ip,
                src_ip_scope=classify_ip_scope(src_ip),
                process=process,
                pid=pid,
                command_value=cmd_val,
                resource=resource_val,
                message=msg,
                parse_status="PARSED",
                line_number=line_num,
                byte_start=byte_start,
                byte_end=byte_end,
            )
            records.append(ParsedRecord(raw_rec, event, self.parser_name, self.parser_version, evidence_id))
            parsed_count += 1

        return ParseResult(
            evidence_id=evidence_id,
            parser_name=self.parser_name,
            parser_version=self.parser_version,
            supported_format=self.supported_format,
            records=records,
            total_lines=len(records),
            parsed_lines=parsed_count,
            partial_lines=partial_count,
            unparsed_lines=unparsed_count,
        )
