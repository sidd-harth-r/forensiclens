"""
LlamaCppProvider, provider factory and LLM settings tests (Step 10 B2).

`llama_cpp` is replaced by an in-memory fake module: no llama-cpp-python install,
no model weights and no network are needed. "Model files" are small temporary
.gguf files whose bytes are only hashed, never parsed.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import sys
import threading
import time
import types
import weakref
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest
from fastapi import HTTPException

import app.llm.factory as factory
import app.llm.llamacpp_provider as lp
from app.config import LLMSettings, get_llm_settings
from app.llm.factory import create_llm_provider, get_llm_provider, shutdown_llm_provider
from app.llm.llamacpp_provider import CITATION_ROLES, CLAIM_TYPES, LlamaCppProvider, build_claims_json_schema
from app.llm.provider import (
    ExtractionConfig,
    FakeLLMProvider,
    LLMContextOverflowError,
    LLMOutputFormatError,
    LLMProviderBusyError,
    LLMProviderError,
    LLMProviderUnavailableError,
    LLMResponseTooLargeError,
    LLMTimeoutError,
)
from app.verification.extractor import (
    ERROR_MALFORMED_OUTPUT,
    ERROR_PROVIDER_TIMEOUT,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_RESPONSE_TOO_LARGE,
    ClaimExtractor,
)
from app.verification.schemas import ClaimType, EvidenceRole

MODEL_BYTES = b"GGUF\x03\x00fake-test-model-weights" * 64
MODEL_SHA = hashlib.sha256(MODEL_BYTES).hexdigest()
VALID_JSON = json.dumps({"claims": []})


# ---------------------------------------------------------------------------
# Fake llama_cpp module
# ---------------------------------------------------------------------------


class FakeLlamaState:
    def __init__(self) -> None:
        self.instances: List[Any] = []
        self.calls: List[Dict[str, Any]] = []
        self.behaviour: Optional[Callable[[Dict[str, Any]], Any]] = None
        self.init_error: Optional[BaseException] = None
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.by_ctx: Dict[Any, Any] = {}
        self.registered_callbacks: List[Any] = []


class FakeAbortCallback:
    """Stands in for ``llama_cpp.ggml_abort_callback`` (a CFUNCTYPE instance).

    ``fn is None`` represents the NULL callback used to disarm the hook.
    """

    def __init__(self, fn: Optional[Callable[[Any], bool]] = None) -> None:
        self.fn = fn
        self.calls = 0

    def __call__(self, data: Any = None) -> bool:
        self.calls += 1
        return bool(self.fn(data)) if self.fn is not None else False


def make_fake_module(state: FakeLlamaState, *, gpu_offload: bool = False, with_response_format: bool = True,
                     with_abort_api: bool = True):
    mod = types.ModuleType("llama_cpp")
    mod.__version__ = "0.3.19"

    class FakeLlama:
        def __init__(self, model_path: str, n_ctx: int = 512, n_gpu_layers: int = 0, seed: int = 0,
                     verbose: bool = True, n_threads: Optional[int] = None, chat_format: Optional[str] = None):
            if state.init_error is not None:
                raise state.init_error
            self.kwargs = dict(model_path=model_path, n_ctx=n_ctx, n_gpu_layers=n_gpu_layers, seed=seed,
                               verbose=verbose, n_threads=n_threads, chat_format=chat_format)
            self.closed = False
            self.ctx = object()
            self.armed: Any = None
            self.arm_calls = 0
            self.disarm_calls = 0
            self.reset_calls = 0
            self.reset_error: Optional[BaseException] = None
            self.disarm_error: Optional[BaseException] = None
            state.instances.append(self)
            state.by_ctx[self.ctx] = self

        @classmethod
        def from_pretrained(cls, *a, **k):  # network download - must never be used
            raise AssertionError("from_pretrained must never be called")

        def tokenize(self, text: bytes, add_bos: bool = True, special: bool = False) -> List[int]:
            return list(range(len(text.split())))  # one token per whitespace-separated word

        def _complete(self, call: Dict[str, Any]) -> Any:
            with state.lock:
                state.active += 1
                state.max_active = max(state.max_active, state.active)
            try:
                state.calls.append(call)
                if state.behaviour is not None:
                    return state.behaviour(call)
                return _completion(FakeLLMProvider()._generate_deterministic_claims(call["messages"][1]["content"]))
            finally:
                with state.lock:
                    state.active -= 1

        def close(self) -> None:
            self.closed = True

        def reset(self) -> None:
            self.reset_calls += 1
            if self.reset_error is not None:
                raise self.reset_error

    if with_response_format:
        def create_chat_completion(self, messages, max_tokens=None, temperature=0.8, seed=None, stream=False,
                                   response_format=None):
            return self._complete(dict(messages=messages, max_tokens=max_tokens, temperature=temperature, seed=seed,
                                       stream=stream, response_format=response_format))
    else:
        def create_chat_completion(self, messages, max_tokens=None, temperature=0.8, seed=None, stream=False):
            return self._complete(dict(messages=messages, max_tokens=max_tokens, temperature=temperature,
                                       seed=seed, stream=stream))

    def llama_set_abort_callback(ctx, callback, data):
        state.registered_callbacks.append(callback)
        llm = state.by_ctx.get(ctx)
        if llm is None:
            return
        if getattr(callback, "fn", None) is None:  # NULL callback: disarm
            if llm.disarm_error is not None:
                raise llm.disarm_error
            llm.armed = None
            llm.disarm_calls += 1
        else:
            llm.armed = callback
            llm.arm_calls += 1

    mod.FakeAbortCallback = FakeAbortCallback
    if with_abort_api:
        mod.ggml_abort_callback = FakeAbortCallback
        mod.llama_set_abort_callback = llama_set_abort_callback
    FakeLlama.create_chat_completion = create_chat_completion
    mod.Llama = FakeLlama
    mod.llama_supports_gpu_offload = lambda: gpu_offload
    return mod


def _completion(content: Any, finish_reason: str = "stop") -> Dict[str, Any]:
    return {"choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                         "finish_reason": finish_reason}]}


@pytest.fixture
def state(monkeypatch) -> FakeLlamaState:
    st = FakeLlamaState()
    monkeypatch.setitem(sys.modules, "llama_cpp", make_fake_module(st))
    return st


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    d = tmp_path / "models"
    d.mkdir()
    (d / "test-model.gguf").write_bytes(MODEL_BYTES)
    return d


def _settings(models_dir: Path, **overrides) -> LLMSettings:
    base = LLMSettings(provider="llama_cpp", models_dir=models_dir, model_path="test-model.gguf")
    return replace(base, **overrides)


def _cfg(**kw) -> ExtractionConfig:
    return ExtractionConfig(**kw)


# ---------------------------------------------------------------------------
# Availability: dependency, configuration and model path
# ---------------------------------------------------------------------------


def test_missing_dependency_is_unavailable_with_install_hint(monkeypatch, models_dir):
    monkeypatch.setitem(sys.modules, "llama_cpp", None)  # makes `import llama_cpp` raise ImportError
    provider = LlamaCppProvider(_settings(models_dir))
    assert provider.is_available is False
    assert "not installed" in provider.unavailable_reason()
    with pytest.raises(LLMProviderUnavailableError, match="requirements-llm.txt"):
        provider.generate("sys", "usr")


def test_unconfigured_model_is_unavailable(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, model_path=None))
    assert provider.is_available is False
    with pytest.raises(LLMProviderUnavailableError, match="No local model is configured"):
        provider.generate("sys", "usr")
    assert state.instances == []


def test_missing_model_file(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, model_path="absent.gguf"))
    assert provider.is_available is False
    with pytest.raises(LLMProviderUnavailableError, match="not found in the models directory"):
        provider.generate("sys", "usr")


def test_missing_models_directory(state, tmp_path):
    provider = LlamaCppProvider(_settings(tmp_path / "no-such-dir"))
    with pytest.raises(LLMProviderUnavailableError, match="models directory does not exist"):
        provider.generate("sys", "usr")


@pytest.mark.parametrize("variant", ["traversal", "absolute_outside", "not_gguf", "directory", "models_dir_itself"])
def test_invalid_model_paths_are_rejected(state, models_dir, tmp_path, variant):
    outside = tmp_path / "outside.gguf"
    outside.write_bytes(MODEL_BYTES)
    (models_dir / "weights.bin").write_bytes(MODEL_BYTES)
    (models_dir / "subdir.gguf").mkdir()
    path = {
        "traversal": "../outside.gguf",
        "absolute_outside": str(outside),
        "not_gguf": "weights.bin",
        "directory": "subdir.gguf",
        "models_dir_itself": ".",
    }[variant]
    provider = LlamaCppProvider(_settings(models_dir, model_path=path))
    assert provider.is_available is False
    with pytest.raises(LLMProviderUnavailableError):
        provider.generate("sys", "usr")
    assert state.instances == []  # nothing was loaded


def test_symlink_escaping_models_directory_is_rejected(state, models_dir, tmp_path):
    outside = tmp_path / "outside.gguf"
    outside.write_bytes(MODEL_BYTES)
    link = models_dir / "link.gguf"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted on this system")
    provider = LlamaCppProvider(_settings(models_dir, model_path="link.gguf"))
    with pytest.raises(LLMProviderUnavailableError, match="outside the models directory"):
        provider.generate("sys", "usr")


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS directory junctions are Windows-only")
def test_junction_escaping_models_directory_is_rejected(state, models_dir, tmp_path):
    import _winapi

    outside_dir = tmp_path / "elsewhere"
    outside_dir.mkdir()
    (outside_dir / "escaped.gguf").write_bytes(MODEL_BYTES)
    try:
        _winapi.CreateJunction(str(outside_dir), str(models_dir / "junction"))
    except (OSError, PermissionError):
        pytest.skip("NTFS junction creation not permitted on this system")
    provider = LlamaCppProvider(_settings(models_dir, model_path="junction/escaped.gguf"))
    assert provider.is_available is False
    with pytest.raises(LLMProviderUnavailableError, match="outside the models directory"):
        provider.generate("sys", "usr")
    assert state.instances == []


def test_absolute_path_inside_models_directory_is_accepted(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, model_path=str(models_dir / "test-model.gguf")))
    assert provider.generate("sys", "usr", _cfg()) is not None


# ---------------------------------------------------------------------------
# SHA-256 verification and lazy loading
# ---------------------------------------------------------------------------


def test_sha_mismatch_refuses_to_load_and_is_cached(state, models_dir, monkeypatch):
    hashes = []
    real_hash = lp._sha256_file
    monkeypatch.setattr(lp, "_sha256_file", lambda p: hashes.append(p) or real_hash(p))
    provider = LlamaCppProvider(_settings(models_dir, model_sha256="0" * 64))

    with pytest.raises(LLMProviderUnavailableError, match="failed SHA-256 verification") as exc:
        provider.generate("sys", "usr")
    assert MODEL_SHA in str(exc.value) and "0" * 64 in str(exc.value)
    assert state.instances == []
    # Not re-hashed while the file is unchanged; reported as unavailable.
    with pytest.raises(LLMProviderUnavailableError, match="SHA-256"):
        provider.generate("sys", "usr")
    assert len(hashes) == 1
    assert provider.is_available is False
    assert provider.provenance()["model_sha256"] is None  # never reports an unverified hash


def test_sha_mismatch_is_rechecked_after_the_file_changes(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, model_sha256=hashlib.sha256(b"other").hexdigest()))
    with pytest.raises(LLMProviderUnavailableError):
        provider.generate("sys", "usr")
    (models_dir / "test-model.gguf").write_bytes(b"other")
    assert provider.generate("sys", "usr") is not None
    assert len(state.instances) == 1


def test_matching_sha_loads_and_is_recorded(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, model_sha256=MODEL_SHA))
    provider.generate("sys", "usr")
    prov = provider.provenance()
    assert prov["provider"] == "llama_cpp"
    assert prov["model_sha256"] == MODEL_SHA
    assert prov["model_file_name"] == "test-model.gguf"
    assert prov["model_size_bytes"] == len(MODEL_BYTES)
    assert prov["runtime_version"] == "llama-cpp-python 0.3.19"
    assert prov["runtime_config"]["model_loaded"] is True
    assert prov["runtime_config"]["expected_model_sha256"] == MODEL_SHA


def test_hash_is_computed_without_configured_sha(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.generate("sys", "usr")
    assert provider.provenance()["model_sha256"] == MODEL_SHA


def test_loading_is_lazy_and_happens_once(state, models_dir, monkeypatch):
    hashes = []
    real_hash = lp._sha256_file
    monkeypatch.setattr(lp, "_sha256_file", lambda p: hashes.append(p) or real_hash(p))
    provider = LlamaCppProvider(_settings(models_dir))
    assert provider.is_available is True
    provider.provenance()
    assert state.instances == [] and hashes == [] and provider.is_loaded is False

    for _ in range(3):
        provider.generate("sys", "usr")
    assert len(state.instances) == 1 and len(hashes) == 1 and provider.is_loaded is True


def test_explicit_load(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.load()
    assert provider.is_loaded and len(state.instances) == 1


def test_model_load_failure_is_unavailable(state, models_dir):
    state.init_error = RuntimeError("bad gguf header")
    provider = LlamaCppProvider(_settings(models_dir))
    with pytest.raises(LLMProviderUnavailableError, match="could not be loaded") as exc:
        provider.generate("sys", "usr")
    assert "bad gguf header" not in str(exc.value)
    assert provider.is_available is False


def test_load_arguments_cpu_first_and_quiet(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, n_ctx=2048, n_threads=4, seed=7))
    provider.generate("sys", "usr")
    kw = state.instances[0].kwargs
    assert kw["model_path"] == str((models_dir / "test-model.gguf").resolve())
    assert kw["n_gpu_layers"] == 0 and kw["n_ctx"] == 2048 and kw["n_threads"] == 4 and kw["seed"] == 7
    assert kw["verbose"] is False


def test_gpu_layers_requested_without_gpu_support_runs_on_cpu(state, models_dir, caplog):
    provider = LlamaCppProvider(_settings(models_dir, n_gpu_layers=20))
    with caplog.at_level(logging.WARNING, logger="app.llm.llamacpp_provider"):
        provider.generate("sys", "usr")
    assert state.instances[0].kwargs["n_gpu_layers"] == 20
    assert provider.provenance()["runtime_config"]["gpu_offload_supported"] is False
    assert any("no GPU offload" in r.message for r in caplog.records)


def test_gpu_offload_reported_when_supported(monkeypatch, models_dir):
    st = FakeLlamaState()
    monkeypatch.setitem(sys.modules, "llama_cpp", make_fake_module(st, gpu_offload=True))
    provider = LlamaCppProvider(_settings(models_dir, n_gpu_layers=-1))
    provider.generate("sys", "usr")
    assert provider.provenance()["runtime_config"]["gpu_offload_supported"] is True
    assert st.instances[0].kwargs["n_gpu_layers"] == -1


# ---------------------------------------------------------------------------
# Inference: structured output, limits and errors
# ---------------------------------------------------------------------------


def test_json_schema_constraint_and_generation_arguments(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, seed=3))
    provider.generate("system text", "user text", _cfg(max_claims=7, max_output_tokens=300, temperature=0.0))
    call = state.calls[0]
    assert call["messages"] == [{"role": "system", "content": "system text"},
                                {"role": "user", "content": "user text"}]
    assert call["max_tokens"] == 300 and call["temperature"] == 0.0 and call["seed"] == 3
    assert call["stream"] is False
    fmt = call["response_format"]
    assert fmt["type"] == "json_object"
    assert fmt["schema"]["properties"]["claims"]["maxItems"] == 7
    assert "stopping_criteria" not in call  # never supported by create_chat_completion
    llm = state.instances[0]
    assert llm.arm_calls == 1 and llm.disarm_calls == 1 and llm.armed is None


def test_json_schema_can_be_disabled(state, models_dir):
    LlamaCppProvider(_settings(models_dir, json_schema=False)).generate("s", "u")
    assert state.calls[0]["response_format"] is None


def test_unsupported_api_arguments_are_not_passed(monkeypatch, models_dir):
    st = FakeLlamaState()
    monkeypatch.setitem(sys.modules, "llama_cpp", make_fake_module(st, with_response_format=False))
    assert LlamaCppProvider(_settings(models_dir)).generate("s", "u") is not None
    assert "response_format" not in st.calls[0] and "stopping_criteria" not in st.calls[0]


def test_schema_enums_match_verification_enums():
    assert set(CLAIM_TYPES) == {c.value for c in ClaimType}
    assert set(CITATION_ROLES) == {r.value for r in EvidenceRole}
    schema = build_claims_json_schema(5)
    claim = schema["properties"]["claims"]["items"]
    assert claim["properties"]["claim_type"]["enum"] == list(CLAIM_TYPES)
    assert "citations" in claim["required"]


def test_output_tokens_clamped_to_remaining_context(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, n_ctx=1024))
    user = "word " * 500  # 500 tokens with the fake tokenizer
    provider.generate("sys", user, _cfg(max_output_tokens=2048))
    # 1024 - (1 + 500 + 64 reserve) = 459
    assert state.calls[0]["max_tokens"] == 459


def test_context_overflow(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, n_ctx=512))
    with pytest.raises(LLMContextOverflowError, match="LLM_N_CTX") as exc:
        provider.generate("sys", "word " * 600)
    assert "word" not in str(exc.value)
    assert state.calls == []


def test_malformed_completion_structure(state, models_dir):
    state.behaviour = lambda call: {"unexpected": True}
    with pytest.raises(LLMOutputFormatError, match="unexpected completion structure"):
        LlamaCppProvider(_settings(models_dir)).generate("s", "u")


def test_non_text_content(state, models_dir):
    state.behaviour = lambda call: _completion(None)
    with pytest.raises(LLMOutputFormatError, match="no text"):
        LlamaCppProvider(_settings(models_dir)).generate("s", "u")


def test_malformed_json_is_returned_for_the_extractor_to_reject(state, models_dir):
    state.behaviour = lambda call: _completion('{"claims": [ {"statement": "incomplete')
    extractor = ClaimExtractor(LlamaCppProvider(_settings(models_dir)))
    with pytest.raises(LLMOutputFormatError) as exc:
        extractor.extract_with_provenance("CASE-X", "q", [{"raw_record_id": "R", "evidence_id": "E", "text": "t"}])
    run = exc.value.extraction_run
    assert run.error_category == ERROR_MALFORMED_OUTPUT and run.provider == "llama_cpp"
    assert run.model_sha256 == MODEL_SHA


def test_response_too_large(state, models_dir):
    state.behaviour = lambda call: _completion("x" * 5000)
    provider = LlamaCppProvider(_settings(models_dir))
    with pytest.raises(LLMResponseTooLargeError, match="5000 > 1000"):
        provider.generate("s", "u", _cfg(max_response_chars=1000))
    extractor = ClaimExtractor(provider)
    with pytest.raises(LLMResponseTooLargeError) as exc:
        extractor.extract_with_provenance("CASE-X", "q", [], config=_cfg(max_response_chars=1000))
    assert exc.value.extraction_run.error_category == ERROR_RESPONSE_TOO_LARGE


def test_truncated_output_is_rejected(state, models_dir):
    state.behaviour = lambda call: _completion('{"claims": [', finish_reason="length")
    with pytest.raises(LLMOutputFormatError, match="truncated"):
        LlamaCppProvider(_settings(models_dir)).generate("s", "u")


def test_inference_error_does_not_echo_text(state, models_dir):
    def boom(call):
        raise RuntimeError("SECRET-PROMPT-CONTENT")
    state.behaviour = boom
    with pytest.raises(LLMProviderError) as exc:
        LlamaCppProvider(_settings(models_dir)).generate("s", "SECRET-PROMPT-CONTENT")
    assert "SECRET" not in str(exc.value) and "RuntimeError" in str(exc.value)
    assert not isinstance(exc.value, LLMProviderUnavailableError)


class FakeClock:
    """Deterministic monotonic clock so deadline tests never depend on wall time."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock(monkeypatch) -> FakeClock:
    c = FakeClock()
    monkeypatch.setattr(lp, "_monotonic", c)
    return c


