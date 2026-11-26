"""
Multilingual Forensic Query Adapter (Hindi Devanagari & Hinglish -> Forensic Terms) (FR-41).

Detects query script cleanly, preserves the exact original query verbatim, expands
Hindi / Hinglish forensic terminology into normalized English / log-token search terms,
checks local offline HuggingFace cache for optional dense multilingual `BAAI/bge-m3`
weights (honestly reporting absence without fabricating or downloading models), and
provides a controlled synthetic bilingual evaluation fixture.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Optional

from app.config import get_llm_settings
from app.retrieval.schemas import RetrievalMode, RetrievalSearchRequest
from app.retrieval.service import RetrievalOrchestrator

BGE_M3_MODEL_ID = "BAAI/bge-m3"

# Curated bilingual forensic glossary (Devanagari & Hinglish -> log/event keywords)
BILINGUAL_GLOSSARY: list[tuple[str, str]] = [
    # Devanagari phrases & tokens
    ("असफल लॉगिन", "Failed password"),
    ("लॉगिन असफल", "Failed password"),
    ("गलत पासवर्ड", "Failed password"),
    ("अमान्य उपयोगकर्ता", "invalid user"),
    ("अवैध उपयोगकर्ता", "invalid user"),
    ("सफल लॉगिन", "Accepted"),
    ("सफल प्रवेश", "Accepted"),
    ("सत्र खुला", "session opened"),
    ("सत्र बंद", "session closed"),
    ("रूट अधिकार", "sudo root"),
    ("रूट", "root"),
    ("स्रोत आईपी", "from"),
    ("कनेक्शन बंद", "Connection closed"),
    ("खाता परिवर्तन", "useradd usermod"),
    ("उपयोगकर्ता", "user"),
    ("कमांड", "COMMAND sudo"),
    # Hinglish / Romanized Hindi forensic tokens
    ("asafal login", "Failed password"),
    ("galat password", "Failed password"),
    ("galat user", "invalid user"),
    ("avaidh user", "invalid user"),
    ("safal login", "Accepted"),
    ("kaise aaya", "from"),
    ("kahan se", "from"),
    ("kab hua", "timestamp"),
    ("kitni baar", "count"),
    ("adhikar badhaya", "sudo root"),
    ("kaam kiya", "COMMAND"),
    ("khata banaya", "useradd"),
    ("band kiya", "closed disconnect"),
]

# Controlled synthetic bilingual benchmark queries for FR-41 evaluation
BILINGUAL_EVAL_QUERIES: list[dict[str, Any]] = [
    {
        "id": "BIL-HI-01",
        "language": "hi-Devanagari",
        "query": "असफल लॉगिन अमान्य उपयोगकर्ता",
        "expectedTerms": ["Failed", "password", "AUTH_FAILURE", "invalid"],
    },
    {
        "id": "BIL-HG-01",
        "language": "hinglish",
        "query": "alice ke liye galat password aur root adhikar badhaya",
        "expectedTerms": ["alice", "Failed", "password", "sudo", "root"],
    },
    {
        "id": "BIL-HI-02",
        "language": "hi-Devanagari",
        "query": "सफल लॉगिन रूट कमांड",
        "expectedTerms": ["Accepted", "root", "COMMAND", "sudo"],
    },
]


def check_bge_m3_local_availability() -> dict[str, Any]:
    """
    Inspect standard local HuggingFace cache and MODELS_DIR strictly offline to check
    whether `BAAI/bge-m3` dense multilingual weights are present locally.
    """
    candidates = [
        Path.home() / ".cache" / "huggingface" / "hub" / "models--BAAI--bge-m3",
        get_llm_settings().models_dir / "bge-m3",
    ]
    found_path: Optional[str] = None
    for cand in candidates:
        if cand.is_dir():
            snapshots = cand / "snapshots"
            if (snapshots.is_dir() and any(snapshots.iterdir())) or (cand / "config.json").is_file():
                found_path = str(cand)
                break

    return {
        "modelId": BGE_M3_MODEL_ID,
        "availableLocally": found_path is not None,
        "localPath": found_path,
        "fallbackStrategy": "BILINGUAL_LEXICON_NORMALIZER_PLUS_ENGLISH_HYBRID_RETRIEVAL",
        "externalDependencyNote": (
            None
            if found_path
            else "Dense multilingual weights (BAAI/bge-m3) are absent from local HuggingFace cache; running offline bilingual glossary normalization without model download."
        ),
    }


def detect_query_script(query: str) -> str:
    if re.search(r"[\u0900-\u097F]", query):
        return "DEVANAGARI"
    low = query.lower()
    hinglish_markers = ("asafal", "safal", "galat", "avaidh", "adhikar", "kab", "kahan", "kitni", "kaise", "khata")
    if any(m in low for m in hinglish_markers):
        return "HINGLISH_LATIN"
    return "ENGLISH_LATIN"


def normalize_multilingual_query(query: str) -> dict[str, Any]:
    """
    Preserve the original query verbatim while extracting normalized forensic search terms.
    """
    original = (query or "").strip()
    script = detect_query_script(original)
    expanded_terms: list[str] = []
    matched_rules: list[dict[str, str]] = []

    low = original.lower()
    matched_spans: list[str] = []
    for src_phrase, target_terms in BILINGUAL_GLOSSARY:
        src_low = src_phrase.lower()
        if src_low in low and not any(src_low in prev for prev in matched_spans):
            matched_spans.append(src_low)
            matched_rules.append({"source": src_phrase, "mapped": target_terms})
            for t in target_terms.split():
                if t not in expanded_terms:
                    expanded_terms.append(t)

    # Retain ASCII identifiers (usernames, IPs, ports, hosts) untouched, skipping matched Hinglish words
    consumed_words: set[str] = set()
    for span in matched_spans:
        consumed_words.update(re.findall(r"[A-Za-z0-9_.-]+", span.lower()))
    ascii_tokens = re.findall(r"[A-Za-z0-9_.:/-]{2,64}", original)
    hinglish_stop = {"ke", "liye", "aur", "se", "hua", "kiya", "baar", "me", "ka", "ki"}
    for tok in ascii_tokens:
        low_tok = tok.lower()
        if low_tok not in hinglish_stop and low_tok not in consumed_words and tok not in expanded_terms:
            expanded_terms.append(tok)

    normalized_query = " ".join(expanded_terms) if expanded_terms else original
    return {
        "originalQuery": original,
        "detectedScript": script,
        "normalizedQuery": normalized_query,
        "matchedGlossaryRules": matched_rules,
    }


def multilingual_search(
    cases_dir: Path,
    case_id: str,
    query: str,
    *,
    orchestrator: Optional[RetrievalOrchestrator] = None,
    mode: RetrievalMode = RetrievalMode.KEYWORD_ONLY,
    top_k: int = 10,
) -> dict[str, Any]:
    """
    Translate/expand Hindi or Hinglish queries cleanly while preserving original query
    provenance, and run case-isolated retrieval.
    """
    norm = normalize_multilingual_query(query)
    model_status = check_bge_m3_local_availability()
    orch = orchestrator or RetrievalOrchestrator()

    # Use lexical search or OR-joined expanded keywords cleanly on FTS5 / semantic
    search_resp = orch.search(
        cases_dir,
        case_id,
        RetrievalSearchRequest(
            query=norm["normalizedQuery"],
            mode=mode,
            topK=top_k,
        ),
    )

    return {
        "caseId": case_id,
        "originalQuery": norm["originalQuery"],
        "detectedScript": norm["detectedScript"],
        "normalizedQuery": norm["normalizedQuery"],
        "matchedGlossaryRules": norm["matchedGlossaryRules"],
        "multilingualModelStatus": model_status,
        "retrievalMode": search_resp.retrieval_mode.value,
        "total": search_resp.total,
        "items": [item.model_dump(by_alias=True) for item in search_resp.items],
    }
