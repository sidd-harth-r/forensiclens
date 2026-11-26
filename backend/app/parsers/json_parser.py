"""
JSON / JSONL Forensic Log Parser (FR-04, FR-05, FR-06, FR-07).

Parses NDJSON / JSON-lines forensic logs and structured JSON event records
with line-level byte-offset provenance preservation.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, Optional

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


def _pick_str(obj: dict[str, Any], *keys: str) -> Optional[str]:
    for k in keys:
        v = obj.get(k)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return None


def _pick_int(obj: dict[str, Any], *keys: str) -> Optional[int]:
    for k in keys:
        v = obj.get(k)
        if v is None:
            continue
        try:
            return int(v)
        except (ValueError, TypeError):
            continue
    return None


class JSONLogParser(BaseParser):
    """Parser for structured JSON-Lines (NDJSON / JSONL) forensic logs."""

    @property
    def parser_name(self) -> str:
        return "json"

    @property
    def parser_version(self) -> str:
        return "1.0.0"

    @property
    def supported_format(self) -> str:
        return "JSON"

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
            stripped = line_text.strip()
            if not stripped:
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

            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error=f"Malformed JSON line: {exc.msg}",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            if not isinstance(obj, dict):
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error="Expected JSON object per line",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            raw_ts = _pick_str(obj, "timestamp", "timestamp_utc", "time", "ts", "@timestamp")
            ts_orig, ts_utc, ts_conf, tz_ass = normalize_timestamp_detailed(
                raw_ts, reference_time=reference_time, assumed_tz=assumed_tz
            )
            src_ip = _pick_str(obj, "src_ip", "source_ip", "client_ip", "ip", "remote_addr")
            msg = _pick_str(obj, "message", "msg", "summary", "detail") or stripped
            event_type = (_pick_str(obj, "event_type", "eventType", "action", "type") or "JSON_EVENT").upper()
            severity = (_pick_str(obj, "severity", "level", "log_level") or "INFO").upper()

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
                source=_pick_str(obj, "source", "service") or "JSON",
                host=_pick_str(obj, "host", "hostname", "computer"),
                event_type=event_type,
                severity=severity,
                user_value=_pick_str(obj, "user", "username", "user_value", "account"),
                src_ip=src_ip,
                src_ip_scope=classify_ip_scope(src_ip),
                src_port=_pick_int(obj, "src_port", "source_port", "port"),
                process=_pick_str(obj, "process", "proc", "app"),
                pid=_pick_int(obj, "pid"),
                command_value=_pick_str(obj, "command", "cmd", "command_value"),
                resource=_pick_str(obj, "resource", "path", "url", "target"),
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