def _fire_abort(llm) -> None:
    """Simulate native code invoking the armed callback after the deadline passed."""
    assert llm.armed is not None
    assert llm.armed(None) is True


def test_timeout_interrupts_generation_and_provider_stays_usable(state, models_dir, clock):
    def aborting(call):
        llm = state.instances[0]
        clock.advance(5.0)   # the deadline passes while tokens are generated
        _fire_abort(llm)     # native abort callback fires: llama_decode returns 2
        raise RuntimeError("llama_decode returned 2")
    state.behaviour = aborting
    provider = LlamaCppProvider(_settings(models_dir))
    started = time.monotonic()
    with pytest.raises(LLMTimeoutError, match="1s time limit"):
        provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    assert time.monotonic() - started < 5
    llm = state.instances[0]
    assert llm.arm_calls == 1 and llm.disarm_calls == 1 and llm.armed is None
    assert llm.reset_calls == 1  # recovered before any reuse
    state.behaviour = None
    assert provider.generate("s", "u") is not None
    assert len(state.instances) == 1


def test_timeout_maps_to_provider_timeout_category(state, models_dir, clock):
    def aborting(call):
        clock.advance(5.0)
        _fire_abort(state.instances[0])
        raise RuntimeError("llama_decode returned 2")
    state.behaviour = aborting
    extractor = ClaimExtractor(LlamaCppProvider(_settings(models_dir)))
    with pytest.raises(LLMTimeoutError) as exc:
        extractor.extract_with_provenance("CASE-X", "q", [], config=_cfg(timeout_seconds=1.0))
    assert exc.value.extraction_run.error_category == ERROR_PROVIDER_TIMEOUT
    assert exc.value.extraction_run.raw_output_text is None


