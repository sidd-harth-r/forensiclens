"""
Local llama.cpp (GGUF) provider for evidence-grounded claim extraction (Step 10 B2).

Design constraints:
- Local and offline only. The model is opened from a file inside the configured
  models directory with ``llama_cpp.Llama(model_path=...)``; ``Llama.from_pretrained``
  (which downloads) is never used. There is no cloud provider and no fallback:
  if this provider cannot run, extraction fails with LLMProviderUnavailableError.
- ``llama-cpp-python`` is an optional dependency (requirements-llm.txt). It is
  imported lazily, so the application and the test suite run without it.
- The model is loaded lazily on first use (or via ``load()``), once. Its SHA-256
  is computed at load time, compared with the configured value when one is
  supplied, and recorded in extraction-run provenance.
- One cached ``Llama`` instance per provider. llama.cpp contexts are not safe for
  concurrent use, so loading and inference are serialized with one lock.
- CPU-first: ``n_gpu_layers`` defaults to 0. GPU offload is opt-in and never
  assumed; if requested but unsupported by the installed build, inference runs on
  the CPU and the fact is recorded in provenance.
- Limits: context window (prompt tokens + output tokens <= n_ctx), output tokens,
  inference deadline (prompt token counting, prompt evaluation and token generation;
  lock wait and model loading are separate and outside it) and response size. The
  deadline is an INFERENCE deadline, not a total HTTP request deadline.
- The inference deadline is enforced inside native code with
  ``llama_set_abort_callback`` (present in llama-cpp-python 0.3.19): the callback is
  armed for exactly one ``create_chat_completion`` call and disarmed in ``finally``.
  If a build does not expose it, the deadline is only checked after generation
  returns and that limitation is logged; a background inference thread that could
  outlive the request is never used.
- Output is constrained with the claims JSON schema when the installed API
  supports ``response_format``. The extractor still validates every claim and
  citation; the schema is defence in depth, not trust.
- Prompts and model output are never logged and never included in error messages.
"""

from __future__ import annotations

import gc
import hashlib
import importlib
import importlib.util
import inspect
import logging
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.config import LLMSettings, get_llm_settings
from app.llm.provider import (
    BaseLLMProvider,
    ExtractionConfig,
    LLMContextOverflowError,
    LLMOutputFormatError,
    LLMProviderBusyError,
    LLMProviderError,
    LLMProviderUnavailableError,
    LLMResponseTooLargeError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)

INSTALL_HINT = "Install the optional local-LLM dependency with: pip install -r requirements-llm.txt"

#: Tokens reserved for the chat template around the system and user messages.
CHAT_TEMPLATE_TOKEN_RESERVE = 64
#: A generation budget below this is treated as a context overflow.
MIN_OUTPUT_TOKENS = 64

# Mirrors app.verification.schemas.ClaimType / EvidenceRole (kept in sync by tests;
# not imported to keep the provider layer independent of the verification layer).
CLAIM_TYPES = (
    "AUTH_SUCCESS",
    "AUTH_FAILURE",
    "SESSION_START",
    "SESSION_END",
    "SESSION_ACTIVITY",
    "NETWORK_CONNECTION",
    "FILE_ACCESS",
    "ACCOUNT_MODIFICATION",
    "PROCESS_EXECUTION",
    "GENERIC_FORENSIC_EVENT",
)
CITATION_ROLES = ("PRIMARY_CITING", "SUPPORTING", "CONTRADICTING", "CORRELATED", "CONTEXT")


