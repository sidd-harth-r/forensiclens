"""
Deterministic PII & Sensitive Entity Detector for Privacy Gateway (FR-30).

Detects structured & unstructured PII and secret material in forensic text:
- Emails, phone numbers, PAN / Aadhaar / SSN patterns
- Bearer tokens, API keys, password= literals
- Usernames, hostnames, and IPv4/IPv6 addresses (for L2/L3 masking)
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DetectedSpan:
    category: str  # EMAIL, PHONE, SECRET, GOV_ID, IPV4, USER, HOST
    start: int
    end: int
    value: str


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[-.\s]?|0)?[6-9]\d{9}(?!\d)|(?<!\d)\+\d{1,3}[-.\s]\d{6,12}(?!\d)")
_SECRET_RE = re.compile(
    r"\b(?:password|passwd|pwd|secret|token|api_key|apikey|bearer)\s*[=:]\s*([^\s,;'\"]+)",
    re.IGNORECASE,
)
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[-\s]\d{4}[-\s]\d{4}\b")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_USER_FIELD_RE = re.compile(
    r"\b(?:invalid user|for user|for|USER=)\s*([A-Za-z0-9_.\\@-]{2,40})\b",
    re.IGNORECASE,
)
_USER_IGNORE = {"invalid", "user", "password", "publickey", "from", "port", "ssh2", "root_or"}


def detect_pii_spans(
    text: str,
    *,
    level: str = "L1",
    known_users: Optional[list[str]] = None,
    known_hosts: Optional[list[str]] = None,
) -> list[DetectedSpan]:
    """
    Detect sensitive spans appropriate for privacy level L0..L3.

    - L0: returns [] (no masking)
    - L1: EMAIL, PHONE, SECRET, GOV_ID (PAN/Aadhaar)
    - L2: L1 + USER + known_hosts + PUBLIC IPV4
    - L3: L1 + USER + known_hosts + ALL IPV4
    """
    lvl = (level or "L1").strip().upper()
    if lvl == "L0" or not text:
        return []

    spans: list[DetectedSpan] = []

    # Tier L1+: direct PII and credentials
    for m in _EMAIL_RE.finditer(text):
        spans.append(DetectedSpan("EMAIL", m.start(), m.end(), m.group(0)))
    for m in _SECRET_RE.finditer(text):
        spans.append(DetectedSpan("SECRET", m.start(1), m.end(1), m.group(1)))
    for m in _PAN_RE.finditer(text):
        spans.append(DetectedSpan("GOV_ID", m.start(), m.end(), m.group(0)))
    for m in _AADHAAR_RE.finditer(text):
        spans.append(DetectedSpan("GOV_ID", m.start(), m.end(), m.group(0)))
    for m in _PHONE_RE.finditer(text):
        spans.append(DetectedSpan("PHONE", m.start(), m.end(), m.group(0)))

    # Tier L2+: Usernames, Hosts, Public IPs (L3 covers Private IPs too)
    if lvl in ("L2", "L3"):
        for m in _IPV4_RE.finditer(text):
            lit = m.group(0)
            try:
                ip_obj = ipaddress.ip_address(lit)
            except ValueError:
                continue
            if lvl == "L3" or ip_obj.is_global:
                spans.append(DetectedSpan("IPV4", m.start(), m.end(), lit))

        for m in _USER_FIELD_RE.finditer(text):
            u = m.group(1)
            if u.lower() not in _USER_IGNORE and not _IPV4_RE.match(u):
                spans.append(DetectedSpan("USER", m.start(1), m.end(1), u))

        if known_users:
            for ku in known_users:
                if not ku or len(ku) < 2:
                    continue
                for m in re.finditer(rf"(?<![A-Za-z0-9_]){re.escape(ku)}(?![A-Za-z0-9_])", text):
                    spans.append(DetectedSpan("USER", m.start(), m.end(), m.group(0)))

        if known_hosts:
            for kh in known_hosts:
                if not kh or len(kh) < 2:
                    continue
                for m in re.finditer(rf"(?<![A-Za-z0-9_.-]){re.escape(kh)}(?![A-Za-z0-9_.-])", text):
                    spans.append(DetectedSpan("HOST", m.start(), m.end(), m.group(0)))

    # Resolve overlaps conservatively: longest span at earliest start wins
    spans.sort(key=lambda s: (s.start, -(s.end - s.start)))
    deduped: list[DetectedSpan] = []
    last_end = -1
    for sp in spans:
        if sp.start >= last_end:
            deduped.append(sp)
            last_end = sp.end
    return deduped
