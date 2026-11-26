"""
Closed-Set Legal Provision Grounding Validator & Statutory Crosswalk (FR-32, FR-34).

Ensures all proposed `legal_id` identifiers belong strictly to verified provisions
present in the authoritative legal knowledge base (`legal_kb.db`). Any invalid,
hallucinated, or unverified `legal_id` is dropped and logged transparently.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

logger = logging.getLogger(__name__)

# Authoritative Indian statutory replacement crosswalk (FR-32 / Sec 13.1)
STATUTORY_CROSSWALK: list[dict[str, str]] = [
    {
        "legacyCode": "LEG-IEA-SEC-65B",
        "legacyAct": "Indian Evidence Act, 1872",
        "legacySection": "65B",
        "currentCode": "LEG-BSA-SEC-63",
        "currentAct": "Bharatiya Sakshya Adhiniyam, 2023",
        "currentSection": "63",
        "effectiveCutoff": "2024-07-01",
        "relationship": "SUPERSEDED_BY",
        "notes": "For proceedings/offences governed prospectively after 2024-07-01, BSA Sec 63 replaces IEA Sec 65B subject to BNSS transition savings.",
    },
    {
        "legacyCode": "LEG-IEA-SEC-65A",
        "legacyAct": "Indian Evidence Act, 1872",
        "legacySection": "65A",
        "currentCode": "LEG-BSA-SEC-62",
        "currentAct": "Bharatiya Sakshya Adhiniyam, 2023",
        "currentSection": "62",
        "effectiveCutoff": "2024-07-01",
        "relationship": "SUPERSEDED_BY",
        "notes": "Special provisions as to evidence relating to electronic record.",
    },
    {
        "legacyCode": "LEG-IPC-SEC-463",
        "legacyAct": "Indian Penal Code, 1860",
        "legacySection": "463/465",
        "currentCode": "LEG-BNS-SEC-336",
        "currentAct": "Bharatiya Nyaya Sanhita, 2023",
        "currentSection": "336",
        "effectiveCutoff": "2024-07-01",
        "relationship": "REPLACED_BY",
        "notes": "Forgery including forged electronic records; applicability turns on offence date.",
    },
    {
        "legacyCode": "LEG-IPC-SEC-420",
        "legacyAct": "Indian Penal Code, 1860",
        "legacySection": "420",
        "currentCode": "LEG-BNS-SEC-318",
        "currentAct": "Bharatiya Nyaya Sanhita, 2023",
        "currentSection": "318",
        "effectiveCutoff": "2024-07-01",
        "relationship": "REPLACED_BY",
        "notes": "Cheating and dishonestly inducing delivery of property.",
    },
    {
        "legacyCode": "LEG-CRPC-SEC-91",
        "legacyAct": "Code of Criminal Procedure, 1973",
        "legacySection": "91",
        "currentCode": "LEG-BNSS-SEC-94",
        "currentAct": "Bharatiya Nagarik Suraksha Sanhita, 2023",
        "currentSection": "94",
        "effectiveCutoff": "2024-07-01",
        "relationship": "REPLACED_BY",
        "notes": "Summons to produce document or other thing (explicitly covers electronic communication).",
    },
]


def validate_legal_ids(
    proposed_ids: list[str],
    conn_legal: sqlite3.Connection,
) -> dict[str, Any]:
    """
    Validate a list of candidate `legal_id` values against `legal_provisions` in `legal_kb.db`.
    Drops unknown/hallucinated IDs, warns and logs them cleanly without fabricating provisions.
    """
    conn_legal.row_factory = sqlite3.Row
    valid_rows = conn_legal.execute(
        """
        SELECT legal_id, act, section, title, status, classification, effective_from, effective_to
        FROM legal_provisions
        """
    ).fetchall()
    valid_map = {str(r["legal_id"]): dict(r) for r in valid_rows}

    accepted: list[dict[str, Any]] = []
    dropped: list[dict[str, str]] = []
    seen: set[str] = set()

    for raw_id in proposed_ids:
        lid = str(raw_id or "").strip()
        if not lid or lid in seen:
            continue
        seen.add(lid)
        if lid in valid_map:
            accepted.append(valid_map[lid])
        else:
            logger.warning("Closed-set legal validator dropped unknown legal_id: %s", lid)
            dropped.append(
                {
                    "legalId": lid,
                    "reason": "NOT_IN_CLOSED_STATUTORY_CORPUS",
                }
            )

    return {
        "accepted": accepted,
        "droppedInvalidIds": dropped,
        "acceptedCount": len(accepted),
        "droppedCount": len(dropped),
    }
