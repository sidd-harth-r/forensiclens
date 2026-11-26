"""
Apache / Nginx Access Log Parser (FR-04, FR-05, FR-06, FR-07).

Parses Common Log Format (CLF) and Combined Log Format HTTP access records,
normalizing CLF timestamps cleanly with 'EXACT' confidence and classifying IPs.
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

_APACHE_COMBINED_RE = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+(?P<user>\S+)\s+\[(?P<timestamp>[^\]]+)\]\s+'
    r'"(?P<method>[A-Z]+)\s+(?P<path>\S+)(?:\s+(?P<protocol>[^"]+))?"\s+'
    r'(?P<status>\d{3})\s+(?P<bytes>\S+)'
    r'(?:\s+"(?P<referer>[^"]*)"\s+"(?P<user_agent>[^"]*)")?.*$'
)


class ApacheLogParser(BaseParser):
    """Parser for Apache / Nginx HTTP access logs (Common & Combined formats)."""

    @property
    def parser_name(self) -> str:
        return "apache"

    @property
    def parser_version(self) -> str:
        return "1.0.0"

    @property
    def supported_format(self) -> str:
        return "APACHE"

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

            m = _APACHE_COMBINED_RE.match(line_text)
            if not m:
                raw_rec = RawRecord(
                    record_no=record_no,
                    line_number=line_num,
                    byte_start=byte_start,
                    byte_end=byte_end,
                    raw_text=line_text,
                    parse_status="UNPARSED",
                    parse_error="Unrecognized Apache/Nginx log line",
                )
                records.append(ParsedRecord(raw_rec, None, self.parser_name, self.parser_version, evidence_id))
                unparsed_count += 1
                continue

            ts_orig, ts_utc, ts_conf, tz_ass = normalize_timestamp_detailed(
                m.group("timestamp"), reference_time=reference_time, assumed_tz=assumed_tz
            )
            src_ip = m.group("ip")
            user = m.group("user")
            if user == "-":
                user = None
            status_code = int(m.group("status"))
            severity = "INFO"
            if status_code >= 500:
                severity = "ERROR"
            elif status_code in (401, 403, 404) or status_code >= 400:
                severity = "WARNING"

            method = m.group("method")
            path = m.group("path")
            event_type = "HTTP_AUTH_FAILURE" if status_code in (401, 403) else "HTTP_REQUEST"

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
                source="Apache",
                host=None,
                event_type=event_type,
                severity=severity,
                user_value=user,
                src_ip=src_ip,
                src_ip_scope=classify_ip_scope(src_ip),
                process="httpd",
                command_value=method,
                resource=path,
                message=f'{method} {path} -> HTTP {status_code}',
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
