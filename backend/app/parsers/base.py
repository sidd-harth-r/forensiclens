"""
Base parser interface, data structures, and utilities for ForensicLens.

Defines the pluggable parser contract, provenance-tracking data classes,
and safe parsing utilities. All parsers in ForensicLens must implement
the BaseParser interface.

Schema alignment:
    - Raw records map to the `raw_records` table (docs/DATABASE.md section 4.3).
    - Normalized events map to the `events` table (docs/DATABASE.md section 4.4).
    - Format and parser version map to `evidence_files` (section 4.2).
"""

from __future__ import annotations

import io
import ipaddress
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO, Iterator, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


# ---------------------------------------------------------------------------
# Data Classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RawRecord:
    """
    Represents an unnormalized, raw evidence record with exact provenance.

    Corresponds directly to the `raw_records` database table.
    """

    record_no: int
    line_number: int
    byte_start: int
    byte_end: int
    raw_text: str
    parse_status: str  # 'PARSED', 'PARTIAL', 'UNPARSED'
    parse_error: Optional[str] = None


@dataclass(frozen=True)
class ParsedEvent:
    """
    Canonical normalized forensic event extracted from a raw record.

    Corresponds directly to the `events` database table.
    """

    timestamp_original: Optional[str] = None
    timestamp_utc: Optional[str] = None
    tz_assumed: Optional[str] = None
    timestamp_confidence: Optional[str] = None
    source: Optional[str] = None
    host: Optional[str] = None
    event_type: Optional[str] = None
    severity: Optional[str] = None
    user_value: Optional[str] = None
    src_ip: Optional[str] = None
    src_ip_scope: Optional[str] = None  # 'PUBLIC', 'PRIVATE', 'LOOPBACK', 'LINK_LOCAL', 'UNKNOWN'
    src_port: Optional[int] = None
    process: Optional[str] = None
    pid: Optional[int] = None
    command_value: Optional[str] = None
    resource: Optional[str] = None
    message: Optional[str] = None
    parse_status: str = "PARSED"  # 'PARSED', 'PARTIAL', 'UNPARSED'
    line_number: Optional[int] = None
    byte_start: Optional[int] = None
    byte_end: Optional[int] = None


@dataclass(frozen=True)
class ParsedRecord:
    """
    Pairing of a RawRecord (unparsed provenance) and its optional derived ParsedEvent.
    """

    raw_record: RawRecord
    event: Optional[ParsedEvent]
    parser_name: str
    parser_version: str
    evidence_id: str


@dataclass(frozen=True)
class ParseResult:
    """
    Complete output of a parser run across an evidence artifact.
    """

    evidence_id: str
    parser_name: str
    parser_version: str
    supported_format: str
    records: list[ParsedRecord]
    total_lines: int
    parsed_lines: int
    partial_lines: int
    unparsed_lines: int

    @property
    def coverage_ratio(self) -> float:
        """Share of non-empty lines parsed (PARSED + PARTIAL) in [0.0, 1.0]."""
        if self.total_lines <= 0:
            return 0.0
        return round((self.parsed_lines + self.partial_lines) / self.total_lines, 4)


# ---------------------------------------------------------------------------
# Utility Functions
# ---------------------------------------------------------------------------


def classify_ip_scope(ip_str: Optional[str]) -> Optional[str]:
    """
    Classify an IP address string into a standard scope.

    Returns one of: 'PUBLIC', 'PRIVATE', 'LOOPBACK', 'LINK_LOCAL', 'UNKNOWN'
    or None if ip_str is empty. Matches SQLite check constraint on events.src_ip_scope.
    """
    if not ip_str:
        return None
    try:
        ip = ipaddress.ip_address(ip_str.strip())
        if ip.is_loopback:
            return "LOOPBACK"
        if ip.is_private:
            return "PRIVATE"
        if ip.is_link_local:
            return "LINK_LOCAL"
        if ip.is_global:
            return "PUBLIC"
        return "UNKNOWN"
    except ValueError:
        return "UNKNOWN"


