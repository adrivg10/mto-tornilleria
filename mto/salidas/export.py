"""Exportaciones xlsx: solicitud de oferta (RFQ) y cola de ingenieria.

Entrada: lineas en forma dict (Line.to_dict(), tambien tras edicion humana). Funciones puras:
no conocen HTTP ni el almacenamiento de runs.
"""
from __future__ import annotations

import re
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from mto.verificacion.sets import clave, elegibles_rfq, en_revision
from mto.model import FALTA, INCERTIDUMBRE, INCOHERENCIA, RESUELTA, REVISION_MANUAL

CODIGO_ETIQUETA = {
    "INC_TUERCA_CLASE_TORNILLO": "tuerca con clase de tornillo",
    "INC_TORNILLO_CLASE_TUERCA": "tornillo con clase o dureza de tuerca",
    "INC_MATERIAL_CALIDAD": "material no compatible con la calidad",
    "INC_MATERIAL_NORMA": "la norma indica otro material",
    "INC_ARANDELA_CALIDAD": "arandela con calidad de otro tipo de pieza",
    "INC_DUREZA_ISO_7089": "norma ISO 7089 con dureza no válida",
    "INC_NOMBRE_NORMA_ORIGINAL": "nombre no compatible con la norma tal como figura en el MTO",
    "INC_NOMBRE_NORMA_NORMALIZADA": "nombre no compatible con la norma normalizada",
    "INC_DESCRIPCION_COLUMNA": "descripcion y columna del MTO se contradicen",
    "INC_DESCRIPTOR_NORMA": "descriptor de forma no compatible con la norma",
    "INC_NORMA_PASO": "paso fino con una norma de paso grueso",
    "INC_SET_MEDIDA": "medida nominal distinta entre componentes del set",  # sin principal fijo
}
ATRIBUTO_ETIQUETA = {
    "nombre": "nombre", "material": "material", "calidad": "calidad", "medida": "medida",
    "longitud": "longitud", "norma": "norma", "acabado": "acabado", "cantidad": "cantidad",
    "segmentacion": "separación de la fila",
    "set": "composición del set (varios principales, reparto ambiguo)",  # FALTA_DATO_MTO:set
}
HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
GROUP_FILL = PatternFill("solid", fgColor="DCE6F1")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def parse_motivo(motivo: str) -> tuple[str, str, str]:
    """'CATEGORIA:objeto (detalle)' -> (categoria, objeto, detalle). Solo se quita el par de
    paréntesis que envuelve el detalle: 'no reconocido (sellado)' conserva '(sellado)' (E05.03.b)."""
    base, _, resto = motivo.partition(" ")
    categoria, _, objeto = base.partition(":")
    resto = resto.strip()
    if resto.startswith("(") and resto.endswith(")"):
        resto = resto[1:-1]
    return categoria, objeto, resto.strip()


def etiqueta_motivo(motivo: str) -> str:
    """Texto en español para el comprador y para la cola de ingeniería."""
    cat, obj, _ = parse_motivo(motivo)
    if cat == FALTA:
        return f"Falta dato en MTO: {ATRIBUTO_ETIQUETA.get(obj, obj)}"
    if cat == INCOHERENCIA:
        return f"Incoherencia: {CODIGO_ETIQUETA.get(obj, obj)}"
    if cat == INCERTIDUMBRE:
        if obj == "segmentacion":
            return "Incertidumbre: no se pudo separar la fila en elementos"
        if obj == "fragmento":
            # El texto literal del fragmento no reconocido va en la etiqueta.
            _, _, detalle = parse_motivo(motivo)
            return f"Incertidumbre del sistema: fragmento {detalle}".rstrip()
        return f"Incertidumbre del sistema: {ATRIBUTO_ETIQUETA.get(obj, obj)}"
    return motivo


ETIQUETA_AVISO = {
    "AV_DIFERENCIA_ENTRECARAS": "Entrecaras distinta en la norma ISO",
    "AV_DIFERENCIA_ALTURA_TUERCA": "Altura de tuerca distinta en la norma ISO",
    "AV_DIFERENCIA_DIMENSION_ARANDELA": "Medidas de arandela distintas en la norma ISO",
    "AV_PASO_NO_VERIFICABLE": "Equivalencia condicionada no verificable",
    "AV_NO_CONTEMPLADO": "Calidad/material no contemplado en la norma destino",
}