# ---------------------------------------------------------------------------
# Timeout mechanism: abort callback lifecycle, classification and recovery
# ---------------------------------------------------------------------------


def test_abort_callback_is_armed_before_inference_and_disarmed_after(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir))
    seen: Dict[str, bool] = {}

    def behaviour(call):
        llm = state.instances[0]
        seen["armed"] = llm.armed is not None
        seen["provider_ref"] = provider._armed_abort_callback is llm.armed
        return _completion(VALID_JSON)

    state.behaviour = behaviour
    assert provider.generate("s", "u") == VALID_JSON
    assert seen == {"armed": True, "provider_ref": True}
    llm = state.instances[0]
    assert llm.arm_calls == 1 and llm.disarm_calls == 1 and llm.armed is None
    assert provider._armed_abort_callback is None
    assert state.registered_callbacks[-1].fn is None  # disarmed with the NULL callback


def test_abort_callback_is_strongly_referenced_for_the_native_call(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir))
    seen: Dict[str, bool] = {}

    def behaviour(call):
        llm = state.instances[0]
        callback = provider._armed_abort_callback
        seen["same_object"] = callback is llm.armed and callback is not None
        ref = weakref.ref(callback) if callback is not None else None
        seen["alive"] = ref is not None and ref() is callback
        return _completion(VALID_JSON)

    state.behaviour = behaviour
    assert provider.generate("s", "u") == VALID_JSON
    assert seen == {"same_object": True, "alive": True}
    assert provider._armed_abort_callback is None


