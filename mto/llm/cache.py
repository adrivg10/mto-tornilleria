"""Cache en disco de respuestas LLM. Clave = sha256(modelo, system, prompt).

Directorio: $MTO_LLM_CACHE_DIR o <proyecto>/.cache/llm. Es una optimizacion: cualquier error de
E/S se ignora (el run nunca falla por la cache).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = _PROJECT_ROOT / ".cache" / "llm"


def cache_key(model: str, system: str, prompt: str) -> str:
    h = hashlib.sha256()
    for part in (model, system, prompt):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class DiskCache:
    def __init__(self, root: Optional[os.PathLike] = None):
        self.root = Path(root or os.environ.get("MTO_LLM_CACHE_DIR") or DEFAULT_DIR)

    def get(self, key: str) -> Optional[dict]:
        try:
            return json.loads((self.root / f"{key}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def put(self, key: str, data: dict) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.root / f"{key}.{os.getpid()}.tmp"
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.root / f"{key}.json")
        except OSError:
            pass