def etiqueta_codigo(codigo: str, titulo: str = "") -> str:
    """Nombre para el comprador de un código de incidencia o de aviso, sin el código interno:
    INC_TUERCA_CLASE_TORNILLO -> «Incoherencia: tuerca con clase de tornillo»."""
    if codigo.startswith("AV_"):
        return f"Aviso: {ETIQUETA_AVISO.get(codigo) or titulo or codigo}"
    nombre = CODIGO_ETIQUETA.get(codigo) or (titulo[:1].lower() + titulo[1:] if titulo else codigo)
    return f"Incoherencia: {nombre}"


def parse_aviso(aviso: str) -> tuple[str, str]:
    """'CODIGO (detalle)' -> (codigo, detalle). Formato de Line.avisos."""
    codigo, _, resto = aviso.partition(" ")
    return codigo, resto.strip().strip("()").strip()


def etiqueta_aviso(aviso: str) -> str:
    """Texto en español del aviso, con el código para trazabilidad. Un aviso nunca envía la
    línea a revisión: solo informa de una diferencia con la norma pedida."""
    codigo, detalle = parse_aviso(aviso)
    base = f"{ETIQUETA_AVISO.get(codigo, codigo)} [{codigo}]"
    return f"{base}: {detalle}" if detalle else base


def etiqueta_aviso_rfq(aviso: str) -> str:
    """Aviso para el proveedor (RFQ): en español y sin códigos internos.
    'AV_DIFERENCIA_ENTRECARAS (DIN 931->ISO 4014 M12: s 19 -> 18 mm)' ->
    'Entrecaras distinta en la norma ISO: DIN 931 → ISO 4014, M12: entrecaras 19 → 18 mm'."""
    codigo, detalle = parse_aviso(aviso)
    base = ETIQUETA_AVISO.get(codigo, "Aviso sobre la norma")
    if not detalle:
        return base
    detalle = re.sub(r"\s*->\s*", " → ", detalle)
    detalle = re.sub(r"(ISO \d+) (M\d)", r"\1, \2", detalle)
    detalle = re.sub(r": s (\S+) → ", r": entrecaras \1 → ", detalle)
    detalle = detalle.replace("no esta en", "no está en").replace("medida '' no permite", "sin medida no se puede")
    detalle = detalle.replace("no permite verificar", "no permite comprobar")
    return f"{base}: {detalle}"


def _vacio(v) -> str:
    return "" if v is None else v


DETALLE_REPETIDO_FONT = Font(color="808080")
GRUPO_FUERA_CATALOGO, GRUPO_SIN_CALIDAD = "Fuera de catálogo", "Sin calidad"


def grupo_rfq(l: dict) -> str:
    """GRUPO_CALIDAD de la RFQ. Una línea resuelta sin grupo dice por qué (calidad editada fuera del catálogo o
    validada sin calidad): así no desaparece al filtrar por grupo."""
    return l.get("grupo_calidad") or (GRUPO_FUERA_CATALOGO if l.get("calidad") else GRUPO_SIN_CALIDAD)


FILA_GRUPO, FILA_DETALLE = "Grupo", "Detalle"   # RFQ: al filtrar por GRUPO_CALIDAD solo quedan filas de detalle


def _autoajustar(ws, anchos: dict[int, int]) -> None:
    for col, ancho in anchos.items():
        ws.column_dimensions[get_column_letter(col)].width = ancho


def _cabecera(ws, fila: int, titulos: list[str]) -> None:
    for i, t in enumerate(titulos, start=1):
        c = ws.cell(row=fila, column=i, value=t)
        c.font, c.fill = HEADER_FONT, HEADER_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)