def build_claims_json_schema(max_claims: int) -> Dict[str, Any]:
    """JSON schema of the extraction output described in the system prompt.

    All 11 claim properties are marked ``required`` in natural extraction order
    so that the GBNF grammar converter emits them sequentially.  Properties that
    may not be derivable from the evidence use explicit nullable definitions
    (``anyOf: [type, null]``) — the model must emit ``null`` when the attribute
    cannot be established from the evidence.

    This prevents the GBNF optional-property suffix from allowing the model to
    terminate the object immediately after ``citations`` (which, when it was the
    last required property, caused all optional forensic attributes to be
    systematically suppressed).
    """
    nullable_str = {"anyOf": [{"type": "string"}, {"type": "null"}]}
    nullable_int = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    nullable_num = {"anyOf": [{"type": "number"}, {"type": "null"}]}
    citation = {
        "type": "object",
        "properties": {
            "evidence_id": {"type": "string"},
            "raw_record_id": {"type": "string"},
            "event_id": nullable_str,
            "role": {"type": "string", "enum": list(CITATION_ROLES)},
        },
        "required": ["evidence_id", "raw_record_id", "role"],
    }
    claim = {
        "type": "object",
        "properties": {
            "claim_type": {"type": "string", "enum": list(CLAIM_TYPES)},
            "statement": {"type": "string"},
            "subject": nullable_str,
            "action": {"type": "string"},
            "object": nullable_str,
            "source_ip": nullable_str,
            "destination_ip": nullable_str,
            "source_port": nullable_int,
            "timestamp_claimed": nullable_str,
            "confidence": nullable_num,
            "citations": {"type": "array", "items": citation, "minItems": 1},
        },
        "required": [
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
        ],
    }
    return {
        "type": "object",
        "properties": {"claims": {"type": "array", "items": claim, "maxItems": max_claims}},
        "required": ["claims"],
    }


def _monotonic() -> float:
    """Monotonic clock. Indirection so tests can drive deadlines deterministically."""
    return time.monotonic()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _supported_kwargs(func: Callable[..., Any]) -> Optional[set]:
    """Parameter names a callable accepts, or None if it takes **kwargs / cannot be inspected."""
    try:
        params = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return None
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params):
        return None
    return {p.name for p in params}


