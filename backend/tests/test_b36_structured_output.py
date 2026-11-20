"""
Regression tests for B3.6 Structured Output Correction.

Covers:
1. All 11 schema properties are required.
2. Nullable properties accept null.
3. Schema property ordering matches the prompt example.
4. Single-event evidence can generate one claim.
5. Multi-event evidence can generate multiple claims.
6. No duplicate claims are introduced to satisfy the example.
7. Invalid or fabricated citation IDs are rejected.
8. Missing timestamp components are not invented.
9. Missing optional evidence attributes remain null.
10. Extraction still produces UNVERIFIED claims.
11. Deterministic verification remains separate.
12. Prompt version is correctly persisted in extraction provenance.
"""

from __future__ import annotations

import json
import re

import pytest

from app.llm.llamacpp_provider import CLAIM_TYPES, build_claims_json_schema
from app.llm.provider import ExtractionConfig, FakeLLMProvider
from app.verification.extractor import (
    EXTRACTION_PROMPT_VERSION,
    OUTPUT_SCHEMA_VERSION,
    SYSTEM_EXTRACTION_INSTRUCTION,
    SYSTEM_PROMPT_SHA256,
    ClaimExtractor,
    ExtractionOutcome,
)
from app.verification.schemas import (
    ClaimType,
    ExtractionMethod,
    ExtractionRunStatus,
    VerificationStatus,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_records(*specs):
    """Build evidence records from (raw_id, evidence_id, text, [event_id]) tuples."""
    records = []
    for i, spec in enumerate(specs, start=1):
        raw_id, ev_id, text = spec[0], spec[1], spec[2]
        event_id = spec[3] if len(spec) > 3 else None
        records.append(
            {
                "raw_record_id": raw_id,
                "evidence_id": ev_id,
                "text": text,
                "event_id": event_id,
                "line_number": i,
                "record_no": i,
                "byte_start": (i - 1) * 100,
                "byte_end": i * 100 - 1,
            }
        )
    return records


# ---------------------------------------------------------------------------
# Test 1: All 11 schema properties are required
# ---------------------------------------------------------------------------


class TestSchemaAllPropertiesRequired:
    """Verify build_claims_json_schema marks all 11 claim properties as required."""

    def test_all_11_properties_required(self):
        schema = build_claims_json_schema(max_claims=20)
        claim_schema = schema["properties"]["claims"]["items"]
        required = claim_schema["required"]
        expected = [
            "claim_type",
            "statement",
            "subject",
            "action",
            "object",
            "source_ip",
            "destination_ip",
            "source_port",
            "timestamp_claimed",
            "confidence",
            "citations",
        ]
        assert required == expected
        assert len(required) == 11

    def test_all_required_properties_have_definitions(self):
        schema = build_claims_json_schema(max_claims=10)
        claim_schema = schema["properties"]["claims"]["items"]
        props = claim_schema["properties"]
        for name in claim_schema["required"]:
            assert name in props, f"Required property '{name}' missing from properties"


# ---------------------------------------------------------------------------
# Test 2: Nullable properties accept null
# ---------------------------------------------------------------------------


class TestNullableProperties:
    """Verify nullable definitions use anyOf with null."""

    NULLABLE_FIELDS = [
        "subject",
        "object",
        "source_ip",
        "destination_ip",
        "source_port",
        "timestamp_claimed",
        "confidence",
    ]

    def test_nullable_fields_use_anyof_with_null(self):
        schema = build_claims_json_schema(max_claims=10)
        props = schema["properties"]["claims"]["items"]["properties"]
        for field in self.NULLABLE_FIELDS:
            prop = props[field]
            assert "anyOf" in prop, f"'{field}' must use anyOf for nullable definition"
            type_options = [alt.get("type") for alt in prop["anyOf"]]
            assert "null" in type_options, f"'{field}' anyOf must include null type"

    def test_non_nullable_fields_are_strict(self):
        schema = build_claims_json_schema(max_claims=10)
        props = schema["properties"]["claims"]["items"]["properties"]
        for field in ("claim_type", "statement", "action"):
            prop = props[field]
            assert "anyOf" not in prop, f"'{field}' should not be nullable"

    def test_citations_not_nullable(self):
        schema = build_claims_json_schema(max_claims=10)
        props = schema["properties"]["claims"]["items"]["properties"]
        cit = props["citations"]
        assert cit["type"] == "array"
        assert cit["minItems"] == 1


# ---------------------------------------------------------------------------
# Test 3: Schema property ordering matches the prompt example
# ---------------------------------------------------------------------------


class TestSchemaPromptOrdering:
    """Verify property ordering in schema matches the prompt example."""

    def test_schema_property_order_matches_natural_extraction_order(self):
        schema = build_claims_json_schema(max_claims=20)
        props = schema["properties"]["claims"]["items"]["properties"]
        ordered_keys = list(props.keys())
        expected_order = [
            "claim_type",
            "statement",
            "subject",
            "action",
            "object",
            "source_ip",
            "destination_ip",
            "source_port",
            "timestamp_claimed",
            "confidence",
            "citations",
        ]
        assert ordered_keys == expected_order

    def test_prompt_example_property_order_matches_schema(self):
        """The JSON example in the system prompt must list properties in schema order."""
        # Extract property names from the example JSON in the prompt
        # The prompt shows two claim objects; check the first one
        example_match = re.search(
            r'"claims"\s*:\s*\[\s*\{(.*?)\}',
            SYSTEM_EXTRACTION_INSTRUCTION,
            re.DOTALL,
        )
        assert example_match, "System prompt must contain a claims example"
        example_body = example_match.group(1)

        # Extract the property keys in order
        prop_keys = re.findall(r'"(\w+)"\s*:', example_body)
        # Filter to claim-level properties (not citation sub-properties)
        claim_level_keys = []
        for key in prop_keys:
            if key in ("evidence_id", "raw_record_id", "event_id", "role"):
                break  # We've entered the citation object
            claim_level_keys.append(key)

        expected = [
            "claim_type",
            "statement",
            "subject",
            "action",
            "object",
            "source_ip",
            "destination_ip",
            "source_port",
            "timestamp_claimed",
            "confidence",
            "citations",
        ]
        assert claim_level_keys == expected


# ---------------------------------------------------------------------------
# Test 4: Single-event evidence can generate one claim
# ---------------------------------------------------------------------------


class TestSingleEventExtraction:
    """A single-event evidence batch must produce exactly one claim, not duplicates."""

    def test_single_event_produces_one_claim(self):
        single_claim_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "User admin logged in from 10.0.0.1",
                    "subject": "admin",
                    "action": "LOGIN_SUCCESS",
                    "object": "sshd",
                    "source_ip": "10.0.0.1",
                    "destination_ip": None,
                    "source_port": 22,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {
                            "evidence_id": "EV_SINGLE",
                            "raw_record_id": "REC_SINGLE",
                            "role": "PRIMARY_CITING",
                        }
                    ],
                }
            ]
        }
        records = _make_records(
            ("REC_SINGLE", "EV_SINGLE", "Accepted password for admin from 10.0.0.1 port 22 ssh2"),
        )
        provider = FakeLLMProvider(responses=[single_claim_payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_SINGLE",
            query="Who logged in?",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 1
        assert resp.extracted_claims[0].claim_type == ClaimType.AUTH_SUCCESS


# ---------------------------------------------------------------------------
# Test 5: Multi-event evidence can generate multiple claims
# ---------------------------------------------------------------------------


class TestMultiEventExtraction:
    """Multi-event evidence must produce multiple distinct claims."""

    def test_multi_event_produces_multiple_claims(self):
        multi_claim_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "User admin authenticated successfully",
                    "subject": "admin",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": "10.0.0.1",
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {
                            "evidence_id": "EV_MULTI",
                            "raw_record_id": "REC_MULTI_1",
                            "role": "PRIMARY_CITING",
                        }
                    ],
                },
                {
                    "claim_type": "SESSION_START",
                    "statement": "Session opened for user admin",
                    "subject": "admin",
                    "action": "SESSION_OPEN",
                    "object": "sshd:session",
                    "source_ip": None,
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {
                            "evidence_id": "EV_MULTI",
                            "raw_record_id": "REC_MULTI_2",
                            "role": "PRIMARY_CITING",
                        }
                    ],
                },
            ]
        }
        records = _make_records(
            ("REC_MULTI_1", "EV_MULTI", "Accepted password for admin from 10.0.0.1 port 22 ssh2"),
            ("REC_MULTI_2", "EV_MULTI", "pam_unix(sshd:session): session opened for user admin"),
        )
        provider = FakeLLMProvider(responses=[multi_claim_payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_MULTI",
            query="What happened?",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 2
        types = {c.claim_type for c in resp.extracted_claims}
        assert ClaimType.AUTH_SUCCESS in types
        assert ClaimType.SESSION_START in types


# ---------------------------------------------------------------------------
# Test 6: No duplicate claims introduced to satisfy the example
# ---------------------------------------------------------------------------


class TestNoDuplicatesFromPrompt:
    """Deduplication must reject duplicate claims even with the 2-claim example."""

    def test_duplicate_claims_are_deduplicated(self):
        dup_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Admin logged in from 10.0.0.1",
                    "subject": "admin",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": "10.0.0.1",
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_D", "raw_record_id": "REC_D1", "role": "PRIMARY_CITING"}
                    ],
                },
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Admin logged in from 10.0.0.1 (second time)",
                    "subject": "admin",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": "10.0.0.1",
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_D", "raw_record_id": "REC_D1", "role": "PRIMARY_CITING"}
                    ],
                },
            ]
        }
        records = _make_records(("REC_D1", "EV_D", "Accepted password for admin from 10.0.0.1"))
        provider = FakeLLMProvider(responses=[dup_payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_DUP_PROMPT",
            query="Check logins",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 1
        assert any("Duplicate" in w for w in resp.warnings)


# ---------------------------------------------------------------------------
# Test 7: Invalid or fabricated citation IDs are rejected
# ---------------------------------------------------------------------------


class TestFabricatedCitationRejection:
    """Claims with citations not matching any provided evidence must be rejected."""

    def test_fabricated_citation_ids_rejected(self):
        fabricated_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Ghost user logged in",
                    "subject": "ghost",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": None,
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {
                            "evidence_id": "EV_NONEXISTENT",
                            "raw_record_id": "REC_FABRICATED_999",
                            "role": "PRIMARY_CITING",
                        }
                    ],
                }
            ]
        }
        records = _make_records(("REC_REAL", "EV_REAL", "Normal log line"))
        provider = FakeLLMProvider(responses=[fabricated_payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_FAB_CIT",
            query="What happened?",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 0
        assert any("Citation rejected" in w or "zero valid evidence citations" in w for w in resp.warnings)


# ---------------------------------------------------------------------------
# Test 8: Missing timestamp components are not invented
# ---------------------------------------------------------------------------


class TestMissingTimestampPreservation:
    """Null timestamps in claims must remain null — no inference of missing years."""

    def test_null_timestamp_preserved(self):
        payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "User admin logged in",
                    "subject": "admin",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": "10.0.0.1",
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_TS", "raw_record_id": "REC_TS", "role": "PRIMARY_CITING"}
                    ],
                }
            ]
        }
        records = _make_records(
            ("REC_TS", "EV_TS", "Jan 15 10:20:30 server sshd[1234]: Accepted password for admin from 10.0.0.1"),
        )
        provider = FakeLLMProvider(responses=[payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_TS",
            query="Check timestamps",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 1
        assert resp.extracted_claims[0].timestamp_claimed is None

    def test_prompt_instructs_no_timestamp_inference(self):
        assert "Never infer missing timestamp components" in SYSTEM_EXTRACTION_INSTRUCTION
        assert "missing syslog year" in SYSTEM_EXTRACTION_INSTRUCTION


# ---------------------------------------------------------------------------
# Test 9: Missing optional evidence attributes remain null
# ---------------------------------------------------------------------------


class TestMissingOptionalAttributesNull:
    """Optional fields missing from evidence must remain None in extracted claims."""

    def test_missing_optional_fields_are_none(self):
        payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "User deployer logged in",
                    "subject": "deployer",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": None,
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": None,
                    "citations": [
                        {"evidence_id": "EV_OPT", "raw_record_id": "REC_OPT", "role": "PRIMARY_CITING"}
                    ],
                }
            ]
        }
        records = _make_records(
            ("REC_OPT", "EV_OPT", "Accepted password for deployer"),
        )
        provider = FakeLLMProvider(responses=[payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_OPT",
            query="Check logins",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 1
        c = resp.extracted_claims[0]
        assert c.source_ip is None
        assert c.destination_ip is None
        assert c.source_port is None
        assert c.timestamp_claimed is None
        assert c.confidence is None
        assert c.object is None


# ---------------------------------------------------------------------------
# Test 10: Extraction still produces UNVERIFIED claims
# ---------------------------------------------------------------------------


class TestExtractionProducesUnverified:
    """All extracted claims must be initialized with UNVERIFIED status."""

    def test_all_claims_are_unverified(self):
        payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Admin logged in",
                    "subject": "admin",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": "10.0.0.1",
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_UV", "raw_record_id": "REC_UV1", "role": "PRIMARY_CITING"}
                    ],
                },
                {
                    "claim_type": "SESSION_START",
                    "statement": "Session opened for admin",
                    "subject": "admin",
                    "action": "SESSION_OPEN",
                    "object": None,
                    "source_ip": None,
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_UV", "raw_record_id": "REC_UV2", "role": "PRIMARY_CITING"}
                    ],
                },
            ]
        }
        records = _make_records(
            ("REC_UV1", "EV_UV", "Accepted password for admin from 10.0.0.1"),
            ("REC_UV2", "EV_UV", "pam_unix(sshd:session): session opened for user admin"),
        )
        provider = FakeLLMProvider(responses=[payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_UV",
            query="What happened?",
            evidence_records=records,
        )
        for claim in resp.extracted_claims:
            assert claim.current_status == VerificationStatus.UNVERIFIED


# ---------------------------------------------------------------------------
# Test 11: Deterministic verification remains separate
# ---------------------------------------------------------------------------


class TestVerificationSeparate:
    """Extraction must not perform verification; claims stay UNVERIFIED."""

    def test_extractor_does_not_set_verified_status(self):
        payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Root logged in",
                    "subject": "root",
                    "action": "LOGIN_SUCCESS",
                    "object": None,
                    "source_ip": "192.168.1.1",
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_VS", "raw_record_id": "REC_VS", "role": "PRIMARY_CITING"}
                    ],
                }
            ]
        }
        records = _make_records(("REC_VS", "EV_VS", "Accepted password for root from 192.168.1.1"))
        provider = FakeLLMProvider(responses=[payload])
        extractor = ClaimExtractor(provider=provider)
        resp = extractor.extract_claims(
            case_id="CASE_VS",
            query="Check root",
            evidence_records=records,
        )
        assert len(resp.extracted_claims) == 1
        c = resp.extracted_claims[0]
        assert c.current_status == VerificationStatus.UNVERIFIED
        # The extraction response has no verification results
        assert not hasattr(resp, "verification_results")

    def test_prompt_forbids_verification_decisions(self):
        assert "NO VERIFICATION DECISIONS" in SYSTEM_EXTRACTION_INSTRUCTION
        assert "Do NOT determine whether claims are true" in SYSTEM_EXTRACTION_INSTRUCTION