def test_abort_callback_disarmed_after_ordinary_inference_error(state, models_dir):
    def boom(call):
        raise RuntimeError("native-failure")
    state.behaviour = boom
    provider = LlamaCppProvider(_settings(models_dir))
    with pytest.raises(LLMProviderError) as exc:
        provider.generate("s", "u")
    assert not isinstance(exc.value, LLMTimeoutError)
    llm = state.instances[0]
    assert llm.disarm_calls == 1 and llm.armed is None
    assert provider._armed_abort_callback is None
    assert provider.is_loaded is True  # not a timeout: the model is kept


def test_expired_deadline_before_inference_prevents_the_native_call(state, models_dir, monkeypatch):
    calls = {"n": 0}

    def jump():
        calls["n"] += 1
        return 0.0 if calls["n"] == 1 else 1000.0  # deadline already passed after setup

    monkeypatch.setattr(lp, "_monotonic", jump)
    provider = LlamaCppProvider(_settings(models_dir))
    with pytest.raises(LLMTimeoutError, match="1s time limit"):
        provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    assert state.calls == []
    assert state.instances[0].arm_calls == 0


def test_genuine_native_error_is_not_reported_as_timeout(state, models_dir, clock):
    def boom(call):
        raise RuntimeError("llama_decode returned -1")
    state.behaviour = boom
    provider = LlamaCppProvider(_settings(models_dir))
    with pytest.raises(LLMProviderError) as exc:
        provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    assert not isinstance(exc.value, LLMTimeoutError)
    assert "RuntimeError" in str(exc.value) and "llama_decode" not in str(exc.value)
    assert state.instances[0].reset_calls == 0


