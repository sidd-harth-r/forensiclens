"""
Offline IP, GeoIP, and ASN Enrichment Module (FR-26).

Provides deterministic RFC-aware IP address classification (PUBLIC, PRIVATE,
LOOPBACK, LINK_LOCAL, CGNAT, MULTICAST, DOCUMENTATION, RESERVED) and strictly
offline local GeoIP / ASN lookup from optional local CSV/JSON datasets.
Zero outbound network calls are ever made.
"""

from __future__ import annotations

import csv
import ipaddress
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.config import get_data_dir

# Built-in RFC special-purpose IPv4 networks beyond Python's basic flags
_CGNAT_NET = ipaddress.IPv4Network("100.64.0.0/10")
_DOC_NETS = (
    ipaddress.IPv4Network("192.0.2.0/24"),
    ipaddress.IPv4Network("198.51.100.0/24"),
    ipaddress.IPv4Network("203.0.113.0/24"),
)
_BENCHMARK_NET = ipaddress.IPv4Network("198.18.0.0/15")


@dataclass(frozen=True)
class GeoASNRecord:
    cidr: str
    network: ipaddress.IPv4Network | ipaddress.IPv6Network
    asn: Optional[str] = None
    as_org: Optional[str] = None
    country: Optional[str] = None
    country_code: Optional[str] = None
    city: Optional[str] = None