def rfq_workbook(lineas: list[dict]) -> Workbook:
    """Solo lineas RESUELTA. Agrupa por (Nombre, Norma, Material, Acabado); sub-filas por
    (Calidad, Medida, Longitud, Norma original, Avisos) con la cantidad sumada. Norma original y
    avisos van a nivel de sub-fila: dos lineas con la misma norma normalizada pero distinta norma
    pedida (p. ej. DIN 934 e ISO 4032) no comparten sub-fila, para que el proveedor vea cada una."""
    # Un componente RESUELTA de un set EN_REVISION no sale hasta que el set este resuelto.
    resueltas = elegibles_rfq(lineas)
    grupos: dict[tuple, dict] = {}
    for l in resueltas:
        # Acabados distintos no se agrupan. "" (sin acabado) y CINCADO son grupos distintos.
        # El GRUPO_CALIDAD forma parte del grupo: asi la fila de grupo lleva un unico grupo de calidad y, al filtrar por
        # el, aparece junto a su detalle.
        gk = (_vacio(l["nombre"]), _vacio(l["norma"]), _vacio(l["material"]), _vacio(l["acabado"]), grupo_rfq(l))
        g = grupos.setdefault(gk, {"subs": {}, "items": []})
        # La calidad ORIGINAL separa las sub-filas aunque dos calidades compartan grupo.
        # H04: una línea resuelta con excepción autorizada sale identificada (y no se fusiona con las demás).
        exc = (l.get("traza") or {}).get("excepcion")
        exc_txt = f"Excepción autorizada por {exc['autorizado_por']} ({exc['fecha'][:10]}): {exc['justificacion']}" if exc else ""
        sk = (_vacio(l["calidad"]), grupo_rfq(l), _vacio(l["medida"]), _vacio(l["longitud"]),
              _vacio(l.get("norma_original")), tuple(l.get("avisos") or []), exc_txt)
        g["subs"][sk] = g["subs"].get(sk, 0) + (l["cantidad"] or 0)
        if l["item_origen"] not in g["items"]:
            g["items"].append(l["item_origen"])

    wb = Workbook()
    ws = wb.active
    ws.title = "RFQ"
    ws["A1"] = "Solicitud de oferta (RFQ) - tornillería"
    ws["A1"].font = Font(bold=True, size=14)
    _cabecera(ws, 4, ["Nombre", "Norma", "Material", "Acabado", "Calidad", "Medida", "Longitud",
                      "Cantidad", "Items origen", "Norma original", "Avisos (no bloquean)", "GRUPO_CALIDAD",
                      "Excepción autorizada", "Tipo de fila"])
    fila = 5
    for gk in sorted(grupos):
        g = grupos[gk]
        total = sum(g["subs"].values())
        valores = list(gk[:4]) + [None, None, None, total, ", ".join(str(i) for i in g["items"]), None, None,
                                  gk[4] or None, None, FILA_GRUPO]
        for col, v in enumerate(valores, start=1):
            c = ws.cell(row=fila, column=col, value=v if v != "" else None)
            c.font = Font(bold=True)
            c.fill = GROUP_FILL
        fila += 1
        for sk in sorted(g["subs"]):
            calidad, grupo, medida, longitud, original, avisos, exc_txt = sk
            # El detalle repite Nombre, Norma, Material y Acabado (en gris): al filtrar (p. ej. por GRUPO_CALIDAD)
            # cada fila visible se entiende sola aunque la fila de grupo quede oculta.
            valores = list(gk[:4]) + [calidad, medida, longitud or None, g["subs"][sk], None,
                                  original or None, "; ".join(etiqueta_aviso_rfq(a) for a in avisos) or None, grupo or None,
                                  exc_txt or None, FILA_DETALLE]
            for col, v in enumerate(valores, start=1):
                c = ws.cell(row=fila, column=col, value=v if v != "" else None)
                if col <= 4:
                    c.font = DETALLE_REPETIDO_FONT
            fila += 1
    if not grupos:
        ws.cell(row=5, column=1, value="No hay líneas resueltas todavía.")
    _autoajustar(ws, {1: 30, 2: 22, 3: 20, 4: 14, 5: 14, 6: 12, 7: 12, 8: 12, 9: 30, 10: 18, 11: 60, 12: 16})
    ws.freeze_panes = "A5"
    _filtro(ws, 4, 14, max(fila - 1, 4))
    return wb


def _filtro(ws, fila_cabecera: int, columnas: int, ultima: int) -> None:
    """Autofiltro de Excel en la cabecera (filtrar por GRUPO_CALIDAD, calidad, estado…)."""
    ws.auto_filter.ref = f"A{fila_cabecera}:{get_column_letter(columnas)}{max(ultima, fila_cabecera)}"


def etiqueta_fuente(f: dict) -> str:
    """Origen de una decision por su fuente real: 'I02.02.a · Cliente', 'I01.02.b · Mixta', 'I01.04.a · Hipótesis'."""
    from mto.reglas.clasificacion import TIPOS_FUENTE, clasificar
    regla = f.get("regla") or ""
    if not regla:
        return regla
    from mto.reglas.fuentes import fuente
    try:
        base = fuente(regla)          # el registro manda sobre lo guardado en la traza
    except KeyError:
        base = f
    return f"{regla} · {TIPOS_FUENTE[clasificar(base)['tipo_fuente']]}"