def test_cleanup_failure_does_not_mask_the_inference_error(state, models_dir, caplog):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.load()
    llm = state.instances[0]
    llm.disarm_error = RuntimeError("disarm-boom")

    def boom(call):
        raise RuntimeError("native-boom")
    state.behaviour = boom
    with caplog.at_level(logging.ERROR):
        with pytest.raises(LLMProviderError) as exc:
            provider.generate("s", "u")
    assert "RuntimeError" in str(exc.value)
    assert "disarm-boom" not in str(exc.value) and "native-boom" not in str(exc.value)
    assert "could not be disarmed" in caplog.text
    assert provider.is_loaded is False  # poisoned context is never reused
    assert llm.closed is True

    llm.disarm_error = None
    state.behaviour = None
    assert provider.generate("s", "u") is not None  # safe reload
    assert len(state.instances) == 2


def test_recovery_failure_prevents_unsafe_reuse(state, models_dir, clock):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.load()
    llm = state.instances[0]
    llm.reset_error = RuntimeError("reset-boom")

    def aborting(call):
        clock.advance(10.0)
        _fire_abort(state.instances[0])
        raise RuntimeError("llama_decode returned 2")
    state.behaviour = aborting
    with pytest.raises(LLMTimeoutError):
        provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    assert provider.is_loaded is False and llm.closed is True

    state.behaviour = None
    clock.now = 1000.0
    assert provider.generate("s", "u") is not None
    assert len(state.instances) == 2  # reloaded (and re-verified) before reuse


