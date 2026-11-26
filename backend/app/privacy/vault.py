"""
Case-Isolated Encrypted Pseudonymization Vault (FR-30).

Stores reversible mapping tokens per case inside `case_dir/.privacy_vault.json`
encrypted with an authenticated cipher (HMAC-SHA256 + SHA256-CTR keystream) using
a case-local secret key stored in `case_dir/.privacy_key`. Plaintext PII is
never written to case logs, public APIs, or Git-tracked artifacts.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Optional


def _xor_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    """Derive a deterministic SHA-256 CTR keystream for symmetric encryption."""
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(key + nonce + counter.to_bytes(8, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _encrypt_blob(master_key: bytes, plaintext: bytes) -> dict[str, str]:
    enc_key = hashlib.sha256(master_key + b"|enc").digest()
    mac_key = hashlib.sha256(master_key + b"|mac").digest()
    nonce = secrets.token_bytes(16)
    stream = _xor_keystream(enc_key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    return {
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }


def _decrypt_blob(master_key: bytes, envelope: dict[str, str]) -> bytes:
    enc_key = hashlib.sha256(master_key + b"|enc").digest()
    mac_key = hashlib.sha256(master_key + b"|mac").digest()
    nonce = base64.b64decode(envelope["nonce"])
    ciphertext = base64.b64decode(envelope["ciphertext"])
    tag = base64.b64decode(envelope["tag"])
    expected_tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Privacy vault integrity verification failed (HMAC mismatch).")
    stream = _xor_keystream(enc_key, nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream))


class CasePrivacyVault:
    """
    Case-scoped reversible pseudonymization vault encrypted at rest.
    """

    def __init__(self, case_id: str, case_dir: Optional[Path] = None) -> None:
        self.case_id = case_id
        self.case_dir = Path(case_dir) if case_dir else None
        self._memory_key: Optional[bytes] = None
        self._memory_map: dict[str, dict[str, str]] = {}

    def _get_or_create_key(self) -> bytes:
        if self.case_dir is None:
            if self._memory_key is None:
                self._memory_key = secrets.token_bytes(32)
            return self._memory_key

        self.case_dir.mkdir(parents=True, exist_ok=True)
        key_path = self.case_dir / ".privacy_key"
        if key_path.is_file():
            raw_b64 = key_path.read_text(encoding="utf-8").strip()
            return base64.b64decode(raw_b64)
        key = secrets.token_bytes(32)
        key_path.write_text(base64.b64encode(key).decode("ascii"), encoding="utf-8")
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        return key

    def _load_mappings(self) -> dict[str, dict[str, str]]:
        if self.case_dir is None:
            return dict(self._memory_map)
        vault_path = self.case_dir / ".privacy_vault.json"
        if not vault_path.is_file():
            return {}
        key = self._get_or_create_key()
        envelope = json.loads(vault_path.read_text(encoding="utf-8"))
        if envelope.get("case_id") != self.case_id:
            raise ValueError(f"Cross-case privacy vault mismatch for '{self.case_id}'.")
        plaintext = _decrypt_blob(key, envelope)
        return json.loads(plaintext.decode("utf-8"))

    def _save_mappings(self, mappings: dict[str, dict[str, str]]) -> None:
        if self.case_dir is None:
            self._memory_map = dict(mappings)
            return
        key = self._get_or_create_key()
        payload = json.dumps(mappings, sort_keys=True).encode("utf-8")
        envelope = _encrypt_blob(key, payload)
        envelope["case_id"] = self.case_id
        envelope["version"] = "1.0"
        vault_path = self.case_dir / ".privacy_vault.json"
        tmp_path = self.case_dir / ".privacy_vault.json.tmp"
        tmp_path.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
        os.replace(tmp_path, vault_path)

    def tokenize(self, category: str, original_value: str) -> str:
        """
        Deterministically assign a reversible case-consistent token for (category, original_value).
        """
        key = self._get_or_create_key()
        digest = hmac.new(
            key,
            f"{self.case_id}|{category}|{original_value}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:8].upper()
        token = f"[{category}_{digest}]"

        mappings = self._load_mappings()
        if token not in mappings:
            mappings[token] = {
                "category": category,
                "value": original_value,
            }
            self._save_mappings(mappings)
        return token

    def reidentify(self, text: str) -> tuple[str, int]:
        """
        Replace known tokens present in `text` with their original unredacted values.
        Returns (restored_text, replacements_made).
        """
        mappings = self._load_mappings()
        restored = text
        count = 0
        for token, entry in mappings.items():
            if token in restored:
                occurrences = restored.count(token)
                restored = restored.replace(token, entry["value"])
                count += occurrences
        return restored, count

    def entry_count(self) -> int:
        return len(self._load_mappings())