def etiqueta_acabado(v, estado: str | None = None) -> str:
    """'' = la fila no indica acabado (sin acabado). null: 'Sin determinar' solo si el alcance es
    ambiguo en el set; en otro caso (no leido por otra razon, ejecucion guardada) '—'."""
    if v is None:
        return "Sin determinar" if estado == "ALCANCE_AMBIGUO" else "—"
    if v == "":
        return "Sin acabado"
    return str(v)


# ---------------------------------------------------------------- cola de ingeniería
# La primera hoja dice qué hay que cubrir en cada línea, sin códigos internos: celdas a completar en azul, datos
# incoherentes en rojo y la acción en lenguaje llano. La traza técnica queda en la última hoja.
# Azul (casilla a rellenar, como un campo de entrada) para lo que falta; rojo para lo que se contradice.
FALTA_FILL = PatternFill("solid", fgColor="DDEBF7")
FALTA_TEXTO_FONT = Font(italic=True, color="1F4E78")
INCOHERENTE_FILL = PatternFill("solid", fgColor="FFC7CE")
INCOHERENTE_FONT = Font(bold=True, color="9C0006")
ACCION_FILL = PatternFill("solid", fgColor="F2F2F2")
_ATRIBUTOS_COLA = ("nombre", "material", "calidad", "medida", "longitud", "norma", "acabado", "cantidad")
_ART = {"nombre": "el nombre", "material": "el material", "calidad": "la calidad", "medida": "la medida",
        "longitud": "la longitud", "norma": "la norma", "acabado": "el acabado", "cantidad": "la cantidad"}
# Atributos implicados en cada incoherencia (se marcan en naranja).
_ATRIBUTOS_INCOHERENCIA = {
    "INC_TUERCA_CLASE_TORNILLO": ("calidad",), "INC_TORNILLO_CLASE_TUERCA": ("calidad",),
    "INC_ARANDELA_CALIDAD": ("calidad",), "INC_MATERIAL_CALIDAD": ("material", "calidad"),
    "INC_MATERIAL_NORMA": ("material", "calidad", "norma"), "INC_DUREZA_ISO_7089": ("calidad", "norma"),
    "INC_EQUIV_DUREZA": ("calidad", "norma"), "INC_EQUIV_ERRONEA": ("norma",), "INC_EQUIV_PASO": ("medida", "norma"),
    "INC_NOMBRE_NORMA_ORIGINAL": ("nombre", "norma"),
    "INC_NOMBRE_NORMA_NORMALIZADA": ("nombre", "norma"), "INC_DESCRIPTOR_NORMA": ("norma",),
    "INC_NORMA_PASO": ("medida", "norma"), "INC_SET_MEDIDA": ("medida",),
}
_ID_REGLA_RE = re.compile(r"\b[A-Z]\d{2}\.\d{2}(?:\.[a-z])?(?:/[A-Z]\d{2}\.\d{2}(?:\.[a-z])?)*(?::[^\s:]+)?(?::\s*|\s+|$)")
_CODIGO_RE = re.compile(r"\(?\b(INC_[A-Z0-9_]+)\)?")
# Detalles que no añaden nada a «Indicar la calidad»: el dato simplemente no está.
_SIN_EXPLICACION = ("falta el campo", "no escrito y sin regla univoca", "no consta", "obligatorio sin valor")


def _texto_llano(detalle: str) -> str:
    """Detalle del motor sin identificadores de regla ni códigos internos."""
    t = _ID_REGLA_RE.sub("", detalle or "")
    t = _CODIGO_RE.sub(lambda m: CODIGO_ETIQUETA.get(m.group(1), "incoherencia"), t)
    t = re.sub(r"\s*->\s*", " → ", t)
    reemplazos = {"no se infiere de una calidad incoherente": "no se deduce porque la calidad es incoherente",
                  "sin asignar al principal del set": "sin saber a qué componente del set corresponde",
                  "alcance ambiguo en set": "el MTO no dice a qué pieza del set aplica",
                  "sin unidad escrita": "sin unidad (¿mm o pulgadas?)", "frente a": "frente a",
                  "diametro": "diámetro", "metrico": "métrico", "unica": "única", "univoca": "unívoca"}
    for a, b in reemplazos.items():
        t = t.replace(a, b)
    return t.strip(" ;:")


