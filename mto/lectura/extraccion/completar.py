"""Cierre de cada componente: longitud (I01.04), nombre ausente por la norma (I01.01), norma, calidad, material
deducido (I01.02), acabado y cantidad (I03)."""
from __future__ import annotations

import re

from typing import NamedTuple, Optional

from mto.verificacion import coherence as C
from mto.reglas import politicas as P
from mto.conocimiento import tables as T
from mto.verificacion import componente as V
from mto.model import ACABADO_EXPLICITO, ACABADO_NO_ESPECIFICADO, AttrTrace, FALTA, INCERTIDUMBRE, PipelineConfig, SIN_LONGITUD, SourceRow, motivo
from mto.lectura.extraccion.elemento import Elem


class Longitud(NamedTuple):
    traza: Optional[AttrTrace]
    motivo: Optional[str] = None
    flag: Optional[str] = None                 # flag de linea
    bloqueada: Optional[P.Hipotesis] = None    # hipotesis de unidad que el sistema no autoriza


def resolver_longitud(nombre: Optional[str], medida: Optional[str], long_raw: Optional[tuple],
                      umbral: float = T.UMBRAL_PULGADAS_MM, sistema: int = P.SISTEMA_POR_DEFECTO) -> Longitud:
    """V01.01.a + I01.04.a..03. Leer en mm una longitud sin unidad es una hipotesis (I01.04.a = HYP02,
    I01.04.b = HYP04). Si el sistema no la autoriza, la longitud queda sin valor (el texto original se conserva
    en la traza) y sale FALTA_DATO_MTO:longitud nombrando la hipotesis."""
    if nombre in SIN_LONGITUD:
        return Longitud(AttrTrace(None, None, "N/A", ["V01.01.a:no aplica"]))
    if long_raw is None:
        return Longitud(None, motivo(FALTA, "longitud", "V01.01.a: obligatoria y no consta"))
    num, uni, frag = long_raw
    if uni == "mm":
        return Longitud(AttrTrace(frag, f"{num} mm", f"{T.fmt_num(num)} mm", ["V01.01.a"]))
    if uni == '"':
        reglas = ["V01.01.a", "E01.01.b"] if T.FRACCION_ESPACIO_LONG_RE.search(T.fold(frag or "")) else ["V01.01.a"]
        return Longitud(AttrTrace(frag, f'{num}"', f'{num}"', reglas))
    try:
        valor = float(num)
    except ValueError:
        valor = None
    if medida and medida.startswith("M"):
        regla, flags, flag = "I01.04.a", [], None
    elif medida and valor is not None and valor > umbral:
        regla, flags, flag = "I01.04.b", ["unidad inferida"], "I01.04.b unidad inferida"
    else:
        return Longitud(AttrTrace(frag, num, None, ["V01.01.a", "I01.04.c"], ["sin unidad"]),
                        motivo(INCERTIDUMBRE, "longitud", f"I01.04.c: '{num}' sin unidad, plausible en pulgadas y en mm"))
    hyp = P.bloqueada(regla, sistema)
    if hyp is not None:
        return Longitud(AttrTrace(frag, num, None, ["V01.01.a"], ["sin unidad"]),
                        motivo(FALTA, "longitud", P.detalle_no_autorizada(hyp, sistema, f"'{num}' sin unidad escrita")),
                        None, hyp)
    return Longitud(AttrTrace(frag, num, f"{T.fmt_num(num)} mm", ["V01.01.a", regla], flags), None, flag)


def _resolver_nombre_ausente(el: Elem) -> None:
    """I01.01.a/04: sin nombre, la norma explicita decide. Un unico tipo -> se infiere con flag y fuente;
    varios tipos -> revision sin desambiguar; sin entrada conocida -> V02.03.c y el motivo de siempre."""
    r = C.nombre_ausente(el.attrs.get("norma"))
    if r.nombre is not None:
        el.nombre = r.nombre
        el.attrs["nombre"] = AttrTrace(None, None, r.nombre, ["I01.01.a"], ["inferido de norma"])
        el.add_flag(f"I01.01.a nombre inferido de norma ({r.clave}: {r.cita})")
    elif r.candidatos:
        el.attrs["nombre"] = AttrTrace(None, None, None, ["I01.01.b"], ["varios tipos de componente"])
        el.add_motivo(motivo(INCERTIDUMBRE, "nombre", f"I01.01.b varios tipos segun {r.clave}: {'/'.join(r.candidatos)}"))
    else:
        el.add_motivo(motivo(INCERTIDUMBRE, "nombre", "nombre de elemento no reconocido"))


