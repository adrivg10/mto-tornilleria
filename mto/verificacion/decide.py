"""Decisor de estado: RESUELTA solo si todos los obligatorios vienen de reglas
deterministas o de extraccion verificada y no hay ningun motivo de revision."""
from __future__ import annotations

from typing import Optional

from mto.model import INCERTIDUMBRE, NO_VERIFICADO, OBLIGATORIOS, RESUELTA, REVISION_MANUAL, AttrTrace, motivo


def decide(attrs: dict[str, AttrTrace], cantidad: Optional[int], motivos: list[str]) -> tuple[str, list[str]]:
    """-> (estado, motivos completos). Red de seguridad: un obligatorio vacio o no verificado sin
    motivo propio nunca sale RESUELTA; se tipa como INCERTIDUMBRE_SISTEMA."""
    out = list(motivos)

    def cubierto(attr: str) -> bool:
        return any(m.split(" ")[0].endswith(f":{attr}") for m in out)

    for attr in OBLIGATORIOS:
        tr = attrs.get(attr)
        if tr is None or tr.normalizado is None:
            if not cubierto(attr):
                out.append(motivo(INCERTIDUMBRE, attr, "obligatorio sin valor"))
        elif NO_VERIFICADO in tr.flags and not cubierto(attr):
            out.append(motivo(INCERTIDUMBRE, attr, "valor no verificado contra el texto de la fila"))
    if cantidad is None and not cubierto("cantidad"):
        out.append(motivo(INCERTIDUMBRE, "cantidad", "sin cantidad"))
    return (REVISION_MANUAL if out else RESUELTA), out
