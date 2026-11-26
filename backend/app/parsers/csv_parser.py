"""
CSV Forensic Log Parser (FR-04, FR-05, FR-06, FR-07).

Header-aware CSV parser preserving raw line text and byte offsets for every row,
recording header line cleanly, and retaining malformed rows as UNPARSED.
"""

from __future__ import annotations

import csv
import io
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


def _get_col(row_dict: dict[str, str], *candidates: str) -> Optional[str]:
    for c in candidates:
        if c in row_dict and row_dict[c] is not None and row_dict[c].strip() != "":
            return row_dict[c].strip()
    return None


class CSVLogParser(BaseParser):
    """Parser for structured CSV forensic log exports."""

    @property
    def parser_name(self) -> str:
        return "csv"

    @property
    def parser_version(self) -> str:
        return "1.0.0"

    @property
    def supported_format(self) -> str:
        return "CSV"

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
        headers: Optional[list[str]] = None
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

            try:
                cols = next(csv.reader(io.StringIO(line_text)))
            except csv.Error as exc:
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error=f"Malformed CSV syntax: {exc}",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            if headers is None:
                headers = [c.strip().lower() for c in cols]
                # Preserve header row as a raw PARTIAL metadata record without fabricating an event
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="PARTIAL",
                    parse_error="CSV header row",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                partial_count += 1
                continue

            if len(cols) != len(headers):
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error=f"CSV column count mismatch (expected {len(headers)}, got {len(cols)})",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            row_map = dict(zip(headers, cols))
            raw_ts = _get_col(row_map, "timestamp", "timestamp_utc", "time", "ts", "datetime")
            ts_orig, ts_utc, ts_conf, tz_ass = normalize_timestamp_detailed(
                raw_ts, reference_time=reference_time, assumed_tz=assumed_tz
            )
            src_ip = _get_col(row_map, "src_ip", "source_ip", "ip", "client_ip", "remote_ip")
            port_s = _get_col(row_map, "src_port", "source_port", "port")
            src_port = int(port_s) if port_s and port_s.isdigit() else None
            pid_s = _get_col(row_map, "pid")
            pid = int(pid_s) if pid_s and pid_s.isdigit() else None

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
                source=_get_col(row_map, "source", "service") or "CSV",
                host=_get_col(row_map, "host", "hostname", "computer"),
                event_type=(_get_col(row_map, "event_type", "action", "type") or "CSV_EVENT").upper(),
                severity=(_get_col(row_map, "severity", "level") or "INFO").upper(),
                user_value=_get_col(row_map, "user", "username", "user_value", "account"),
                src_ip=src_ip,
                src_ip_scope=classify_ip_scope(src_ip),
                src_port=src_port,
                process=_get_col(row_map, "process", "proc"),
                pid=pid,
                command_value=_get_col(row_map, "command", "cmd"),
                resource=_get_col(row_map, "resource", "path", "url", "target"),
                message=_get_col(row_map, "message", "msg", "details", "description") or line_text,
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