def _accion(motivo_: str, motivos: tuple = ()) -> tuple[str, tuple]:
    """-> (acción en lenguaje llano, atributos que marca). Lo que la persona tiene que cubrir para resolver la línea.
    Acción vacía: el dato se resolverá solo al cubrir otra acción de la misma línea (se marca igualmente)."""
    cat, obj, detalle = parse_motivo(motivo_)
    limpio = _texto_llano(detalle)
    if cat == FALTA:
        if obj == "set":
            return "Aclarar a qué tornillo o espárrago pertenece cada pieza del set", ()
        if obj == "material" and "I01.06" in detalle:
            return "", (obj,)   # se deducirá al corregir la calidad incoherente
        if obj == "material" and any(m.startswith(f"{FALTA}:calidad") for m in motivos):
            return "Indicar el material (o solo la calidad, si de ella se deduce)", (obj,)
        razon = "" if not limpio or limpio == "falta" or any(x in detalle for x in _SIN_EXPLICACION) else f" ({limpio})"
        return f"Indicar {_ART.get(obj, obj)}{razon}", (obj,)
    if cat == INCOHERENCIA:
        attrs = _ATRIBUTOS_INCOHERENCIA.get(obj, ())
        if obj == "INC_DESCRIPCION_COLUMNA":
            attrs = (detalle.split(":")[0],) if ":" in detalle else ()
        etiqueta = CODIGO_ETIQUETA.get(obj, "datos incoherentes")
        que = limpio if limpio and etiqueta in limpio else (f"{etiqueta}: {limpio}" if limpio else etiqueta)
        return f"Corregir: {que} (o confirmarlo como excepción)", attrs
    if cat == INCERTIDUMBRE:
        if obj == "segmentacion":
            return "Separar la fila en sus componentes: el sistema no pudo hacerlo", ()
        if obj == "fragmento":
            m = re.search(r"\((.*)\)\s*$", detalle)
            texto = m.group(1) if m else detalle
            return f"Interpretar «{texto}» (texto no reconocido) y completar el dato al que corresponda", ()
        return f"Confirmar {_ART.get(obj, obj)}" + (f" ({limpio})" if limpio else ""), (obj,)
    return limpio or motivo_, ()


def _recomendacion(l: dict) -> str:
    props = [p for p in (l["traza"].get("llm") or []) if p.get("resultado") == "propuesta" and p.get("valor")]
    return "; ".join(f"{ATRIBUTO_ETIQUETA.get(p['atributo'], p['atributo'])} {p['valor']} (de «{p['texto']}»)"
                     for p in props)


_COLUMNAS_CUBRIR = ["Item", "Línea", "Texto del MTO", "Nombre", "Material", "Calidad", "Medida", "Longitud", "Norma",
                    "Acabado", "Cantidad", "Qué hay que cubrir", "Recomendación"]


def _hoja_cubrir(wb: Workbook, pendientes: list[dict], lineas: list[dict]) -> None:
    ws = wb.create_sheet("Qué cubrir")
    ws["A1"] = "Cola de ingeniería: qué hay que cubrir para que cada línea salga en la RFQ"
    ws["A1"].font = Font(bold=True, size=13)
    _cabecera(ws, 4, _COLUMNAS_CUBRIR)
    for i, l in enumerate(pendientes, start=5):
        acciones, falta, incoherente = [], set(), set()
        for m in l["motivos"]:
            texto, attrs = _accion(m, tuple(l["motivos"]))
            if texto and texto not in acciones:
                acciones.append(texto)
            (incoherente if parse_motivo(m)[0] == INCOHERENCIA else falta).update(attrs)
        valores = [l["item_origen"], l["linea_id"], l["traza"].get("fila_texto", "")]
        valores += ["Sin acabado" if a == "acabado" and l.get(a) == "" else l.get(a) for a in _ATRIBUTOS_COLA]
        valores += ["\n".join(f"{n}. {a}" for n, a in enumerate(acciones, 1)) if len(acciones) > 1 else
                    (acciones[0] if acciones else ""), _recomendacion(l)]
        for col, v in enumerate(valores, start=1):
            c = ws.cell(row=i, column=col, value=None if v in ("", None) else v)
            c.alignment = Alignment(vertical="top", wrap_text=True)
        for k, a in enumerate(_ATRIBUTOS_COLA, start=4):
            c = ws.cell(row=i, column=k)
            if a in incoherente:
                c.fill, c.font = INCOHERENTE_FILL, INCOHERENTE_FONT
            elif a in falta:
                c.fill = FALTA_FILL
                if c.value in (None, ""):
                    c.value, c.font = "completar", FALTA_TEXTO_FONT
        ws.cell(row=i, column=12).fill = ACCION_FILL
        ws.cell(row=i, column=12).font = Font(bold=True)
    if not pendientes:
        ws.cell(row=5, column=1, value="No hay líneas pendientes: todo está resuelto.")
    _autoajustar(ws, {1: 6, 2: 7, 3: 48, 4: 13, 5: 10, 6: 10, 7: 9, 8: 10, 9: 13, 10: 12, 11: 9, 12: 60, 13: 30})
    ws.freeze_panes = "D5"
    _filtro(ws, 4, len(_COLUMNAS_CUBRIR), 4 + len(pendientes))


