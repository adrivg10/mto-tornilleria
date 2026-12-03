"""Adaptadores LLM: Protocol de costura, backend `claude -p` (subprocess), Null y Fake (tests).

Contrato (N3): complete(system, prompt) -> LLMResponse; cualquier fallo del backend se senala como
LLMError. is_available() es barato y no llama al modelo.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Union

DEFAULT_MODEL = "haiku"          # alias de CLI; se resuelve a claude-haiku-5-5 en la respuesta
DEFAULT_TIMEOUT_S = 120.0
_OFF = ("off", "0", "no", "false")


class LLMError(RuntimeError):
    """Cualquier fallo del backend: no disponible, exit != 0, timeout, JSON invalido."""


@dataclass
class LLMResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd_reported: Optional[float] = None
    model: str = ""
    latency_s: float = 0.0


def llm_forced_off() -> bool:
    return os.environ.get("MTO_LLM", "").strip().lower() in _OFF


class ClaudeCLIAdapter:
    """`claude -p` no interactivo. Herramientas y MCP desactivados; sin persistencia de sesion."""

    def __init__(self, model: Optional[str] = None, timeout_s: float = DEFAULT_TIMEOUT_S,
                 binary: str = "claude"):
        self.model = model or os.environ.get("MTO_LLM_MODEL") or DEFAULT_MODEL
        self.timeout_s = timeout_s
        self.binary = binary

    def is_available(self) -> bool:
        return (not llm_forced_off()) and shutil.which(self.binary) is not None

    def _cwd(self) -> str:
        d = Path(tempfile.gettempdir()) / "mto-llm-cwd"   # cwd neutro: no carga CLAUDE.md del proyecto
        d.mkdir(parents=True, exist_ok=True)
        return str(d)

    def complete(self, system: str, prompt: str) -> LLMResponse:
        cmd = [self.binary, "-p", "--output-format", "json", "--model", self.model,
               "--tools", "", "--no-session-persistence", "--strict-mcp-config",
               "--system-prompt", system, prompt]
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(cmd, cwd=self._cwd(), capture_output=True, text=True,
                                  timeout=self.timeout_s)
        except subprocess.TimeoutExpired as exc:
            raise LLMError(f"timeout tras {self.timeout_s}s") from exc
        except OSError as exc:
            raise LLMError(f"no se pudo ejecutar {self.binary}: {exc}") from exc
        latency = time.perf_counter() - t0
        if proc.returncode != 0:
            raise LLMError(f"exit {proc.returncode}: {proc.stderr.strip()[-200:]}")
        return parse_cli_json(proc.stdout, latency)


def parse_cli_json(stdout: str, latency_s: float) -> LLMResponse:
    try:
        data = json.loads(stdout)
    except ValueError as exc:
        raise LLMError("salida de claude no es JSON") from exc
    if not isinstance(data, dict) or data.get("is_error") or not isinstance(data.get("result"), str):
        raise LLMError("claude devolvio error o sin 'result'")
    usage = data.get("usage") or {}
    model_usage = data.get("modelUsage") or {}
    model = next(iter(model_usage), "")
    cost = data.get("total_cost_usd")
    return LLMResponse(
        text=data["result"],
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
        cache_write_tokens=int(usage.get("cache_creation_input_tokens") or 0),
        cost_usd_reported=float(cost) if cost is not None else None,
        model=model, latency_s=round(latency_s, 6))


class NullAdapter:
    model = "null"

    def is_available(self) -> bool:
        return False

    def complete(self, system: str, prompt: str) -> LLMResponse:
        raise LLMError("NullAdapter: LLM no disponible")


class FakeAdapter:
    """Para tests: responder(system, prompt) -> str, o lanza LLMError."""

    def __init__(self, responder: Callable[[str, str], str], model: str = "fake-llm",
                 available: bool = True):
        self.responder = responder
        self.model = model
        self._available = available
        self.calls: list = []

    def is_available(self) -> bool:
        return self._available

    def complete(self, system: str, prompt: str) -> LLMResponse:
        self.calls.append((system, prompt))
        text = self.responder(system, prompt)
        return LLMResponse(text=text, input_tokens=len(system + prompt) // 4,
                           output_tokens=len(text) // 4, model="claude-haiku-5-5")


def default_adapter() -> Union[ClaudeCLIAdapter, NullAdapter]:
    return NullAdapter() if llm_forced_off() else ClaudeCLIAdapter()