_APACHE_CLF_TS_FORMAT = "%d/%b/%Y:%H:%M:%S %z"


def normalize_timestamp_detailed(
    ts_str: Optional[str],
    *,
    reference_time: Optional[datetime] = None,
    assumed_tz: Optional[str] = None,
) -> tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """
    Inspect and normalize a timestamp string according to PRD Section 10.2 rules.

    Rules:
    1. ISO-8601 with explicit timezone offset -> UTC RFC3339, confidence 'EXACT', tz_assumed=None.
    2. Apache CLF with explicit offset ('15/Jan/2026:10:20:30 +0000') -> UTC RFC3339, 'EXACT'.
    3. ISO-8601 without timezone offset:
       - If `assumed_tz` is supplied -> convert using `assumed_tz`, confidence 'ASSUMED_TZ'.
       - Otherwise -> `timestamp_utc = None`, `timestamp_confidence = None` (never invent timezone).
    4. BSD syslog ('Jan 15 10:20:30', no year, no timezone):
       - If `reference_time` is supplied -> infer year using `reference_time` with Dec->Jan
         month-rollover handling (if parsed date at ref_year is > 7 days after reference_time,
         roll back to ref_year - 1), convert using `assumed_tz or 'UTC'`, confidence 'INFERRED_YEAR'.
       - Otherwise -> `timestamp_utc = None`, `timestamp_confidence = None` (never invent year).

    Returns:
        (timestamp_original, timestamp_utc, timestamp_confidence, tz_assumed)
    """
    if not ts_str:
        return None, None, None, None

    cleaned = ts_str.strip()
    if not cleaned:
        return None, None, None, None

    # 1. Apache / CLF timestamp with explicit offset
    try:
        dt_clf = datetime.strptime(cleaned, _APACHE_CLF_TS_FORMAT)
        utc_dt = dt_clf.astimezone(timezone.utc)
        return cleaned, utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "EXACT", None
    except ValueError:
        pass

    # 2. ISO-8601 parsing
    try:
        iso_compat = cleaned.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_compat)
        if dt.tzinfo is not None:
            utc_dt = dt.astimezone(timezone.utc)
            return cleaned, utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "EXACT", None
        if assumed_tz:
            try:
                tz = ZoneInfo(assumed_tz)
            except ZoneInfoNotFoundError:
                tz = timezone.utc if assumed_tz.upper() == "UTC" else None
            if tz is not None:
                local_dt = dt.replace(tzinfo=tz)
                utc_dt = local_dt.astimezone(timezone.utc)
                return cleaned, utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "ASSUMED_TZ", assumed_tz
        return cleaned, None, None, None
    except (ValueError, TypeError):
        pass

    # 3. BSD Syslog ('Jan 15 10:20:30' / 'Nov  2 10:31:02')
    if reference_time is not None:
        normalized_ws = " ".join(cleaned.split())
        ref_utc = (
            reference_time.astimezone(timezone.utc)
            if reference_time.tzinfo is not None
            else reference_time.replace(tzinfo=timezone.utc)
        )
        effective_tz_name = assumed_tz or "UTC"
        try:
            tz_obj = ZoneInfo(effective_tz_name)
        except ZoneInfoNotFoundError:
            tz_obj = timezone.utc
            effective_tz_name = "UTC"

        # Parse month/day/time without year by testing ref_year and rollover ref_year - 1
        for year_candidate in (ref_utc.year, ref_utc.year - 1):
            try:
                candidate_naive = datetime.strptime(
                    f"{year_candidate} {normalized_ws}", "%Y %b %d %H:%M:%S"
                )
            except ValueError:
                continue
            candidate_local = candidate_naive.replace(tzinfo=tz_obj)
            candidate_utc = candidate_local.astimezone(timezone.utc)
            # If parsing with ref.year places the log > 7 days in the future vs reference_time,
            # assume December->January rollover and try ref.year - 1.
            if year_candidate == ref_utc.year and (candidate_utc - ref_utc) > timedelta(days=7):
                continue
            return (
                cleaned,
                candidate_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "INFERRED_YEAR",
                effective_tz_name,
            )

    return cleaned, None, None, None


