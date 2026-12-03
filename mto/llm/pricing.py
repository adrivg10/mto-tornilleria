"""Precios LLM y conversion a EUR.

Precios de API por MTok (USD), modelo claude-haiku-5-5:
  - entrada 0.10, salida 0.50 hasta 100K tokens de prompt; por encima 0.50 / 2.50.
  - Fuente: https://platform.claude.com/docs/en/about-claude/pricing (tabla de modelos del skill
    claude-api, cache 2026-11-03; consultada el 2026-11-24). No se usan precios de memoria.
  - Lectura de cache 0.1x del precio de entrada (multiplicador general de prompt-caching;
    derivado, no listado por modelo en la tabla).
  - Escritura de cache 2x (TTL 1 h), NO 1.25x: la CLI usa TTL 1 h. Evidencia (llamada live
    2026-11-24, claude-haiku-5-5): cache_creation 1441 tok, input 2, output 245 -> 2x da
    0.00041090 USD = total_cost_usd reportado 0.0004109; 1.25x daria 0.00030 (no cuadra).
EUR: EUR_PER_USD = 0.92 es una ASUNCION (2026-11-24) sin fuente verificada en este entorno;
cambiar aqui si se dispone de un tipo de cambio oficial. El coste USD reportado por la CLI
(total_cost_usd) se guarda aparte para contrastar.
"""
from __future__ import annotations

from typing import Optional

PRICES_USD_PER_MTOK = {
    "claude-haiku-5-5": {
        "long_threshold_tokens": 100_000,
        "short": {"input": 0.10, "output": 0.50, "cache_write": 0.20, "cache_read": 0.01},
        "long": {"input": 0.50, "output": 2.50, "cache_write": 1.00, "cache_read": 0.05},
    },
}

EUR_PER_USD = 0.92  # ASUNCION, ver cabecera


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_write_tokens: int = 0,
             cache_read_tokens: int = 0) -> Optional[float]:
    """Coste USD de una llamada con los precios publicos; None si el modelo no tiene precio."""
    p = PRICES_USD_PER_MTOK.get(model)
    if p is None:
        return None
    total_prompt = input_tokens + cache_write_tokens + cache_read_tokens
    t = p["long"] if total_prompt > p["long_threshold_tokens"] else p["short"]
    usd = (input_tokens * t["input"] + output_tokens * t["output"]
           + cache_write_tokens * t["cache_write"] + cache_read_tokens * t["cache_read"])
    return usd / 1_000_000


def usd_to_eur(usd: float) -> float:
    return usd * EUR_PER_USD
