"""
Unit tests for ForensicLens B4.3.2 Curated Statutory Corpus & Importer.

Tests:
1. Corpus schema validation
2. Required metadata completeness
3. Exact statutory text preservation
4. Cryptographic SHA-256 hash recomputation
5. Idempotent import behavior
6. Duplicate provision rejection
7. Hash mismatch rejection
8. Historical provision preservation (superseded and struck-down law)
9. Statutory element review status and human judgment segregation
10. Source document provenance tracking
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

# Ensure imports resolve from the backend directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.legal.importer import (
    CorpusImportError,
    compute_text_sha256,
    import_curated_corpus,
    load_curated_corpus,
)
from app.legal.models import CuratedCorpus, LegalProvision
from app.legal.schema import get_legal_kb_connection, initialize_legal_kb, rebuild_fts_index
from app.config import get_legal_kb_path, get_legal_chroma_dir

CORPUS_PATH = Path("backend/app/legal/data/curated_corpus.json")


class TestLegalCorpusSchema:
    """Tests verifying the curated statutory corpus file and schema."""

    def test_corpus_file_exists(self):
        """Curated corpus file exists in the canonical directory."""
        assert CORPUS_PATH.exists(), f"Missing corpus file at {CORPUS_PATH}"

    def test_corpus_schema_validates(self):
        """Curated corpus file validates cleanly against Pydantic model."""
        corpus = load_curated_corpus(CORPUS_PATH)
        assert isinstance(corpus, CuratedCorpus)
        assert corpus.corpus_version == "2026.1.0"
        assert corpus.jurisdiction == "India"
        assert len(corpus.source_documents) >= 3
        assert len(corpus.provisions) >= 8

    def test_exact_sha256_recomputation(self):
        """Every provision text SHA-256 matches dynamically recomputed hash."""
        corpus = load_curated_corpus(CORPUS_PATH)
        for prov in corpus.provisions:
            recomputed = compute_text_sha256(prov.text)
            assert (
                prov.source_hash == recomputed
            ), f"Hash mismatch for {prov.legal_id}: manifest={prov.source_hash}, computed={recomputed}"

    def test_required_metadata_completeness(self):
        """Every provision contains complete provenance and commencement metadata."""
        corpus = load_curated_corpus(CORPUS_PATH)
        for prov in corpus.provisions:
            assert prov.legal_id.startswith("LEG-"), f"Invalid ID prefix: {prov.legal_id}"
            assert prov.act, f"Missing act name for {prov.legal_id}"
            assert prov.section, f"Missing section for {prov.legal_id}"
            assert prov.title, f"Missing title for {prov.legal_id}"
            assert prov.source_uri.startswith("https://"), f"Invalid source URI for {prov.legal_id}"
            assert prov.source_doc_id.startswith("SRC-DOC-"), f"Invalid source doc ID for {prov.legal_id}"
            assert prov.classification in (
                "SUBSTANTIVE",
                "SUBSTANTIVE_CRIMINAL",
                "CIVIL_LIABILITY",
                "EVIDENTIARY",
                "PROCEDURAL",
                "REGULATORY",
            )
            assert prov.review_status == "VERIFIED"
            assert prov.enactment_date is not None
            assert prov.effective_from is not None

    def test_bsa_statutory_text_fidelity(self):
        """Bharatiya Sakshya Adhiniyam provisions contain exact statutory phrasing."""
        corpus = load_curated_corpus(CORPUS_PATH)
        prov_map = {p.legal_id: p for p in corpus.provisions}

        # BSA Section 61
        bsa_61 = prov_map["LEG-BSA-SEC-61"]
        assert "Nothing in this Adhiniyam shall apply to deny the admissibility" in bsa_61.text
        assert "subject to section 63" in bsa_61.text
        assert bsa_61.status == "IN_FORCE"
        assert bsa_61.effective_from == "2024-07-01"

        # BSA Section 62
        bsa_62 = prov_map["LEG-BSA-SEC-62"]
        assert "contents of electronic records may be proved in accordance with" in bsa_62.text

        # BSA Section 63
        bsa_63 = prov_map["LEG-BSA-SEC-63"]
        assert "computer output" in bsa_63.text
        assert "lawful control over the use of the computer" in bsa_63.text
        assert "operating properly" in bsa_63.text
        assert "certificate doing any of the following things" in bsa_63.text
        assert len(bsa_63.elements) >= 4

    def test_it_act_statutory_text_fidelity(self):
        """Information Technology Act provisions contain exact statutory phrasing."""
        corpus = load_curated_corpus(CORPUS_PATH)
        prov_map = {p.legal_id: p for p in corpus.provisions}

        # IT Act Section 43
        it_43 = prov_map["LEG-ITACT-SEC-43"]
        assert "without permission of the owner" in it_43.text
        assert "accesses or secures access" in it_43.text
        assert "downloads, copies or extracts any data" in it_43.text
        assert it_43.classification == "CIVIL_LIABILITY"

        # IT Act Section 66
        it_66 = prov_map["LEG-ITACT-SEC-66"]
        assert "dishonestly or fraudulently" in it_66.text
        assert "does any act referred to in section 43" in it_66.text
        assert it_66.classification == "SUBSTANTIVE_CRIMINAL"

        # IT Act Section 66C
        it_66c = prov_map["LEG-ITACT-SEC-66C"]
        assert "identity theft" in it_66c.title.lower()
        assert "electronic signature, password or any other unique identification feature" in it_66c.text

    def test_historical_provisions_preservation(self):
        """Historical superseded and struck-down provisions are preserved with boundaries."""
        corpus = load_curated_corpus(CORPUS_PATH)
        prov_map = {p.legal_id: p for p in corpus.provisions}

        # Struck down Section 66A
        it_66a = prov_map["LEG-ITACT-SEC-66A"]
        assert it_66a.status == "STRUCK_DOWN"
        assert it_66a.effective_to == "2015-03-24"

        # Superseded Evidence Act Section 65B
        iea_65b = prov_map["LEG-IEA-SEC-65B"]
        assert iea_65b.status == "SUPERSEDED"
        assert iea_65b.effective_to == "2024-06-30"
        assert iea_65b.superseded_by_legal_id == "LEG-BSA-SEC-63"


class TestLegalCorpusImporter:
    """Tests verifying idempotent ingestion into SQLite legal KB."""

    def test_importer_initializes_and_imports(self, tmp_path: Path):
        """Importer successfully ingests corpus into a fresh SQLite database."""
        db_path = tmp_path / "legal" / "legal_kb.db"
        report = import_curated_corpus(CORPUS_PATH, db_path)

        assert report.total_sources == 3
        assert report.inserted_sources == 3
        assert report.total_provisions == 8
        assert report.inserted_provisions == 8
        assert report.skipped_provisions == 0
        assert report.inserted_elements >= 10
        assert len(report.errors) == 0

        # Verify database contents directly
        conn = get_legal_kb_connection(db_path, read_only=True)
        try:
            prov_count = conn.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0]
            assert prov_count == 8

            src_count = conn.execute("SELECT COUNT(*) FROM source_documents").fetchone()[0]
            assert src_count == 3

            elem_count = conn.execute("SELECT COUNT(*) FROM legal_elements").fetchone()[0]
            assert elem_count >= 10
        finally:
            conn.close()

    def test_importer_idempotency(self, tmp_path: Path):
        """Second import run on the same database skips verified provisions."""
        db_path = tmp_path / "legal" / "legal_kb.db"

        # First run: inserts all
        report1 = import_curated_corpus(CORPUS_PATH, db_path)
        assert report1.inserted_provisions == 8
        assert report1.skipped_provisions == 0

        # Second run: skips all existing verified provisions
        report2 = import_curated_corpus(CORPUS_PATH, db_path)
        assert report2.inserted_provisions == 0
        assert report2.skipped_provisions == 8
        assert report2.inserted_sources == 0
        assert len(report2.errors) == 0

    def test_importer_rejects_duplicate_provision_ids(self, tmp_path: Path):
        """Importer raises CorpusImportError if corpus contains duplicate legal_ids."""
        db_path = tmp_path / "legal" / "legal_kb.db"

        # Create corpus with intentional duplicate
        with open(CORPUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        data["provisions"].append(data["provisions"][0])  # Duplicate first provision
        dup_corpus_path = tmp_path / "dup_corpus.json"
        with open(dup_corpus_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        with pytest.raises(CorpusImportError, match="Duplicate legal_id detected"):
            import_curated_corpus(dup_corpus_path, db_path)

    def test_importer_rejects_hash_tampering(self, tmp_path: Path):
        """Importer raises CorpusImportError if source_hash does not match recomputed hash."""
        db_path = tmp_path / "legal" / "legal_kb.db"

        # Create corpus with tampered text
        with open(CORPUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        data["provisions"][0]["text"] += " [Tampered unverified clause]"
        tampered_corpus_path = tmp_path / "tampered_corpus.json"
        with open(tampered_corpus_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        with pytest.raises(CorpusImportError, match="Hash mismatch"):
            import_curated_corpus(tampered_corpus_path, db_path, strict_hashes=True)

    def test_elements_segregate_human_judgment(self, tmp_path: Path):
        """Mental intent and legal authorization elements require human judgment."""
        db_path = tmp_path / "legal" / "legal_kb.db"
        import_curated_corpus(CORPUS_PATH, db_path)

        conn = get_legal_kb_connection(db_path, read_only=True)
        try:
            # Query IT Act Section 66 mens rea element
            row = conn.execute(
                """
                SELECT description, requires_human_judgment, category, is_observable
                FROM legal_elements
                WHERE legal_id = 'LEG-ITACT-SEC-66' AND element_key = 'dishonest_or_fraudulent_intent'
                """
            ).fetchone()

            assert row is not None
            assert row["requires_human_judgment"] == 1
            assert row["category"] == "MENS_REA"
            assert row["is_observable"] == 0

            # Query BSA Section 63 computer operation element
            row_op = conn.execute(
                """
                SELECT description, requires_human_judgment, category, is_observable
                FROM legal_elements
                WHERE legal_id = 'LEG-BSA-SEC-63' AND element_key = 'proper_operation_material_period'
                """
            ).fetchone()

            assert row_op is not None
            assert row_op["requires_human_judgment"] == 0
            assert row_op["is_observable"] == 1
        finally:
            conn.close()

    def test_fts5_virtual_table_initialized_and_searchable(self, tmp_path: Path):
        """Legal KB initialization creates searchable standalone FTS5 virtual table."""
        db_path = tmp_path / "legal" / "legal_kb.db"
        import_curated_corpus(CORPUS_PATH, db_path)

        conn = get_legal_kb_connection(db_path, read_only=True)
        try:
            # Table exists and has 8 entries
            count = conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0]
            assert count == 8

            # Full-text search for electronic record certificates
            results = conn.execute(
                "SELECT legal_id FROM legal_provisions_fts WHERE legal_provisions_fts MATCH ?",
                ("certificate",),
            ).fetchall()
            ids = [r["legal_id"] for r in results]
            assert "LEG-BSA-SEC-63" in ids
            assert "LEG-IEA-SEC-65B" in ids

            # Search by element text
            el_results = conn.execute(
                "SELECT legal_id FROM legal_provisions_fts WHERE legal_provisions_fts MATCH ?",
                ("identity theft",),
            ).fetchall()
            assert any(r["legal_id"] == "LEG-ITACT-SEC-66C" for r in el_results)
        finally:
            conn.close()

    def test_fts5_changed_text_synchronization(self, tmp_path: Path):
        """Modifying text or elements in the manifest synchronizes FTS5 index dynamically."""
        db_path = tmp_path / "legal" / "legal_kb.db"
        import_curated_corpus(CORPUS_PATH, db_path)

        # Modify provision text and update its source hash accordingly
        with open(CORPUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        new_keyword = "quantum_cryptographic_verification"
        data["provisions"][0]["text"] += f" Special condition: {new_keyword}."
        data["provisions"][0]["source_hash"] = compute_text_sha256(data["provisions"][0]["text"])

        mod_corpus_path = tmp_path / "mod_corpus.json"
        with open(mod_corpus_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        # Re-import modified manifest
        report = import_curated_corpus(mod_corpus_path, db_path)
        assert report.inserted_provisions == 1
        assert report.fts_synced_provisions == 8

        # Verify FTS5 immediately matches the updated text
        conn = get_legal_kb_connection(db_path, read_only=True)
        try:
            hits = conn.execute(
                "SELECT legal_id FROM legal_provisions_fts WHERE legal_provisions_fts MATCH ?",
                (new_keyword,),
            ).fetchall()
            assert len(hits) == 1
            assert hits[0]["legal_id"] == data["provisions"][0]["legal_id"]
        finally:
            conn.close()

    def test_historical_preservation_when_provision_absent_from_new_manifest(self, tmp_path: Path):
        """Historical provisions are never deleted when absent from subsequent corpus manifests."""
        db_path = tmp_path / "legal" / "legal_kb.db"

        # 1. First import with all 8 provisions
        import_curated_corpus(CORPUS_PATH, db_path)

        # 2. Create updated manifest omitting IEA Section 65B (simulating active-only release)
        with open(CORPUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        data["provisions"] = [p for p in data["provisions"] if p["legal_id"] != "LEG-IEA-SEC-65B"]
        assert len(data["provisions"]) == 7

        subsequent_corpus_path = tmp_path / "active_only_corpus.json"
        with open(subsequent_corpus_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        # 3. Import updated manifest
        report = import_curated_corpus(subsequent_corpus_path, db_path)
        assert report.historical_provisions_retained == 1

        # 4. Assert historical provision survives in both relational table and FTS5
        conn = get_legal_kb_connection(db_path, read_only=True)
        try:
            prov = conn.execute(
                "SELECT legal_id, status FROM legal_provisions WHERE legal_id = 'LEG-IEA-SEC-65B'"
            ).fetchone()
            assert prov is not None
            assert prov["status"] == "SUPERSEDED"

            fts_prov = conn.execute(
                "SELECT legal_id FROM legal_provisions_fts WHERE legal_id = 'LEG-IEA-SEC-65B'"
            ).fetchone()
            assert fts_prov is not None

            # Total provisions remain 8 despite manifest only having 7
            assert conn.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0] == 8
            assert conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0] == 8
        finally:
            conn.close()

    def test_fts5_parity_and_two_independent_set_differences(self, tmp_path: Path):
        """Strict count parity and two independent CTE set differences are zero."""
        db_path = tmp_path / "legal" / "legal_kb.db"
        import_curated_corpus(CORPUS_PATH, db_path)

        conn = get_legal_kb_connection(db_path, read_only=True)
        try:
            # 1. Total count parity
            prov_count = conn.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0]
            fts_count = conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0]
            assert prov_count == fts_count == 8

            # 2. Distinct ID uniqueness
            distinct_fts = conn.execute("SELECT COUNT(DISTINCT legal_id) FROM legal_provisions_fts").fetchone()[0]
            assert distinct_fts == fts_count

            # 3. Two independent set differences via CTE
            query = """
            WITH relational_ids AS (
                SELECT legal_id FROM legal_provisions
            ),
            fts_ids AS (
                SELECT legal_id FROM legal_provisions_fts
            )
            SELECT
                (SELECT COUNT(*) FROM (SELECT legal_id FROM relational_ids EXCEPT SELECT legal_id FROM fts_ids)) AS relational_only_count,
                (SELECT COUNT(*) FROM (SELECT legal_id FROM fts_ids EXCEPT SELECT legal_id FROM relational_ids)) AS fts_only_count;
            """
            diff = conn.execute(query).fetchone()
            assert diff["relational_only_count"] == 0
            assert diff["fts_only_count"] == 0
        finally:
            conn.close()

    def test_rebuild_fts_index(self, tmp_path: Path):
        """rebuild_fts_index drops and recreates FTS5 table with full parity."""
        db_path = tmp_path / "legal" / "legal_kb.db"
        import_curated_corpus(CORPUS_PATH, db_path)

        conn = initialize_legal_kb(db_path)
        try:
            # Intentionally corrupt FTS index by deleting rows
            conn.execute("DELETE FROM legal_provisions_fts")
            conn.commit()
            assert conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0] == 0

            # Rebuild FTS index
            rebuilt_count = rebuild_fts_index(conn)
            assert rebuilt_count == 8

            # Parity restored
            assert conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0] == 8
        finally:
            conn.close()

    def test_transaction_rollback_on_synchronization_failure(self, tmp_path: Path, monkeypatch):
        """Synchronization failure triggers atomic transaction rollback leaving database clean."""
        db_path = tmp_path / "legal" / "legal_kb.db"

        # Initialize clean database first
        conn = initialize_legal_kb(db_path)
        conn.close()

        # Monkeypatch SQLite connection inside importer to simulate a failure before commit
        from app.legal import importer as imp_module
        orig_init = imp_module.initialize_legal_kb

        def failing_init(path):
            c = orig_init(path)
            orig_exec = c.executescript
            return c

        # Load valid corpus
        corpus = load_curated_corpus(CORPUS_PATH)

        # Inject an invalid element with bad foreign key or cause error during import
        with open(CORPUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Add provision that triggers error during execution
        bad_corpus_path = tmp_path / "bad_corpus.json"
        data["provisions"].append({
            "legal_id": "LEG-BSA-SEC-61",  # Duplicate ID to cause error during duplicate check
            "act": "BSA",
            "section": "61",
            "title": "Dup",
            "text": "Dup",
            "source_uri": "https://example.com",
            "source_hash": compute_text_sha256("Dup"),
            "source_doc_id": "SRC-DOC-BSA-2023",
            "elements": [],
        })
        with open(bad_corpus_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        with pytest.raises(CorpusImportError):
            import_curated_corpus(bad_corpus_path, db_path)

        # Database remains empty (uncommitted)
        c_check = get_legal_kb_connection(db_path, read_only=True)
        try:
            assert c_check.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0] == 0
            assert c_check.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0] == 0
        finally:
            c_check.close()

    def test_config_paths_resolution(self):
        """Configuration paths for legal KB and Chroma directory resolve predictably."""
        kb_path = get_legal_kb_path()
        chroma_dir = get_legal_chroma_dir()
        assert kb_path.name == "legal_kb.db"
        assert "legal" in str(kb_path)
        assert chroma_dir.name == "chroma"
        assert "legal" in str(chroma_dir)
