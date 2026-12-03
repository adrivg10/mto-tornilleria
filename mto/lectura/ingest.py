"""Frontera de entrada: xlsx -> list[SourceRow]. Aqui (y solo aqui) se valida el fichero."""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Optional

import openpyxl

from mto.model import SourceRow
from mto.conocimiento.tables import fold

CABECERAS = {
    "item": ("ITEM", "POS", "POS.", "POSICION", "Nº", "N°", "NO", "NO.", "NUM", "#", "LINE", "LINEA"),
    "descripcion": ("DESCRIPCION", "DESCRIPTION", "DESC", "DESC.", "DESIGNACION", "DENOMINACION"),
    "material": ("MATERIAL", "GRADE", "MATERIAL/GRADE", "CALIDAD", "MATERIAL GRADE"),
    "medida": ("MEDIDA", "SIZE", "DIAMETER", "DIAMETRO", "DIMENSION", "DIMENSIONES", "MEDIDAS"),
    "cantidad": ("CANT", "CANT.", "QTY", "QTY.", "CANTIDAD", "QUANTITY", "CTD", "CTD."),
    "unidad": ("UD", "UD.", "UDS", "UNIT", "UNITS", "UOM", "UNIDAD", "UM"),
}
_SINONIMO = {fold(s): campo for campo, sins in CABECERAS.items() for s in sins}
MAX_FILAS_CABECERA = 20


class IngestError(ValueError):
    pass


def _celda(v) -> str:
    return "" if v is None else str(v).strip()


def detectar_cabecera(filas: list[tuple]) -> Optional[tuple[int, dict]]:
    """-> (indice de fila, {campo: columna}) de la primera fila que nombra DESCRIPCION y otro campo."""
    for i, fila in enumerate(filas[:MAX_FILAS_CABECERA]):
        cols = {}
        for j, v in enumerate(fila):
            campo = _SINONIMO.get(fold(_celda(v)))
            if campo and campo not in cols:
                cols[campo] = j
        if "descripcion" in cols and len(cols) >= 2:
            return i, cols
    return None


# «1.000» o «1,000»: separador de miles o decimales, segun el pais. No se adivina: la cantidad queda sin valor.
_MILES_AMBIGUO_RE = re.compile(r"\d{1,3}(?:[.,]\d{3})+")


def _cantidad(v) -> Optional[int]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v) if math.isfinite(v) and float(v) == int(v) else None
    texto = _celda(v)
    if _MILES_AMBIGUO_RE.fullmatch(texto):
        return None
    try:
        f = float(texto.replace(",", "."))
    except ValueError:
        return None
    return int(f) if math.isfinite(f) and f == int(f) else None


def _items_unicos(rows: list[SourceRow]) -> list[SourceRow]:
    """Cada fila del MTO es su propio set. Un ITEM repetido (o el numero de fila de una fila sin ITEM que coincide con
    otro) recibe un sufijo: «7», «7-2», «7-3»… Asi dos filas distintas nunca se fusionan en un set."""
    vistos: dict = {}
    for r in rows:
        clave = str(r.item)
        vistos[clave] = vistos.get(clave, 0) + 1
        if vistos[clave] > 1:
            r.item = f"{clave}-{vistos[clave]}"
    return rows


def filas_a_rows(filas: list[tuple], hoja: str = "") -> list[SourceRow]:
    cab = detectar_cabecera(filas)
    if cab is None:
        return []
    idx, cols = cab

    def get(fila, campo):
        j = cols.get(campo)
        return fila[j] if j is not None and j < len(fila) else None

    rows = []
    for n, fila in enumerate(filas[idx + 1:], start=idx + 2):
        desc = _celda(get(fila, "descripcion"))
        if not desc:
            continue
        item = get(fila, "item")
        if isinstance(item, float) and item == int(item):
            item = int(item)
        rows.append(SourceRow(item=item if item is not None else n, descripcion=desc,
                              material_col=_celda(get(fila, "material")), medida_col=_celda(get(fila, "medida")),
                              cantidad=_cantidad(get(fila, "cantidad")), unidad=_celda(get(fila, "unidad")),
                              hoja=hoja, fila=n))
    return rows


def read_xlsx(path) -> list[SourceRow]:
    p = Path(path)
    if not p.is_file():
        raise IngestError(f"no existe el fichero: {p}")
    try:
        wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
    except Exception as exc:  # frontera: fichero corrupto / no xlsx
        raise IngestError(f"no se puede leer como xlsx: {p} ({exc})") from exc
    rows = []
    for ws in wb.worksheets:
        if getattr(ws, "sheet_state", "visible") != "visible":   # una hoja oculta no es parte del MTO entregado
            continue
        rows.extend(filas_a_rows([tuple(r) for r in ws.iter_rows(values_only=True)], ws.title))
    rows = _items_unicos(rows)
    if not rows:
        raise IngestError("no se encontro ninguna hoja con cabecera DESCRIPCION/DESCRIPTION y filas de datos")
    return rows