def test_missing_abort_api_uses_post_hoc_timeout(state, models_dir, clock, caplog, monkeypatch):
    monkeypatch.setitem(sys.modules, "llama_cpp", make_fake_module(state, with_abort_api=False))

    def late(call):
        clock.advance(10.0)  # generation returns only after the deadline
        return _completion(VALID_JSON)
    state.behaviour = late
    provider = LlamaCppProvider(_settings(models_dir))
    with caplog.at_level(logging.WARNING):
        with pytest.raises(LLMTimeoutError, match="1s time limit"):
            provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    assert len(state.calls) == 1  # native call happened; this is only a post-hoc check
    assert "cannot interrupt native inference" in caplog.text
    state.behaviour = None
    clock.now = 1000.0
    assert provider.generate("s", "u") is not None


@pytest.mark.parametrize("failure", ["timeout", "cleanup"])
def test_model_lock_is_released_after_timeout_and_cleanup_failures(state, models_dir, clock, failure):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.load()
    llm = state.instances[0]
    if failure == "cleanup":
        llm.disarm_error = RuntimeError("disarm-boom")
        expected = LLMProviderError

        def behaviour(call):
            raise RuntimeError("native-boom")
    else:
        expected = LLMTimeoutError

        def behaviour(call):
            clock.advance(10.0)
            _fire_abort(llm)
            raise RuntimeError("llama_decode returned 2")
    state.behaviour = behaviour
    with pytest.raises(expected):
        provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    assert provider._lock.acquire(timeout=0.5) is True
    provider._lock.release()

    llm.disarm_error = None
    state.behaviour = None
    clock.now = 1000.0
    assert provider.generate("s", "u") is not None


# ---------------------------------------------------------------------------
# Concurrency and shutdown
# ---------------------------------------------------------------------------


def test_concurrent_inference_is_serialized(state, models_dir):
    def work(call):
        time.sleep(0.05)
        return _completion(VALID_JSON)
    state.behaviour = work
    provider = LlamaCppProvider(_settings(models_dir))
    results, errors = [], []

    def run():
        try:
            results.append(provider.generate("s", "u", _cfg(timeout_seconds=30)))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert results == [VALID_JSON] * 6
    assert state.max_active == 1  # never two inferences at once
    assert len(state.instances) == 1  # one cached model


def test_busy_model_times_out_waiting(state, models_dir):
    release = threading.Event()
    started = threading.Event()

    def blocking(call):
        started.set()
        release.wait(10)
        return _completion(VALID_JSON)
    state.behaviour = blocking
    provider = LlamaCppProvider(_settings(models_dir))
    t = threading.Thread(target=lambda: provider.generate("s", "u", _cfg(timeout_seconds=30)))
    t.start()
    assert started.wait(5)
    try:
        with pytest.raises(LLMProviderBusyError, match="busy"):
            provider.generate("s", "u", _cfg(timeout_seconds=1.0))
    finally:
        release.set()
        t.join()


def test_shutdown_releases_model_and_rejects_requests(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.generate("s", "u")
    llm = state.instances[0]
    provider.close()
    assert llm.closed is True and provider.is_loaded is False
    assert provider.is_available is False
    with pytest.raises(LLMProviderUnavailableError, match="shut down"):
        provider.generate("s", "u")
    with pytest.raises(LLMProviderUnavailableError, match="shut down"):
        provider.load()
    provider.close()  # idempotent


def test_shutdown_waits_for_inflight_inference(state, models_dir):
    started = threading.Event()
    order: List[str] = []

    def slow(call):
        started.set()
        time.sleep(0.3)
        order.append("inference-done")
        return _completion(VALID_JSON)
    state.behaviour = slow
    provider = LlamaCppProvider(_settings(models_dir))
    out: List[str] = []
    t = threading.Thread(target=lambda: out.append(provider.generate("s", "u")))
    t.start()
    assert started.wait(5)
    provider.close()
    order.append("closed")
    t.join()
    assert order == ["inference-done", "closed"]
    assert out == [VALID_JSON]  # the in-flight request completed normally
    assert state.instances[0].closed is True


def test_shutdown_before_load_is_safe(state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir))
    provider.close()
    assert state.instances == []


