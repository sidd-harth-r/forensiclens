"""
Explicit LLM provider selection (Step 10 B2).

Only two providers exist:
- ``fake``      FakeLLMProvider - deterministic, offline, the default.
- ``llama_cpp`` LlamaCppProvider - local GGUF inference via llama-cpp-python.

There is no cloud provider, no automatic fallback from one provider to another
and no automatic model substitution: if the configured provider cannot run,
extraction fails visibly (HTTP 503 with a FAILED extraction run recorded).

The process-wide provider is created lazily (creating a LlamaCppProvider does not
load the model) and released by ``shutdown_llm_provider()`` at application shutdown.
"""

from __future__ import annotations

import logging
import threading
from typing import Optional

from app.config import SUPPORTED_LLM_PROVIDERS, LLMSettings, get_llm_settings
from app.llm.provider import BaseLLMProvider, FakeLLMProvider

logger = logging.getLogger(__name__)

_provider: Optional[BaseLLMProvider] = None
_provider_lock = threading.Lock()


def create_llm_provider(settings: Optional[LLMSettings] = None) -> BaseLLMProvider:
    """
    Build the provider named by ``settings.provider`` (default: from the environment).

    Raises:
        ValueError: If the provider name is not 'fake' or 'llama_cpp', or a setting is invalid.
    """
    settings = settings or get_llm_settings()
    if settings.provider == "fake":
        return FakeLLMProvider()
    if settings.provider == "llama_cpp":
        from app.llm.llamacpp_provider import LlamaCppProvider

        return LlamaCppProvider(settings)
    raise ValueError(
        f"Unsupported LLM provider {settings.provider!r}; expected one of {list(SUPPORTED_LLM_PROVIDERS)}."
    )


def get_llm_provider() -> BaseLLMProvider:
    """The process-wide provider, created on first use from the environment."""
    global _provider
    with _provider_lock:
        if _provider is None:
            _provider = create_llm_provider()
            logger.info("LLM provider: %s (model: %s)", _provider.provider_name, _provider.model_identifier)
        return _provider


def shutdown_llm_provider() -> None:
    """Release the process-wide provider (and its model, if loaded). Safe to call repeatedly."""
    global _provider
    with _provider_lock:
        provider, _provider = _provider, None
    if provider is None:
        return
    closer = getattr(provider, "close", None)
    if callable(closer):
        try:
            closer()
        except Exception:  # noqa: BLE001 - shutdown must not raise
            logger.exception("Error while shutting down the LLM provider")