class LlamaCppProvider(BaseLLMProvider):
    """
    Local GGUF inference through llama-cpp-python.

    Construction never imports llama_cpp, touches the model file or loads the model.
    """

    def __init__(self, settings: Optional[LLMSettings] = None, *, model_path: Optional[str] = None):
        if settings is None:
            settings = replace(get_llm_settings(), provider="llama_cpp")
        if model_path is not None:
            settings = replace(settings, model_path=model_path)
        self._settings = settings
        self._lock = threading.Lock()
        self._llm: Any = None
        self._module: Any = None
        self._closed = False
        self._load_failure: Optional[Tuple[Tuple[str, int, int], str]] = None
        self._verified_sha256: Optional[str] = None
        self._model_size: Optional[int] = None
        self._loaded_path: Optional[Path] = None
        self._gpu_offload_supported: Optional[bool] = None
        # Strong reference to the ctypes abort callback while native code may call it,
        # and to callbacks that could not be disarmed (their context is discarded).
        self._armed_abort_callback: Any = None
        self._stale_abort_callbacks: List[Any] = []
        self._abort_api_warning_logged = False

    # ------------------------------------------------------------------
    # BaseLLMProvider
    # ------------------------------------------------------------------

    @property
    def provider_name(self) -> str:
        return "llama_cpp"

    @property
    def settings(self) -> LLMSettings:
        return self._settings

    @property
    def model_identifier(self) -> str:
        if self._settings.model_id:
            return self._settings.model_id
        if self._settings.model_path:
            return Path(self._settings.model_path).stem
        return "llama_cpp-unconfigured"

    @property
    def is_loaded(self) -> bool:
        return self._llm is not None

    @property
    def is_available(self) -> bool:
        """Cheap readiness check: never imports llama_cpp, hashes or loads the model."""
        return self.unavailable_reason() is None

    def unavailable_reason(self) -> Optional[str]:
        """Why the provider cannot serve requests (None when it can). Cheap; never loads."""
        if self._closed:
            return "The local LLM provider has been shut down."
        if not self._dependency_present():
            return f"llama-cpp-python is not installed. {INSTALL_HINT}"
        try:
            path = self._resolve_model_path()
        except LLMProviderUnavailableError as exc:
            return str(exc)
        failure = self._load_failure
        if failure is not None and failure[0] == self._file_key(path):
            return failure[1]
        return None

    def generate(
        self,
        system_instruction: str,
        user_prompt: str,
        config: Optional[ExtractionConfig] = None,
    ) -> str:
        cfg = config or ExtractionConfig()
        if self._closed:
            raise LLMProviderUnavailableError("The local LLM provider has been shut down.")

        if not self._lock.acquire(timeout=cfg.timeout_seconds):
            raise LLMProviderBusyError(
                f"The local model is busy with another extraction; waited {cfg.timeout_seconds:g}s."
            )
        try:
            if self._closed:
                raise LLMProviderUnavailableError("The local LLM provider has been shut down.")
            self._ensure_loaded()
            return self._infer(system_instruction, user_prompt, cfg)
        finally:
            self._lock.release()

    def provenance(self) -> Dict[str, Any]:
        """Never imports llama_cpp, hashes or loads the model."""
        path_name = Path(self._settings.model_path).name if self._settings.model_path else None
        version = getattr(self._module, "__version__", None) if self._module is not None else None
        return {
            "provider": self.provider_name,
            "model_identifier": self.model_identifier,
            # Only a hash actually computed from the loaded file is reported as the model hash.
            "model_sha256": self._verified_sha256,
            "model_file_name": self._loaded_path.name if self._loaded_path else path_name,
            "model_size_bytes": self._model_size,
            "runtime_version": f"llama-cpp-python {version}" if version else None,
            "runtime_config": {
                "n_ctx": self._settings.n_ctx,
                "n_threads": self._settings.n_threads,
                "n_gpu_layers": self._settings.n_gpu_layers,
                "gpu_offload_supported": self._gpu_offload_supported,
                "seed": self._settings.seed,
                "chat_format": self._settings.chat_format,
                "json_schema_constrained": self._settings.json_schema,
                "expected_model_sha256": self._settings.model_sha256,
                "model_loaded": self.is_loaded,
            },
        }

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def load(self, timeout: Optional[float] = None) -> None:
        """Load (and hash-verify) the model now instead of on first use."""
        if self._closed:
            raise LLMProviderUnavailableError("The local LLM provider has been shut down.")
        if not self._lock.acquire(timeout=-1 if timeout is None else timeout):
            raise LLMProviderBusyError("The local model is busy.")
        try:
            self._ensure_loaded()
        finally:
            self._lock.release()

    def close(self, timeout: float = 60.0) -> None:
        """
        Release the model. Waits up to ``timeout`` seconds for an in-flight
        inference; the provider rejects all further requests either way.
        """
        self._closed = True
        acquired = self._lock.acquire(timeout=timeout)
        if not acquired:
            logger.warning("Local LLM still busy after %.0fs; releasing the model reference anyway.", timeout)
        try:
            llm, self._llm = self._llm, None
            if llm is not None:
                closer = getattr(llm, "close", None)
                if callable(closer):
                    try:
                        closer()
                    except Exception:  # noqa: BLE001 - shutdown must not fail
                        logger.exception("Error while closing the local model")
                del llm
                gc.collect()
                logger.info("Local LLM model released.")
        finally:
            if acquired:
                self._lock.release()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _dependency_present() -> bool:
        if "llama_cpp" in sys.modules:
            return sys.modules["llama_cpp"] is not None
        try:
            return importlib.util.find_spec("llama_cpp") is not None
        except (ImportError, ValueError):
            return False

    def _import_runtime(self) -> Any:
        if self._module is None:
            try:
                self._module = importlib.import_module("llama_cpp")
            except ImportError as exc:
                raise LLMProviderUnavailableError(f"llama-cpp-python is not installed. {INSTALL_HINT}") from exc
        return self._module

    def _resolve_model_path(self) -> Path:
        """Resolve the configured model file, which must be a .gguf file inside the models directory."""
        raw = self._settings.model_path
        if not raw:
            raise LLMProviderUnavailableError("No local model is configured (set LLM_MODEL_PATH).")
        if "\x00" in raw:
            raise LLMProviderUnavailableError("The configured model path is invalid.")
        models_dir = Path(self._settings.models_dir)
        if not models_dir.is_dir():
            raise LLMProviderUnavailableError(f"The models directory does not exist: {models_dir}")
        models_root = models_dir.resolve()
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = models_root / candidate
        try:
            resolved = candidate.resolve(strict=True)  # follows symlinks: a link out of the directory is rejected
        except (FileNotFoundError, OSError):
            raise LLMProviderUnavailableError(
                f"The configured model file was not found in the models directory: {Path(raw).name}"
            ) from None
        if resolved == models_root or not resolved.is_relative_to(models_root):
            raise LLMProviderUnavailableError(
                "The configured model path is outside the models directory and was rejected."
            )
        if not resolved.is_file():
            raise LLMProviderUnavailableError(f"The configured model path is not a file: {resolved.name}")
        if resolved.suffix.lower() != ".gguf":
            raise LLMProviderUnavailableError(f"The configured model file is not a .gguf file: {resolved.name}")
        return resolved

    @staticmethod
    def _file_key(path: Path) -> Tuple[str, int, int]:
        st = path.stat()
        return (str(path), st.st_size, st.st_mtime_ns)

    def _ensure_loaded(self) -> None:
        """Load the model once. Caller holds the lock."""
        if self._llm is not None:
            return
        module = self._import_runtime()  # missing dependency is reported first (as in unavailable_reason)
        path = self._resolve_model_path()
        key = self._file_key(path)
        if self._load_failure is not None and self._load_failure[0] == key:
            raise LLMProviderUnavailableError(self._load_failure[1])

        started = time.monotonic()
        digest = _sha256_file(path)
        expected = self._settings.model_sha256
        if expected is not None and digest != expected:
            message = (
                f"Model file {path.name} failed SHA-256 verification "
                f"(expected {expected}, found {digest}); refusing to load."
            )
            self._load_failure = (key, message)
            raise LLMProviderUnavailableError(message)
        if self._file_key(path) != key:
            raise LLMProviderUnavailableError(f"Model file {path.name} changed while it was being verified.")

        n_gpu_layers = self._settings.n_gpu_layers
        supports_gpu = getattr(module, "llama_supports_gpu_offload", None)
        self._gpu_offload_supported = bool(supports_gpu()) if callable(supports_gpu) else None
        if n_gpu_layers != 0 and self._gpu_offload_supported is False:
            logger.warning(
                "LLM_N_GPU_LAYERS=%s requested but this llama-cpp-python build has no GPU offload; using the CPU.",
                n_gpu_layers,
            )

        kwargs: Dict[str, Any] = {
            "model_path": str(path),
            "n_ctx": self._settings.n_ctx,
            "n_gpu_layers": n_gpu_layers,
            "seed": self._settings.seed,
            "verbose": False,
        }
        if self._settings.n_threads is not None:
            kwargs["n_threads"] = self._settings.n_threads
        if self._settings.chat_format is not None:
            kwargs["chat_format"] = self._settings.chat_format
        try:
            llm = module.Llama(**kwargs)
        except Exception as exc:  # noqa: BLE001 - surface as unavailability, never as a crash
            message = f"The local model {path.name} could not be loaded ({type(exc).__name__})."
            self._load_failure = (key, message)
            logger.error("%s", message)
            raise LLMProviderUnavailableError(message) from exc

        self._llm = llm
        self._load_failure = None
        self._verified_sha256 = digest
        self._model_size = key[1]
        self._loaded_path = path
        logger.info(
            "Loaded local model %s (sha256=%s, %d bytes, n_ctx=%d, n_gpu_layers=%d) in %.1fs",
            path.name, digest, key[1], self._settings.n_ctx, n_gpu_layers, time.monotonic() - started,
        )

    def _count_tokens(self, text: str) -> int:
        tokenize = getattr(self._llm, "tokenize", None)
        if not callable(tokenize):
            return len(text.encode("utf-8"))  # conservative upper bound: <= 1 token per byte
        return len(tokenize(text.encode("utf-8"), add_bos=False))

    def _recover_after_abort(self) -> None:
        """
        Make the model safe to reuse after a deadline abort. Caller holds the lock.

        ``Llama.reset()`` only zeroes ``n_tokens``; the next ``eval()`` prunes every
        cached KV entry from position 0 onwards, so the aborted generation can never
        leak into a later request. If the reset itself fails, the model is discarded
        and reloaded (hash re-verified) before the next inference.
        """
        llm = self._llm
        if llm is None:
            return
        try:
            llm.reset()
        except Exception:  # noqa: BLE001 - a failed reset must never allow reuse
            logger.error(
                "The local model could not be reset after an aborted inference; "
                "it will be reloaded before the next request."
            )
            self._discard_model()
        else:
            logger.warning("Local model inference was aborted at the deadline; the model context was reset.")

    def _discard_model(self) -> None:
        """Drop and close the loaded model so the next request performs a safe reload."""
        llm, self._llm = self._llm, None
        if llm is None:
            return
        closer = getattr(llm, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # noqa: BLE001 - discarding must not raise
                logger.exception("Error while closing the local model")
        del llm
        gc.collect()

    def _abort_api(self, llm: Any) -> Optional[Tuple[Any, Any]]:
        """(callback factory, setter) for native deadlines, or None when unsupported."""
        factory = getattr(self._module, "ggml_abort_callback", None)
        setter = getattr(self._module, "llama_set_abort_callback", None)
        if callable(factory) and callable(setter) and getattr(llm, "ctx", None) is not None:
            return factory, setter
        if not self._abort_api_warning_logged:
            logger.warning(
                "This llama-cpp-python build cannot interrupt native inference; the extraction timeout "
                "is enforced only after generation returns and is not a hard inference bound."
            )
            self._abort_api_warning_logged = True
        return None

    def _arm_abort_callback(
        self, llm: Any, deadline: float, fired: threading.Event
    ) -> Optional[Tuple[Any, Any, Any, Any]]:
        """
        Arm the native abort callback for one inference. Caller holds the lock.

        The returned tuple must be passed to ``_disarm_abort_callback`` in a
        ``finally`` block; the provider keeps a strong reference to the callback for
        as long as native code holds its raw pointer.
        """
        api = self._abort_api(llm)
        if api is None:
            return None
        factory, setter = api
        ctx = llm.ctx

        def deadline_reached(_data: Any) -> bool:
            # Called by native code before ggml computation; True aborts the decode.
            if _monotonic() >= deadline:
                fired.set()
                return True
            return False

        callback = factory(deadline_reached)
        self._armed_abort_callback = callback
        try:
            setter(ctx, callback, None)
        except Exception:  # noqa: BLE001 - degrade to the post-hoc check
            logger.warning(
                "The native inference abort callback could not be armed; the timeout "
                "will only be checked after generation returns."
            )
            self._armed_abort_callback = None
            return None
        return factory, setter, callback, ctx

    def _disarm_abort_callback(self, armed: Optional[Tuple[Any, Any, Any, Any]]) -> None:
        """Disarm the callback (NULL callback). Never raises; never masks the result."""
        if armed is None:
            return
        factory, setter, callback, ctx = armed
        try:
            setter(ctx, factory(), None)  # NULL callback disables the hook
        except Exception:  # noqa: BLE001 - cleanup must not replace the inference outcome
            logger.error(
                "The native inference abort callback could not be disarmed; the model "
                "will be reloaded so the armed context can never be reused."
            )
            # Keep the thunk alive while the poisoned context still exists, then drop it.
            self._stale_abort_callbacks.append(callback)
            self._discard_model()
        finally:
            self._armed_abort_callback = None

    @staticmethod
    def _deadline_message(cfg: ExtractionConfig) -> str:
        return f"Local model inference exceeded the {cfg.timeout_seconds:g}s time limit and was stopped."

    def _infer(self, system_instruction: str, user_prompt: str, cfg: ExtractionConfig) -> str:
        """Run one chat completion. Caller holds the lock and the model is loaded."""
        llm = self._llm
        # The inference deadline covers prompt token counting, prompt evaluation and
        # token generation; model loading and the SHA-256 verification happen before
        # it, and the lock wait is bounded separately in generate().
        deadline = _monotonic() + cfg.timeout_seconds
        n_ctx = self._settings.n_ctx
        prompt_tokens = (
            self._count_tokens(system_instruction) + self._count_tokens(user_prompt) + CHAT_TEMPLATE_TOKEN_RESERVE
        )
        budget = n_ctx - prompt_tokens
        if budget < MIN_OUTPUT_TOKENS:
            raise LLMContextOverflowError(
                f"The extraction prompt needs about {prompt_tokens} tokens, leaving {max(budget, 0)} of the "
                f"{n_ctx}-token context window for output (minimum {MIN_OUTPUT_TOKENS}). "
                "Reduce the evidence context or increase LLM_N_CTX."
            )
        max_tokens = min(cfg.max_output_tokens, budget)

        if _monotonic() >= deadline:
            raise LLMTimeoutError(self._deadline_message(cfg))

        kwargs: Dict[str, Any] = {
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": cfg.temperature,
            "seed": self._settings.seed,
            "stream": False,
        }
        supported = _supported_kwargs(llm.create_chat_completion)
        if self._settings.json_schema and (supported is None or "response_format" in supported):
            kwargs["response_format"] = {
                "type": "json_object",
                "schema": build_claims_json_schema(cfg.max_claims),
            }
        if supported is not None:
            kwargs = {k: v for k, v in kwargs.items() if k in supported}

        abort_fired = threading.Event()
        armed = self._arm_abort_callback(llm, deadline, abort_fired)
        inference_error: Optional[BaseException] = None
        result: Any = None
        try:
            result = llm.create_chat_completion(**kwargs)
        except Exception as exc:  # noqa: BLE001 - never echo model/prompt text
            inference_error = exc
        finally:
            # The native call has returned, so the context is still valid here: disarm
            # before any recovery step is allowed to discard or close the model.
            self._disarm_abort_callback(armed)

        if inference_error is not None:
            # Only the abort callback may classify a failure as a timeout.
            if abort_fired.is_set():
                self._recover_after_abort()
                raise LLMTimeoutError(self._deadline_message(cfg)) from None
            raise LLMProviderError(
                f"Local model inference failed ({type(inference_error).__name__})."
            ) from inference_error

        if abort_fired.is_set() or _monotonic() >= deadline:
            self._recover_after_abort()
            raise LLMTimeoutError(self._deadline_message(cfg))

        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError):
            raise LLMOutputFormatError("Local model returned an unexpected completion structure.") from None
        if not isinstance(content, str):
            raise LLMOutputFormatError("Local model returned no text output.")
        if len(content) > cfg.max_response_chars:
            raise LLMResponseTooLargeError(
                f"Model response exceeds the maximum allowed size "
                f"({len(content)} > {cfg.max_response_chars} characters)."
            )
        if finish_reason == "length":
            raise LLMOutputFormatError(
                f"Model output was truncated at the {max_tokens}-token output limit before completing the JSON."
            )
        return content
