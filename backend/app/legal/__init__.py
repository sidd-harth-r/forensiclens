"""
ForensicLens Legal Knowledge Base & Provision Mapping Subsystem.
"""

from app.legal.schema import (
    initialize_legal_kb,
    get_legal_kb_connection,
)
from app.legal.models import (
    CuratedCorpus,
    LegalProvision,
    LegalElement,
    SourceDocument,
    ImportReport,
)

__all__ = [
    "initialize_legal_kb",
    "get_legal_kb_connection",
    "CuratedCorpus",
    "LegalProvision",
    "LegalElement",
    "SourceDocument",
    "ImportReport",
]