def fracciones_separadas(els: list, sistema: int) -> None:
    """E01.01.b (HYP05): «1 1/8"» se lee como «1-1/8"» solo si el sistema autoriza la hipotesis. Si no, la medida (y la
    longitud en pulgadas escrita igual) quedan sin valor y la linea va a revision nombrando la hipotesis."""
    hyp = P.bloqueada("E01.01.b", sistema)
    if hyp is None:
        return
    for el in els:
        med = el.attrs.get("medida")
        if med is not None and "E01.01.b" in med.reglas:
            del el.attrs["medida"]
            el.bloquear(hyp, "medida", sistema, f"'{med.fragmento or med.original}' con la fracción separada por espacio")
        if el.long_raw is not None and el.long_raw[1] == '"' and T.FRACCION_ESPACIO_LONG_RE.search(T.fold(el.long_raw[2] or "")):
            el.long_raw = None
            el.bloquear(hyp, "longitud", sistema, "longitud con la fracción separada por espacio")


def cantidad_de_set(els: list, row: SourceRow) -> None:
    """En un set, el principal en plural o con un numero delante («2 STUD BOLTS», «STUD BOLTS … W/ 4 NUTS») deja sin
    saber si la cantidad del MTO cuenta sets o piezas del principal: la cantidad de todo el set va a revision."""
    if len(els) < 2:
        return
    for p in els:
        if p.seg.multiplicador_tipo != "PRINCIPAL" or p.seg.nombre_span is None:
            continue
        previo = row.descripcion[p.seg.span[0]:p.seg.nombre_span[0]]
        if T.es_plural(p.seg.nombre_raw) or re.search(r"\d", previo):
            for el in els:
                if el.subset != p.subset:
                    continue
                el.cantidad = None
                el.add_motivo(motivo(INCERTIDUMBRE, "cantidad",
                                     f"'{row.descripcion[p.seg.span[0]:p.seg.nombre_span[1]].strip()}': no se sabe si la cantidad cuenta sets o piezas"))


def _finalizar(el: Elem, row: SourceRow, config: PipelineConfig) -> None:
    if el.nombre is None:
        _resolver_nombre_ausente(el)
    if el.valor("medida") is None and not el.incierto("medida") and not any(
            m.startswith(f"{FALTA}:medida") for m in el.motivos):
        el.add_motivo(motivo(FALTA, "medida", "E01.01: no consta"))
    if not el.incierto("longitud") and not any(a == "longitud" for _, a in el.no_autorizadas):   # la de la columna, bloqueada
        lon = resolver_longitud(el.nombre, el.valor("medida"), el.long_raw, config.umbral_pulgadas_mm, config.sistema)
        if lon.traza:
            el.attrs["longitud"] = lon.traza
        if lon.motivo:
            el.add_motivo(lon.motivo)
        if lon.flag:
            el.add_flag(lon.flag)
        if lon.bloqueada is not None:
            el.no_autorizadas.append((lon.bloqueada.id, "longitud"))
    if el.valor("norma") is None and not el.incierto("norma"):
        vals = {a: el.valor(a) for a in ("calidad", "medida", "material", "acabado")}
        comp = T.normas_compatibles(el.nombre, vals)
        if len(comp) == 1:
            el.attrs["norma"] = AttrTrace(None, None, comp[0]["norma"], ["I01.03.a", "I01.03.b", "D03.01.a"],
                                          ["inferida", "evidencia: " + comp[0]["evidencia"]])
            el.add_flag("I01.03.b norma inferida")
        elif len(comp) > 1:
            el.add_motivo(motivo(FALTA, "norma", "I01.03.c: " + "/".join(c["norma"] for c in comp)))
        else:
            el.add_motivo(motivo(FALTA, "norma", "I01.03.a/I01.03.d: no consta y la base de conocimiento no basta"))
    if el.valor("calidad") is None and not el.incierto("calidad") and not any(
            m.startswith(f"{FALTA}:calidad") for m in el.motivos):   # E05.02: el motivo de alcance ambiguo prevalece sobre el generico
        el.add_motivo(motivo(FALTA, "calidad", "N03.01.a: falta el campo calidad"))
    if el.valor("material") is None:
        d, bloqueos = V.deducir_material(el, equivalencia=config.norm_validation, coherencia=config.coherence)
        if bloqueos:
            el.set_reglas.append("I01.06")
        if d:
            el.attrs["material"] = V.traza_material(d)
        elif bloqueos:
            if not el.incierto("material"):
                el.add_motivo(motivo(FALTA, "material", C.detalle_material_no_inferido(bloqueos)))
        elif not el.incierto("material"):
            el.add_motivo(motivo(FALTA, "material", "I01.02.a: no escrito y sin regla univoca"))
    if "acabado" not in el.attrs and not el.incierto("acabado"):
        el.attrs["acabado"] = AttrTrace(None, None, "", ["N01.03:en blanco"])
    v = el.valor("acabado")
    if el.estado_acabado is None and v is not None:
        el.estado_acabado = ACABADO_EXPLICITO if v else ACABADO_NO_ESPECIFICADO
    _cantidad(el, row, config.sistema)