# ---------------------------------------------------------------------------
# Settings and factory
# ---------------------------------------------------------------------------

_LLM_ENV = [
    "LLM_PROVIDER", "LLM_MODELS_DIR", "LLM_MODEL_PATH", "LLM_MODEL_SHA256", "LLM_MODEL_ID", "LLM_N_CTX",
    "LLM_N_THREADS", "LLM_N_GPU_LAYERS", "LLM_SEED", "LLM_CHAT_FORMAT", "LLM_JSON_SCHEMA",
    "LLM_MAX_OUTPUT_TOKENS", "LLM_TIMEOUT_SECONDS",
]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for name in _LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    shutdown_llm_provider()
    yield monkeypatch
    shutdown_llm_provider()


def test_default_settings_select_fake_provider(clean_env, tmp_path):
    s = get_llm_settings()
    assert s.provider == "fake" and s.n_gpu_layers == 0 and s.json_schema is True
    assert s.models_dir == tmp_path / "models"
    assert s.max_output_tokens == 2048 and s.timeout_seconds == 30.0
    assert isinstance(create_llm_provider(), FakeLLMProvider)


def test_llama_cpp_settings_from_environment(clean_env, models_dir, state):
    clean_env.setenv("LLM_PROVIDER", "LLAMA_CPP")
    clean_env.setenv("LLM_MODELS_DIR", str(models_dir))
    clean_env.setenv("LLM_MODEL_PATH", "test-model.gguf")
    clean_env.setenv("LLM_MODEL_SHA256", MODEL_SHA.upper())
    clean_env.setenv("LLM_N_GPU_LAYERS", "8")
    clean_env.setenv("LLM_JSON_SCHEMA", "false")
    s = get_llm_settings()
    assert s.provider == "llama_cpp" and s.model_sha256 == MODEL_SHA and s.n_gpu_layers == 8
    assert s.json_schema is False
    provider = create_llm_provider()
    assert isinstance(provider, LlamaCppProvider)
    assert provider.model_identifier == "test-model"
    assert state.instances == []  # creating the provider never loads the model


@pytest.mark.parametrize(
    "name,value",
    [
        ("LLM_PROVIDER", "openai"),
        ("LLM_PROVIDER", "cloud"),
        ("LLM_MODEL_SHA256", "abc123"),
        ("LLM_N_CTX", "100"),
        ("LLM_N_CTX", "lots"),
        ("LLM_N_GPU_LAYERS", "-2"),
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("LLM_MAX_OUTPUT_TOKENS", "999999"),
        ("LLM_JSON_SCHEMA", "maybe"),
        ("LLM_CHAT_FORMAT", "chatml; rm -rf"),
    ],
)
def test_invalid_settings_are_rejected(clean_env, name, value):
    clean_env.setenv(name, value)
    with pytest.raises(ValueError):
        get_llm_settings()


def test_factory_rejects_unknown_provider_object():
    bogus = LLMSettings()
    object.__setattr__(bogus, "provider", "remote")
    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        create_llm_provider(bogus)


def test_process_provider_singleton_and_shutdown(clean_env, models_dir, state):
    clean_env.setenv("LLM_PROVIDER", "llama_cpp")
    clean_env.setenv("LLM_MODELS_DIR", str(models_dir))
    clean_env.setenv("LLM_MODEL_PATH", "test-model.gguf")
    p1 = get_llm_provider()
    assert get_llm_provider() is p1
    p1.generate("s", "u")
    llm = state.instances[0]
    shutdown_llm_provider()
    assert llm.closed is True and factory._provider is None
    shutdown_llm_provider()  # safe when nothing is running
    assert get_llm_provider() is not p1


def test_no_fallback_when_llama_cpp_is_unavailable(clean_env, monkeypatch):
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    clean_env.setenv("LLM_PROVIDER", "llama_cpp")
    provider = create_llm_provider()
    assert isinstance(provider, LlamaCppProvider) and provider.is_available is False
    with pytest.raises(LLMProviderUnavailableError):
        provider.generate("s", "u")


# ---------------------------------------------------------------------------
# Claims endpoint integration (real temporary case database)
# ---------------------------------------------------------------------------


CASE = "CASE-LLAMA"
LOG = (
    "Jan 15 10:20:30 server sshd[1234]: Failed password for invalid user hacker from 192.168.1.100 port 55432 ssh2\n"
    "Jan 15 10:21:00 server sshd[1235]: Accepted password for root from 10.0.0.1 port 55433 ssh2\n"
).encode("utf-8")