def normalize_timestamp(
    ts_str: Optional[str],
    *,
    reference_time: Optional[datetime] = None,
    assumed_tz: Optional[str] = None,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Backward-compatible 3-tuple timestamp normalizer returning
    (timestamp_original, timestamp_utc, timestamp_confidence).
    """
    orig, utc, conf, _tz = normalize_timestamp_detailed(
        ts_str, reference_time=reference_time, assumed_tz=assumed_tz
    )
    return orig, utc, conf


def iter_lines_with_offsets(
    source: str | bytes | Path | BinaryIO,
    encoding: str = "utf-8",
) -> Iterator[tuple[int, int, int, int, str]]:
    """
    Stream lines from a source while calculating exact byte offsets and line numbers.

    Yields:
        (record_no, line_number, byte_start, byte_end, line_text)
        - record_no: 1-based sequential record index
        - line_number: 1-based source line number
        - byte_start: 0-based byte offset where this line starts
        - byte_end: exclusive 0-based byte offset where this line ends (including line terminators)
        - line_text: the line string with trailing \r and \n removed, preserving all internal content
    """
    if isinstance(source, (str, Path)) and (isinstance(source, Path) or Path(source).exists()):
        with open(source, "rb") as f:
            yield from _iter_stream(f, encoding)
    elif isinstance(source, str):
        # In-memory string: encode to bytes to track exact byte offsets
        raw_bytes = source.encode(encoding)
        yield from _iter_stream(io.BytesIO(raw_bytes), encoding)
    elif isinstance(source, bytes):
        yield from _iter_stream(io.BytesIO(source), encoding)
    else:
        # BinaryIO stream
        yield from _iter_stream(source, encoding)


def _iter_stream(
    stream: BinaryIO,
    encoding: str,
) -> Iterator[tuple[int, int, int, int, str]]:
    """Internal helper to stream from an open binary file-like object."""
    offset = 0
    line_number = 1
    record_no = 1

    while True:
        line_bytes = stream.readline()
        if not line_bytes:
            break

        byte_start = offset
        byte_end = offset + len(line_bytes)
        offset = byte_end

        # Decode safely with replacement to ensure invalid encodings never crash the parser
        line_text = line_bytes.decode(encoding, errors="replace").rstrip("\r\n")

        yield (record_no, line_number, byte_start, byte_end, line_text)

        line_number += 1
        record_no += 1


# ---------------------------------------------------------------------------
# Abstract Parser Interface
# ---------------------------------------------------------------------------


class BaseParser(ABC):
    """
    Abstract interface for all ForensicLens log and artifact parsers.

    Every concrete parser must define its metadata (name, version, supported format)
    and provide the `parse` operation.
    """

    @property
    @abstractmethod
    def parser_name(self) -> str:
        """Unique identifier for this parser (e.g. 'openssh')."""
        ...

    @property
    @abstractmethod
    def parser_version(self) -> str:
        """SemVer version string for this parser implementation (e.g. '1.0.0')."""
        ...

    @property
    @abstractmethod
    def supported_format(self) -> str:
        """Canonical format family handled by this parser (e.g. 'OPENSSH')."""
        ...

    @abstractmethod
    def parse(
        self,
        source: str | bytes | Path | BinaryIO,
        evidence_id: str,
        *,
        encoding: str = "utf-8",
    ) -> ParseResult:
        """
        Parse raw evidence into structured RawRecords and ParsedEvents.

        Args:
            source: Raw file path, bytes, string, or open stream.
            evidence_id: Provenance identifier linking records to the source evidence file.
            encoding: Text encoding to use when decoding bytes (default: utf-8).

        Returns:
            ParseResult containing all parsed records and summary statistics.
        """
        ...