def cantidad_valida(q) -> Optional[int]:
    """I03.02.d: la cantidad del MTO vale si es un entero positivo. None si falta o no vale."""
    if isinstance(q, bool) or not isinstance(q, (int, float)) or q != int(q) or q <= 0:
        return None
    return int(q)


# Unidades en las que la cantidad del MTO cuenta piezas o sets. Con cualquier otra (KG, M, CAJA, PAR…) no se sabe
# cuantas piezas son: la cantidad no se calcula.
UNIDADES_PIEZA = frozenset({"", "U", "UD", "UDS", "UN", "UNID", "UNIDAD", "UNIDADES", "PZ", "PZA", "PZAS", "PIEZA", "PIEZAS",
                            "PC", "PCS", "PCE", "PCES", "EA", "EACH", "NO", "NO.", "N", "SET", "SETS", "JUEGO", "JUEGOS",
                            "CONJUNTO", "CONJUNTOS", "KIT", "KITS"})


def unidad_de_piezas(unidad: str) -> bool:
    return T.fold(unidad or "").strip().rstrip(".") in UNIDADES_PIEZA or T.fold(unidad or "").strip() in UNIDADES_PIEZA


def _cantidad(el: Elem, row: SourceRow, sistema: int = 3) -> None:
    """N01.02.a: Q_componente = Q_MTO x M_componente (I03.02.a-08)."""
    q = cantidad_valida(row.cantidad)
    tipo, mult = el.seg.multiplicador_tipo, el.seg.multiplicador
    if mult is None:
        mult = 1
    solo = not el.en_set
    if solo:
        reglas = ["I03.02.a"]
    elif tipo == "EXPLICITO" and mult == 0:   # «WITH 0 NUTS»: no se convierte en 1
        reglas, mult = ["I03.01.d"], None
        el.add_motivo(motivo(INCERTIDUMBRE, "cantidad", f"multiplicador 0 delante de '{el.seg.nombre_raw}'"))
    elif tipo == "EXPLICITO":
        reglas = ["I03.01.b"]
        el.add_flag(f"I03.01.b x{mult}")
    elif tipo == "INCIERTO":   # hay un numero delante del componente que no se sabe asignar: no se supone 1
        reglas, mult = ["I03.01.d"], None
        el.add_motivo(motivo(INCERTIDUMBRE, "cantidad", f"multiplicador no identificable delante de '{el.seg.nombre_raw}'"))
    elif tipo == "SUPUESTO" and T.es_plural(el.seg.nombre_raw):
        reglas, mult = ["I03.01.d"], None
        el.add_flag("I03.01.d plural sin multiplicidad")
        el.add_motivo(motivo(FALTA, "cantidad", f"I03.01.d: '{el.seg.nombre_raw}' en plural sin multiplicidad"))
    elif tipo == "SUPUESTO" and (hyp := P.bloqueada("I03.01.c", sistema)) is not None:
        reglas, mult = ["I03.01.c"], None      # HYP01 desactivada (ablacion): singular sin numero no se resuelve
        el.bloquear(hyp, "cantidad", sistema, f"'{el.seg.nombre_raw}' en singular sin multiplicidad")
    elif tipo == "SUPUESTO":
        reglas = ["I03.01.c"]
        el.add_flag("I03.01.c cantidad supuesta")
    else:
        reglas = ["I03.01.a"]
    if q is None:
        reglas.append("I03.02.d")
        el.add_motivo(motivo(FALTA, "cantidad", "I03.02.d: cantidad ausente o no valida en el MTO"))
    elif not unidad_de_piezas(row.unidad):
        mult = None
        el.add_motivo(motivo(INCERTIDUMBRE, "cantidad", f"unidad '{row.unidad}' que no cuenta piezas ni sets"))
    if q is not None and mult is not None:
        el.cantidad = q * mult
        if not solo:
            reglas.append("I03.02.b")
    el.cantidad_reglas = reglas
    el.cantidad_mto, el.multiplicidad = q, mult