# ---------------------------------------------------------------------------
# Test 12: Prompt version is correctly persisted in extraction provenance
# ---------------------------------------------------------------------------


class TestPromptVersionProvenance:
    """Extraction provenance must record the bumped prompt version."""

    def test_prompt_version_is_v3(self):
        assert EXTRACTION_PROMPT_VERSION == "extract-prompt/3"

    def test_provenance_records_prompt_version(self):
        payload = {
            "claims": [
                {
                    "claim_type": "GENERIC_FORENSIC_EVENT",
                    "statement": "Event observed",
                    "subject": None,
                    "action": "OBSERVED",
                    "object": None,
                    "source_ip": None,
                    "destination_ip": None,
                    "source_port": None,
                    "timestamp_claimed": None,
                    "confidence": 1.0,
                    "citations": [
                        {"evidence_id": "EV_PV", "raw_record_id": "REC_PV", "role": "PRIMARY_CITING"}
                    ],
                }
            ]
        }
        records = _make_records(("REC_PV", "EV_PV", "Generic forensic event"))
        provider = FakeLLMProvider(responses=[payload])
        extractor = ClaimExtractor(provider=provider)
        outcome = extractor.extract_with_provenance(
            case_id="CASE_PV",
            query="What happened?",
            evidence_records=records,
        )
        assert isinstance(outcome, ExtractionOutcome)
        run = outcome.run
        assert run.prompt_version == "extract-prompt/3"
        assert run.output_schema_version == OUTPUT_SCHEMA_VERSION
        assert run.status == ExtractionRunStatus.COMPLETED
        assert run.extraction_config.get("system_prompt_sha256") == SYSTEM_PROMPT_SHA256

    def test_prompt_sha256_changes_with_content(self):
        """SYSTEM_PROMPT_SHA256 must reflect the current prompt, not a stale hash."""
        import hashlib

        expected = hashlib.sha256(SYSTEM_EXTRACTION_INSTRUCTION.encode("utf-8")).hexdigest()
        assert SYSTEM_PROMPT_SHA256 == expected

    def test_prompt_example_shows_two_claims(self):
        """The system prompt example must demonstrate exactly two distinct claims."""
        # Count top-level claim_type occurrences in the example JSON block.
        # Use a greedy match for the outer array to capture all claims.
        example_block_match = re.search(
            r'"claims"\s*:\s*\[(.*)\]\s*\}',
            SYSTEM_EXTRACTION_INSTRUCTION,
            re.DOTALL,
        )
        assert example_block_match, "Prompt must contain a claims example array"
        example_body = example_block_match.group(1)
        claim_type_count = len(re.findall(r'"claim_type"\s*:', example_body))
        assert claim_type_count == 2, f"Prompt example must show 2 claims, found {claim_type_count}"