@pytest.fixture
def case_env(tmp_path, monkeypatch):
    from app.cases.database import close_case_db, initialize_case_db
    from app.evidence.service import ingest_evidence
    from app.parsers.openssh import OpenSSHParser
    from app.parsers.persistence import persist_parse_result
    from app.retrieval.embeddings import FakeEmbeddingModel
    from app.retrieval.reranker import FakeReranker
    from app.retrieval.service import RetrievalOrchestrator

    cases_dir = tmp_path / "cases"
    cdir = cases_dir / CASE
    cdir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for name in _LLM_ENV + ["LLM_RETAIN_RAW_OUTPUT"]:
        monkeypatch.delenv(name, raising=False)
    conn = initialize_case_db(cdir / "case.db", CASE, "llama case")
    try:
        ev = ingest_evidence(conn, cdir, CASE, io.BytesIO(LOG), "auth.log", format_name="OPENSSH")
        persist_parse_result(CASE, OpenSSHParser().parse(ev.storage_path, evidence_id=ev.evidence_id), conn=conn)
    finally:
        close_case_db(conn)
    return {
        "cases_dir": cases_dir,
        "orch": RetrievalOrchestrator(embedding_model=FakeEmbeddingModel(), reranker=FakeReranker()),
    }


def _extract(case_env, provider):
    from app.api.claims import extract_case_claims
    from app.verification.schemas import ClaimExtractionRequest

    return extract_case_claims(
        CASE,
        payload=ClaimExtractionRequest(query="password", retrievalMode="KEYWORD_ONLY", retrievalLimit=10),
        orchestrator=case_env["orch"],
        extractor=ClaimExtractor(provider),
    )


def _runs(case_env):
    from app.cases.database import close_case_db, open_case_db

    conn = open_case_db(case_env["cases_dir"] / CASE / "case.db")
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM extraction_runs ORDER BY started_at")]
    finally:
        close_case_db(conn)


def test_endpoint_with_llama_provider_records_full_provenance(case_env, state, models_dir):
    provider = LlamaCppProvider(_settings(models_dir, model_sha256=MODEL_SHA))
    res = _extract(case_env, provider)

    assert res.extracted_claims
    assert res.extraction_method.value == "LLM_ASSISTED"
    assert res.model_identifier == "test-model"
    assert all(c.current_status.value == "UNVERIFIED" for c in res.extracted_claims)
    run = _runs(case_env)[0]
    assert run["status"] == "COMPLETED" and run["provider"] == "llama_cpp"
    assert run["model_sha256"] == MODEL_SHA and run["model_file_name"] == "test-model.gguf"
    assert run["model_size_bytes"] == len(MODEL_BYTES)
    assert run["runtime_version"] == "llama-cpp-python 0.3.19"
    assert run["raw_output_text"] is None and run["raw_output_sha256"]  # raw output opt-in only
    config = json.loads(run["extraction_config_json"])
    assert config["runtime"]["n_gpu_layers"] == 0 and config["runtime"]["model_loaded"] is True
    assert config["extraction"]["max_output_tokens"] == 2048 and config["extraction"]["timeout_seconds"] == 30.0


def test_endpoint_unavailable_llama_provider_returns_503_and_records_run(case_env, monkeypatch):
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    with pytest.raises(HTTPException) as exc:
        _extract(case_env, LlamaCppProvider(LLMSettings(provider="llama_cpp")))
    assert exc.value.status_code == 503 and "not installed" in exc.value.detail
    run = _runs(case_env)[0]
    assert run["status"] == "FAILED" and run["error_category"] == ERROR_PROVIDER_UNAVAILABLE
    assert run["provider"] == "llama_cpp" and run["model_sha256"] is None


def test_endpoint_timeout_returns_504_and_records_run(case_env, state, models_dir, monkeypatch, clock):
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "1")

    def aborting(call):
        clock.advance(10.0)
        _fire_abort(state.instances[0])
        raise RuntimeError("llama_decode returned 2")
    state.behaviour = aborting
    with pytest.raises(HTTPException) as exc:
        _extract(case_env, LlamaCppProvider(_settings(models_dir)))
    assert exc.value.status_code == 504
    run = _runs(case_env)[0]
    assert run["status"] == "FAILED" and run["error_category"] == ERROR_PROVIDER_TIMEOUT
    assert run["raw_output_text"] is None  # partial output is never persisted
    assert run["provider"] == "llama_cpp" and run["model_file_name"] == "test-model.gguf"


def test_endpoint_default_dependency_is_fake_provider(clean_env):
    import app.api.claims as claims_api

    claims_api.set_claim_extractor(None)
    try:
        assert isinstance(claims_api.get_claim_extractor().provider, FakeLLMProvider)
    finally:
        claims_api.set_claim_extractor(None)


def test_app_lifespan_validates_settings_and_shuts_down(clean_env, models_dir, state):
    from fastapi.testclient import TestClient
    from main import app

    clean_env.setenv("LLM_PROVIDER", "llama_cpp")
    clean_env.setenv("LLM_MODELS_DIR", str(models_dir))
    clean_env.setenv("LLM_MODEL_PATH", "test-model.gguf")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        get_llm_provider().generate("s", "u")
        llm = state.instances[0]
    assert llm.closed is True and factory._provider is None

    clean_env.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError, match="Unsupported LLM_PROVIDER"):
        with TestClient(app):
            pass
