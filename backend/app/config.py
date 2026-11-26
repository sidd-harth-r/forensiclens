"""
ForensicLens application configuration.

Resolves storage paths, environment settings, and runtime defaults.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Safe identifier pattern for case_id, evidence_id, event_id
SAFE_ID_REGEX = re.compile(r"^[A-Za-z0-9_\-]+$")

# Project root: directory containing 'backend' and 'data'
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

SOFTWARE_VERSION = "0.2.0"


def get_max_upload_bytes() -> int:
    """Return configured maximum evidence upload size in bytes (default 50 MiB)."""
    raw = os.environ.get("MAX_UPLOAD_BYTES", "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return 50 * 1024 * 1024


def get_api_token() -> Optional[str]:
    """Return configured local API authentication token (never logged)."""
    raw = os.environ.get("FORENSICLENS_API_TOKEN", "").strip()
    return raw or None


def is_auth_required() -> bool:
    """Return True when API token authentication is required."""
    env = os.environ.get("ENVIRONMENT", os.environ.get("FORENSICLENS_ENV", "development")).lower()
    if env in ("production", "prod"):
        return True
    if get_api_token() is not None:
        return True
    return os.environ.get("REQUIRE_AUTH", "false").strip().lower() in ("true", "1", "yes")


def get_data_dir() -> Path:
    """Return configured data root directory."""
    raw = os.environ.get("DATA_DIR")
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            return (PROJECT_ROOT / p).resolve()
        return p.resolve()
    return (PROJECT_ROOT / "data").resolve()


def get_cases_dir() -> Path:
    """Return configured cases directory containing per-case folders."""
    raw = os.environ.get("CASES_DIR")
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            return (PROJECT_ROOT / p).resolve()
        return p.resolve()
    return get_data_dir() / "cases"


def get_legal_dir() -> Path:
    """Return configured legal knowledge base root directory."""
    raw = os.environ.get("LEGAL_DIR")
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            return (PROJECT_ROOT / p).resolve()
        return p.resolve()
    return get_data_dir() / "legal"


def get_legal_kb_path() -> Path:
    """Return configured legal KB SQLite database path."""
    raw = os.environ.get("LEGAL_KB_PATH")
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            return (PROJECT_ROOT / p).resolve()
        return p.resolve()
    return get_legal_dir() / "legal_kb.db"


def get_legal_chroma_dir() -> Path:
    """Return configured legal ChromaDB vector store directory."""
    raw = os.environ.get("LEGAL_CHROMA_DIR")
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            return (PROJECT_ROOT / p).resolve()
        return p.resolve()
    return get_legal_dir() / "chroma"


# ---------------------------------------------------------------------------
# Retrieval and Model Settings (Step 7)
# ---------------------------------------------------------------------------

DEFAULT_EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
DEFAULT_RERANKER_MODEL = os.environ.get("RERANKER_MODEL", "BAAI/bge-reranker-base")
OFFLINE_MODE = os.environ.get("OFFLINE_MODE", "true").lower() in ("true", "1", "yes")

DEFAULT_RRF_K = int(os.environ.get("RRF_K", "60"))
DEFAULT_LEXICAL_CANDIDATES = int(os.environ.get("LEXICAL_CANDIDATES", "50"))
DEFAULT_SEMANTIC_CANDIDATES = int(os.environ.get("SEMANTIC_CANDIDATES", "50"))
DEFAULT_RERANK_CANDIDATES = int(os.environ.get("RERANK_CANDIDATES", "30"))
DEFAULT_TOP_K = int(os.environ.get("TOP_K", "10"))
DEFAULT_EMBEDDING_BATCH_SIZE = int(os.environ.get("EMBEDDING_BATCH_SIZE", "32"))


# ---------------------------------------------------------------------------
# Claim extraction provenance (Step 10)
# ---------------------------------------------------------------------------


def get_retain_raw_llm_output() -> bool:
    """
    Whether extraction runs store the raw model response text.

    Disabled unless LLM_RETAIN_RAW_OUTPUT is explicitly set to true/1/yes.
    The response SHA-256 and the structured extraction result are always
    recorded regardless of this setting. Read at call time so it can be
    changed per environment without code changes.
    """
    return os.environ.get("LLM_RETAIN_RAW_OUTPUT", "false").strip().lower() in ("true", "1", "yes")


# ---------------------------------------------------------------------------
# Local LLM provider (Step 10 B2)
# ---------------------------------------------------------------------------
#
# LLM_PROVIDER            fake (default) | llama_cpp. Nothing else is accepted;
#                         there is no cloud provider and no fallback between providers.
# LLM_MODELS_DIR          Directory holding local GGUF files (default <DATA_DIR>/models).
#                         The model file must resolve inside this directory.
# LLM_MODEL_PATH          GGUF file name (relative to LLM_MODELS_DIR) or absolute path inside it.
# LLM_MODEL_SHA256        Expected SHA-256 of the model file; when set, loading is refused on mismatch.
# LLM_MODEL_ID            Identifier reported in responses/provenance (default: file stem).
# LLM_N_CTX               Context window in tokens (default 4096).
# LLM_N_THREADS           CPU threads (default: llama.cpp's choice).
# LLM_N_GPU_LAYERS        Layers offloaded to a GPU (default 0 = CPU only; -1 = all).
# LLM_SEED                Sampling seed (default 0).
# LLM_CHAT_FORMAT         Override the chat template name (default: from GGUF metadata).
# LLM_JSON_SCHEMA         Constrain output with the claims JSON schema when supported (default true).
# LLM_MAX_OUTPUT_TOKENS   Per-extraction generation limit (default 2048).
# LLM_TIMEOUT_SECONDS     Per-extraction wall-clock limit incl. waiting for the model (default 30).

SUPPORTED_LLM_PROVIDERS = ("fake", "llama_cpp")


def _env_int(name: str, default: Optional[int]) -> Optional[int]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from None


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    raise ValueError(f"{name} must be true/false, got {raw!r}")


def get_llm_models_dir() -> Path:
    """Directory that local model files must reside in."""
    raw = os.environ.get("LLM_MODELS_DIR")
    if raw:
        p = Path(raw)
        return (PROJECT_ROOT / p).resolve() if not p.is_absolute() else p.resolve()
    return get_data_dir() / "models"


@dataclass(frozen=True)
class LLMSettings:
    """Validated local-LLM configuration (read from the environment; never loads a model)."""

    provider: str = "fake"
    models_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "models")
    model_path: Optional[str] = None
    model_sha256: Optional[str] = None
    model_id: Optional[str] = None
    n_ctx: int = 4096
    n_threads: Optional[int] = None
    n_gpu_layers: int = 0
    seed: int = 0
    chat_format: Optional[str] = None
    json_schema: bool = True
    max_output_tokens: int = 2048
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        if self.provider not in SUPPORTED_LLM_PROVIDERS:
            raise ValueError(
                f"Unsupported LLM_PROVIDER {self.provider!r}; expected one of {list(SUPPORTED_LLM_PROVIDERS)}."
            )
        if self.model_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", self.model_sha256):
            raise ValueError("LLM_MODEL_SHA256 must be 64 lowercase hexadecimal characters.")
        if not 512 <= self.n_ctx <= 131072:
            raise ValueError("LLM_N_CTX must be between 512 and 131072.")
        if self.n_threads is not None and not 1 <= self.n_threads <= 256:
            raise ValueError("LLM_N_THREADS must be between 1 and 256.")
        if self.n_gpu_layers < -1:
            raise ValueError("LLM_N_GPU_LAYERS must be -1 (all) or >= 0.")
        if not 16 <= self.max_output_tokens <= 8192:
            raise ValueError("LLM_MAX_OUTPUT_TOKENS must be between 16 and 8192.")
        if not 1.0 <= self.timeout_seconds <= 300.0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be between 1 and 300.")
        if self.chat_format is not None and not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", self.chat_format):
            raise ValueError("LLM_CHAT_FORMAT contains invalid characters.")


def get_llm_settings() -> LLMSettings:
    """
    Read and validate the local-LLM settings from the environment.

    Raises:
        ValueError: On an unsupported provider name or an invalid value.
    """
    sha = os.environ.get("LLM_MODEL_SHA256", "").strip().lower() or None
    return LLMSettings(
        provider=os.environ.get("LLM_PROVIDER", "fake").strip().lower() or "fake",
        models_dir=get_llm_models_dir(),
        model_path=os.environ.get("LLM_MODEL_PATH", "").strip() or None,
        model_sha256=sha,
        model_id=os.environ.get("LLM_MODEL_ID", "").strip() or None,
        n_ctx=_env_int("LLM_N_CTX", 4096),
        n_threads=_env_int("LLM_N_THREADS", None),
        n_gpu_layers=_env_int("LLM_N_GPU_LAYERS", 0),
        seed=_env_int("LLM_SEED", 0),
        chat_format=os.environ.get("LLM_CHAT_FORMAT", "").strip() or None,
        json_schema=_env_bool("LLM_JSON_SCHEMA", True),
        max_output_tokens=_env_int("LLM_MAX_OUTPUT_TOKENS", 2048),
        timeout_seconds=_env_float("LLM_TIMEOUT_SECONDS", 30.0),
    )
