"""Descarga de las pestañas «Reglas» y «Catálogos»: mismo contenido que la interfaz, en .xlsx."""
from __future__ import annotations

import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from mto.reglas import catalogos as CATALOGOS
from mto.reglas import clasificacion as CLASIF
from mto.reglas import fuentes as FUENTES
from mto.salidas.export import _cabecera

def sistemas_texto(sistemas) -> str:
    return ", ".join(f"S{n}" for n in sistemas)


def _anchos(ws, anchos: list[int]) -> None:
    for i, a in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = a


def _principal(r: dict) -> str:
    rel = "".join(f" (+ {x['id']})" for x in r.get("relacionadas") or [])
    return f"{r['principal']} · {r['principal_titulo']}{rel}"


def _lista(v) -> str:
    return ", ".join(v) if isinstance(v, list) else (v or "")


_HOJAS = [
    ("Reglas", lambda e: e["tipo"] == "regla", "Reglas: cómo actúa el sistema, en orden de lectura (bloque → regla principal → variante)",
     [("Bloque", lambda r: f"{r['bloque']} · {r['bloque_titulo']}", 26), ("Regla principal", _principal, 32),
      ("Variante", "regla", 10), ("Título", "titulo", 34), ("Definición", "definicion", 60),
      ("Condiciones", "condiciones", 40), ("Consecuencia", "consecuencia", 40),
      ("Fuentes", lambda r: _lista(r["fuentes"]), 22), ("Hipótesis", lambda r: _lista(r["hipotesis"]), 14),
      ("Casos", lambda r: "\n".join(f"{c['regla']} · {c['titulo']}" for c in r["casos"]), 50)]),
    ("Casos", None, "Casos de cada variante: el detalle que aplica el motor, con su fuente y su fundamento",
     [("Caso", "regla", 12), ("Variante", "variante", 10), ("Naturaleza", "naturaleza", 20), ("Título", "titulo", 34),
      ("Definición", "definicion", 60), ("Condiciones", "condiciones", 40), ("Consecuencia", "consecuencia", 40),
      ("Fuente", "tipo_fuente_etiqueta", 16), ("Referencia", "referencia", 34), ("Nivel del fundamento", "nivel", 12),
      ("Hipótesis", lambda r: _lista(r["hipotesis"]), 12), ("Verificación", "verificacion", 30),
      ("Regla técnica", "texto", 50)]),
    ("Hipótesis", lambda e: e["tipo"] == "hipotesis", "Hipótesis: premisas que una regla usa cuando la información explícita no basta",
     [("ID", "regla", 10), ("Título", "titulo", 34), ("Premisa", "premisa", 50), ("Condiciones", "condiciones", 45),
      ("Justificación", "justificacion", 40), ("Caso que la usa", "regla_especifica", 14),
      ("Regla principal", _principal, 30), ("Nivel de evidencia", "nivel", 10),
      ("Sistemas habilitados", lambda r: sistemas_texto(r["sistemas"]), 14),
      ("Confirmación del cliente", "confirmacion", 34), ("Riesgo", "riesgo", 45)]),
    ("Incidencias", lambda e: e["tipo"] == "incidencia", "Códigos de incidencia y de aviso que produce el motor",
     [("Código", "regla", 30), ("Regla principal", _principal, 30), ("Naturaleza", "naturaleza", 20), ("Título", "titulo", 34),
      ("Definición", "definicion", 60), ("Consecuencia", "consecuencia", 40), ("Fuente", "tipo_fuente_etiqueta", 16),
      ("Referencia", "referencia", 34), ("Verificación", "verificacion", 30)]),
]


def reglas_workbook() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    entradas = FUENTES.catalogo_vista()
    casos = [c for e in entradas if e["tipo"] == "regla" for c in e["casos"]]
    for hoja, filtro, titulo, cols in _HOJAS:
        ws = wb.create_sheet(hoja)
        ws["A1"] = titulo
        ws["A1"].font = Font(bold=True, size=13)
        _cabecera(ws, 3, [c[0] for c in cols])
        filas = casos if filtro is None else [e for e in entradas if filtro(e)]
        for i, r in enumerate(filas, start=4):
            for j, (_, k, _) in enumerate(cols, start=1):
                v = k(r) if callable(k) else r.get(k)
                ws.cell(row=i, column=j, value=v or "").alignment = Alignment(vertical="top", wrap_text=True)
        _anchos(ws, [c[2] for c in cols])
        ws.freeze_panes = "A4"
        ws.auto_filter.ref = f"A3:{get_column_letter(len(cols))}{max(ws.max_row, 3)}"
    ws = wb.create_sheet("Políticas")
    ws["A1"] = "Políticas: qué niveles de evidencia e hipótesis consolida cada sistema (las reglas son comunes)"
    ws["A1"].font = Font(bold=True, size=13)
    _cabecera(ws, 3, ["ID", "Sistema", "Nombre", "Alcance", "Niveles aceptados", "Hipótesis autorizadas", "RFQ"])
    for i, p in enumerate(CLASIF.politicas_vista(), start=4):
        hip = ", ".join(f"{h['id']} ({h['nivel']})" for h in p["hipotesis"])
        for j, v in enumerate([p["id"], p["nombre"], p["lema"], p["alcance"], p["niveles"], hip, p["rfq"]], start=1):
            ws.cell(row=i, column=j, value=v).alignment = Alignment(vertical="top", wrap_text=True)
    _anchos(ws, [8, 12, 14, 40, 26, 60, 60])
    return wb


def catalogos_workbook() -> Workbook:
    wb = Workbook()
    indice = wb.active
    indice.title = "Índice"
    indice["A1"] = "Catálogos del sistema"
    cols = ["Sección", "Catálogo", "Naturaleza", "Regla", "Hoja", "Definición", "Condiciones de aplicación", "Consecuencia"]
    _cabecera(indice, 3, cols)
    secciones = dict(CATALOGOS.SECCIONES)
    for i, c in enumerate(CATALOGOS.catalogos(), start=4):
        hoja = re.sub(r"[\[\]:*?/\\↔]", "-", c["titulo"])[:31].strip()
        ws = wb.create_sheet(hoja)
        ws["A1"] = f"{c['titulo']} · {c['regla']}"
        ws["A1"].font = Font(bold=True, size=13)
        for fila, (etq, k) in enumerate((("Definición", "definicion"), ("Condiciones de aplicación", "condiciones"),
                                         ("Consecuencia", "consecuencia")), start=2):
            ws.cell(row=fila, column=1, value=etq).font = Font(bold=True)
            ws.cell(row=fila, column=2, value=c.get(k) or "")
        _cabecera(ws, 6, [lab for _, lab in c["columnas"]])
        for fi, fila in enumerate(c["filas"], start=7):
            for j, (k, _) in enumerate(c["columnas"], start=1):
                ws.cell(row=fi, column=j, value=fila.get(k, "")).alignment = Alignment(vertical="top", wrap_text=True)
        _anchos(ws, [40] * max(len(c["columnas"]), 2))
        ws.freeze_panes = "A7"
        valores = [secciones.get(c.get("seccion"), ""), c["titulo"], c.get("naturaleza") or "", c["regla"], hoja,
                   c.get("definicion") or "", c.get("condiciones") or "", c.get("consecuencia") or ""]
        for j, v in enumerate(valores, start=1):
            indice.cell(row=i, column=j, value=v).alignment = Alignment(vertical="top", wrap_text=True)
        indice.cell(row=i, column=5).hyperlink = f"#'{hoja}'!A1"
    _anchos(indice, [30, 30, 24, 12, 30, 60, 45, 50])
    return wb
