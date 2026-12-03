"""Lectura del trozo de descripcion de cada componente: atributos propios y fragmentos no reconocidos."""
from __future__ import annotations

import re

from mto.conocimiento import tables as T
from mto.model import AttrTrace, INCERTIDUMBRE, Segment, SourceRow, motivo
from mto.lectura.extraccion.elemento import Elem, _asignar_unico, _distintos, _valor_ambiguo
from mto.lectura.extraccion.fragmentos import _resolver_resto


def _parse_elemento(row: SourceRow, seg: Segment, resolver) -> Elem:
    s0, e0 = seg.span
    desc = row.descripcion
    t = T.fold(desc[s0:e0])
    mascaras = [(sp[0] - s0, sp[1] - s0) for sp in (seg.nombre_span, seg.mult_span) if sp]
    sc = T.scan(t, tuple(mascaras))
    el = Elem(seg=seg, nombre=seg.nombre)
    el.attrs["nombre"] = AttrTrace(seg.nombre_raw, seg.nombre_raw, seg.nombre, ["N01.01.a"])

    def frag(m):
        return desc[s0 + m.start:s0 + m.end]

    _asignar_unico(el, "norma", sc.norma, frag)
    _asignar_unico(el, "medida", [m for m in sc.medida if m.valor], frag)
    ambiguas = [m for m in sc.calidad if T.es_ambigua(m)]
    if ambiguas:   # E01.02.d: ni ese valor ni otro que lo acompane
        _valor_ambiguo(el, frag(ambiguas[0]), ambiguas[0].original)
    else:
        _asignar_unico(el, "calidad", sc.calidad, frag)
    _asignar_unico(el, "acabado", sc.acabado, frag)
    _asignar_unico(el, "material", sc.material, frag)
    longs = {(m.extra["long"], m.extra["unidad"]): m for m in sc.medida if m.extra["long"]}
    if len(longs) == 1:
        (num, uni), m = next(iter(longs.items()))
        el.long_raw = (num, uni, frag(m))
    elif len(longs) > 1:
        el.add_motivo(motivo(INCERTIDUMBRE, "longitud", "varias longitudes en el elemento"))
    for _, _, tok in sc.resto:
        _resolver_resto(el, row, tok, resolver)
    return el


def _scan_modificadores(texto: str) -> tuple[T.Scan, list]:
    """Scan de un texto de modificadores (final de frase / columna MATERIAL). Un '8'/'10' que
    ocupa una clausula entera cuenta como calidad marcada por contexto."""
    sueltas, mascaras = [], []
    ini = 0
    for sep in list(re.finditer(T.SEP_CLAUSULA_RE.pattern + "|/", texto)) + [None]:
        fin = sep.start() if sep else len(texto)
        c = T.calidad_suelta(texto[ini:fin]) if fin > ini else None
        if c:
            sueltas.append(c)
            mascaras.append((ini, fin))
        ini = sep.end() if sep else fin
    sc = T.scan(texto, tuple(mascaras))
    return sc, _distintos(list(sc.calidad) + sueltas)
