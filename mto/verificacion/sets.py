"""D01.03: estado propio del set (todas las lineas de un mismo item_origen = misma fila del MTO).

RESUELTO solo si todos los componentes estan RESUELTA (automatica, validada o aceptada en set); si no, EN_REVISION.
Funcion pura: no cambia el estado de ninguna linea. Una fila de una sola linea tiene estado de set igual a
la correspondencia de su linea (RESUELTA -> RESUELTO, otro -> EN_REVISION)."""
from __future__ import annotations

from mto.model import RESUELTA

RESUELTO = "RESUELTO"
EN_REVISION = "EN_REVISION"


def clave(item_origen) -> str:
    return str(item_origen)


def estado_set(lineas_del_set: list[dict]) -> str:
    """Estado del set a partir de sus lineas (todas con el mismo item_origen)."""
    if not lineas_del_set:
        raise ValueError("un set no puede estar vacio")
    return RESUELTO if all(l["estado"] == RESUELTA for l in lineas_del_set) else EN_REVISION


def agrupar(lineas: list[dict]) -> dict[str, list[dict]]:
    grupos: dict[str, list[dict]] = {}
    for l in lineas:
        grupos.setdefault(clave(l["item_origen"]), []).append(l)
    return grupos


def estados_sets(lineas: list[dict]) -> dict[str, str]:
    """item_origen (como texto) -> estado del set, sobre toda la carga."""
    return {k: estado_set(v) for k, v in agrupar(lineas).items()}


def en_revision(lineas: list[dict]) -> set[str]:
    """item_origen de los sets EN_REVISION: sus componentes no se exportan a la RFQ."""
    return {k for k, est in estados_sets(lineas).items() if est == EN_REVISION}


def retenida(linea: dict, sets_en_revision: set[str]) -> bool:
    """Linea RESUELTA cuyo set esta en revision: conserva su estado, pero se retiene de la RFQ."""
    return linea["estado"] == RESUELTA and clave(linea["item_origen"]) in sets_en_revision


# ---- elegibilidad para la RFQ ----
SET_EN_REVISION = "SET_EN_REVISION"                    # su set tiene componentes sin resolver


def retencion_rfq(lineas: list[dict]) -> dict[str, list[str]]:
    """linea_id -> causas por las que una linea RESUELTA no sale en la RFQ (solo las retenidas).
    D01.03: su set esta en revision (el set va entero o no va). Lo resuelto con una hipotesis no se retiene: elegir
    el sistema ya es aceptar sus hipotesis, y la traza dice cuales se aplicaron."""
    sets_rev = en_revision(lineas)
    return {l["linea_id"]: [SET_EN_REVISION] for l in lineas
            if l["estado"] == RESUELTA and clave(l["item_origen"]) in sets_rev}


def elegibles_rfq(lineas: list[dict]) -> list[dict]:
    """Lineas que salen en la RFQ: RESUELTA y sin ninguna causa de retencion. E5 no retiene."""
    retenidas = retencion_rfq(lineas)
    return [l for l in lineas if l["estado"] == RESUELTA and l["linea_id"] not in retenidas]