def _resumen_pendiente(l: dict) -> str:
    """'calidad, material' o 'corregir calidad': lo que le falta a una línea, en pocas palabras."""
    indicar, corregir, otros = [], [], []
    for m in l["motivos"]:
        cat, _obj, _ = parse_motivo(m)
        texto, attrs = _accion(m, tuple(l["motivos"]))
        if cat == INCOHERENCIA:
            corregir += [a for a in attrs if a not in corregir]
        elif attrs:
            indicar += [a for a in attrs if a not in indicar and a not in corregir]
        elif texto:
            otros.append(texto)
    partes = (["indicar " + ", ".join(indicar)] if indicar else []) + \
             (["corregir " + ", ".join(corregir)] if corregir else []) + otros
    return "; ".join(partes)


_COLUMNAS_SETS = ["Item", "Texto del MTO", "Componentes", "Resueltos (esperan)", "Pendientes", "Qué falta"]


def _hoja_sets(wb: Workbook, lineas: list[dict]) -> None:
    """Un set solo va a la RFQ completo: por item, qué líneas esperan y cuáles faltan."""
    ws = wb.create_sheet("Sets bloqueados")
    ws["A1"] = "Sets que no salen en la RFQ porque alguna de sus líneas sigue pendiente"
    ws["A1"].font = Font(bold=True, size=13)
    _cabecera(ws, 3, _COLUMNAS_SETS)
    fila = 4
    for item in sorted(en_revision(lineas), key=lambda k: (len(k), k)):
        del_set = [l for l in lineas if clave(l["item_origen"]) == item]
        if len(del_set) < 2:
            continue
        resueltas = [l for l in del_set if l["estado"] == RESUELTA]
        pendientes = [l for l in del_set if l["estado"] != RESUELTA]
        falta = "; ".join(f"{l['linea_id']} {l['nombre'] or ''}: ".lstrip() + _resumen_pendiente(l) for l in pendientes)
        valores = [del_set[0]["item_origen"], del_set[0]["traza"].get("fila_texto", ""), len(del_set),
                   ", ".join(f"{l['linea_id']} {l['nombre'] or ''}".strip() for l in resueltas) or "—",
                   ", ".join(f"{l['linea_id']} {l['nombre'] or ''}".strip() for l in pendientes), falta]
        for col, v in enumerate(valores, start=1):
            ws.cell(row=fila, column=col, value=v).alignment = Alignment(vertical="top", wrap_text=True)
        fila += 1
    _autoajustar(ws, {1: 6, 2: 60, 3: 12, 4: 30, 5: 26, 6: 70})
    ws.freeze_panes = "A4"
    _filtro(ws, 3, len(_COLUMNAS_SETS), fila - 1)


def ingenieria_workbook(lineas: list[dict]) -> Workbook:
    """Hoja «Qué cubrir»: una fila por línea en revisión con lo que hay que completar o corregir (sin códigos).
    Hoja «Sets bloqueados» (si hay): sets que no salen en la RFQ y qué les falta."""
    pendientes = sorted((l for l in lineas if l["estado"] == REVISION_MANUAL),
                        key=lambda l: (len(clave(l["item_origen"])), clave(l["item_origen"]), l["linea_id"]))
    wb = Workbook()
    wb.remove(wb.active)
    _hoja_cubrir(wb, pendientes, lineas)
    if any(len([o for o in lineas if clave(o["item_origen"]) == k]) > 1 for k in en_revision(lineas)):
        _hoja_sets(wb, lineas)
    return wb


def to_bytes(wb: Workbook) -> bytes:
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