class OfflineGeoASNStore:
    """
    Offline prefix lookup backed by an optional local JSON/CSV file or in-memory entries.
    """

    def __init__(self, entries: Optional[list[dict[str, Any]]] = None, dataset_path: Optional[Path] = None) -> None:
        self._records: list[GeoASNRecord] = []
        self._dataset_source: str = "NONE"

        if entries is not None:
            self._load_dicts(entries)
            self._dataset_source = "IN_MEMORY"
            return

        candidate_paths = []
        if dataset_path is not None:
            candidate_paths.append(Path(dataset_path))
        else:
            geo_dir = get_data_dir() / "geoip"
            candidate_paths.extend([geo_dir / "asn_geo.json", geo_dir / "asn_geo.csv"])

        for path in candidate_paths:
            if path.is_file():
                self._load_file(path)
                self._dataset_source = str(path.name)
                break

    @property
    def has_dataset(self) -> bool:
        return len(self._records) > 0

    @property
    def dataset_source(self) -> str:
        return self._dataset_source

    def _load_dicts(self, items: list[dict[str, Any]]) -> None:
        parsed: list[GeoASNRecord] = []
        for item in items:
            cidr_raw = str(item.get("cidr") or "").strip()
            if not cidr_raw:
                continue
            try:
                net = ipaddress.ip_network(cidr_raw, strict=False)
            except ValueError:
                continue
            parsed.append(
                GeoASNRecord(
                    cidr=str(net),
                    network=net,
                    asn=item.get("asn"),
                    as_org=item.get("as_org") or item.get("asOrg"),
                    country=item.get("country"),
                    country_code=item.get("country_code") or item.get("countryCode"),
                    city=item.get("city"),
                )
            )
        # Longest-prefix-first for exact CIDR matching
        parsed.sort(key=lambda r: r.network.prefixlen, reverse=True)
        self._records = parsed

    def _load_file(self, path: Path) -> None:
        if path.suffix.lower() == ".json":
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._load_dicts(raw)
        elif path.suffix.lower() == ".csv":
            with path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                self._load_dicts(list(reader))

    def lookup(self, ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> Optional[GeoASNRecord]:
        for rec in self._records:
            if rec.network.version == ip_obj.version and ip_obj in rec.network:
                return rec
        return None


def classify_ip_scope_detailed(ip_str: Optional[str]) -> dict[str, Any]:
    """
    Classify an IP string strictly offline using Python ipaddress + RFC ranges.
    """
    if not ip_str or not isinstance(ip_str, str) or not ip_str.strip():
        return {
            "valid": False,
            "ip": ip_str,
            "canonicalIp": None,
            "version": None,
            "scope": "UNKNOWN",
            "isReserved": False,
            "rfcNote": "Missing or empty IP address.",
        }

    cleaned = ip_str.strip()
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError:
        return {
            "valid": False,
            "ip": cleaned,
            "canonicalIp": None,
            "version": None,
            "scope": "INVALID",
            "isReserved": False,
            "rfcNote": "Unparseable IP literal.",
        }

    scope = "UNKNOWN"
    rfc_note = "Standard unicast space."
    is_reserved = False

    if ip_obj.is_loopback:
        scope = "LOOPBACK"
        is_reserved = True
        rfc_note = "RFC 1122 / RFC 4291 Loopback address."
    elif ip_obj.is_link_local:
        scope = "LINK_LOCAL"
        is_reserved = True
        rfc_note = "RFC 3927 / RFC 4291 Link-local address."
    elif ip_obj.is_multicast:
        scope = "MULTICAST"
        is_reserved = True
        rfc_note = "Multicast address range."
    elif isinstance(ip_obj, ipaddress.IPv4Address) and any(ip_obj in net for net in _DOC_NETS):
        scope = "DOCUMENTATION"
        is_reserved = True
        rfc_note = "RFC 5737 Documentation/TEST-NET reserved block."
    elif isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NET:
        scope = "CGNAT"
        is_reserved = True
        rfc_note = "RFC 6598 Carrier-Grade NAT shared address space (100.64.0.0/10)."
    elif isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _BENCHMARK_NET:
        scope = "RESERVED"
        is_reserved = True
        rfc_note = "RFC 2544 Benchmarking reserved space."
    elif ip_obj.is_private:
        scope = "PRIVATE"
        is_reserved = True
        rfc_note = "RFC 1918 / RFC 4193 Private/Internal address space."
    elif ip_obj.is_reserved or ip_obj.is_unspecified:
        scope = "RESERVED"
        is_reserved = True
        rfc_note = "Reserved or unspecified address block."
    elif ip_obj.is_global:
        scope = "PUBLIC"
        is_reserved = False
        rfc_note = "Globally routable public IP space."

    return {
        "valid": True,
        "ip": cleaned,
        "canonicalIp": str(ip_obj),
        "version": ip_obj.version,
        "scope": scope,
        "isReserved": is_reserved,
        "rfcNote": rfc_note,
    }


def enrich_ip(
    ip_str: Optional[str],
    store: Optional[OfflineGeoASNStore] = None,
) -> dict[str, Any]:
    """
    Perform purely offline IP classification + local ASN/Geo lookup.
    """
    info = classify_ip_scope_detailed(ip_str)
    result: dict[str, Any] = {
        **info,
        "asn": None,
        "asOrg": None,
        "country": None,
        "countryCode": None,
        "city": None,
        "geoStatus": "NOT_APPLICABLE" if info["isReserved"] or not info["valid"] else "NO_LOCAL_GEOIP_DB",
        "geoSource": "NONE",
    }

    if not info["valid"] or info["scope"] != "PUBLIC":
        return result

    active_store = store or OfflineGeoASNStore()
    if active_store.has_dataset:
        ip_obj = ipaddress.ip_address(info["canonicalIp"])
        match = active_store.lookup(ip_obj)
        if match is not None:
            result["asn"] = match.asn
            result["asOrg"] = match.as_org
            result["country"] = match.country
            result["countryCode"] = match.country_code
            result["city"] = match.city
            result["geoStatus"] = "MATCHED"
            result["geoSource"] = active_store.dataset_source
        else:
            result["geoStatus"] = "UNMATCHED_IN_LOCAL_DB"
            result["geoSource"] = active_store.dataset_source
    return result


def enrich_case_ips(
    conn: sqlite3.Connection,
    case_id: str,
    store: Optional[OfflineGeoASNStore] = None,
) -> list[dict[str, Any]]:
    """
    Enrich all distinct non-null source IPs observed in a case.
    """
    active_store = store or OfflineGeoASNStore()
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT src_ip, COUNT(*) AS event_count,
               MIN(COALESCE(timestamp_utc, timestamp_original)) AS first_seen,
               MAX(COALESCE(timestamp_utc, timestamp_original)) AS last_seen
        FROM events
        WHERE case_id = ? AND src_ip IS NOT NULL AND TRIM(src_ip) != ''
        GROUP BY src_ip
        ORDER BY event_count DESC, src_ip ASC
        """,
        (case_id,),
    ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        enriched = enrich_ip(row["src_ip"], store=active_store)
        enriched["eventCount"] = int(row["event_count"])
        enriched["firstSeen"] = row["first_seen"]
        enriched["lastSeen"] = row["last_seen"]
        results.append(enriched)
    return results
