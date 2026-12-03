"""Segmentador determinista: fila -> elementos del set (reglas §2, S01.01.a/S01.01.b y multiplicidad I03.01.b)."""
from __future__ import annotations

import re
from typing import Optional

from mto.conocimiento import tables as T
from mto.model import PRINCIPALES, Segment, SegmentationResult, SourceRow

_CONECTOR_RE = re.compile(T.CONECTOR)


def _no_confiable(razon: str) -> SegmentationResult:
    return SegmentationResult(segments=[], confiable=False, razon=razon)


def _es_designacion(clausula: str, elemento_tiene_norma: bool) -> bool:
    """True si la clausula (entre comas, en fold) sigue siendo designacion del elemento: trae su
    norma, su medida o el grado marcado que acompana a su norma (ASTM A194, GR 2H)."""
    if T.calidad_suelta(clausula):
        return False
    sc = T.scan(clausula)
    if sc.norma or sc.medida:
        return True
    return elemento_tiene_norma and any(c.extra["marcada"] and not c.extra["catalogo"] for c in sc.calidad)


def _inicio_final(t: str, ini_cuerpo: int, fin: int) -> int:
    """Inicio del final de la frase dentro del ultimo elemento (o `fin`). Lo decide la posicion, no
    el reconocimiento: son final de frase todas las clausulas entre comas que quedan detras de la
    designacion del ultimo elemento (nombre + su norma/medida/grado), se reconozcan o no. Un
    cuantificador explicito de conjunto ('todos', 'all') abre el final de la frase tambien sin coma:
    lo que cuantifica es del conjunto, no del elemento al que queda pegado (N03.01.a)."""
    comas = [ini_cuerpo + m.start() for m in T.SEP_CLAUSULA_RE.finditer(t[ini_cuerpo:fin])]
    inicio = None
    for k, coma in enumerate(comas):
        c_fin = comas[k + 1] if k + 1 < len(comas) else fin
        if _es_designacion(t[coma + 1:c_fin], bool(T.find_normas(t[ini_cuerpo:coma]))):
            inicio = None
        elif inicio is None:
            inicio = coma
    q = T.CUANTIFICADOR_CONJUNTO_RE.search(t, ini_cuerpo, fin if inicio is None else inicio)
    if q is not None:
        sc = T.scan(t[q.end():fin])
        if not (sc.norma or sc.medida):   # si detras sigue la designacion, no es un final de frase
            return q.start()
    return fin if inicio is None else inicio


_MULTIPLICIDAD_RE = re.compile(r"(?<![A-Z0-9./])\d{1,2}(?![A-Z0-9./\"])")   # '2 NUTS', 'W/2' ya cubierto por CONECTOR


def _segmento_sin_nombre(desc: str, t: str) -> Optional[SegmentationResult]:
    """I01.01.a/04: fila sin nombre de N01.01.a pero con una norma, sin conector ni multiplicidad. Es un
    unico elemento, con la norma como unica designacion. Con cero normas, varias normas distintas, o
    cualquier conector/multiplicidad, no hay segmentacion confiable: devuelve None."""
    normas = {m.valor for m in T.find_normas(t)}
    if len(normas) != 1 or _CONECTOR_RE.search(t) or _MULTIPLICIDAD_RE.search(t):
        return None
    seg = Segment(nombre=None, nombre_raw="", texto=desc, span=(0, len(desc)),
                  multiplicador=1, multiplicador_tipo="PRINCIPAL", nombre_span=None, mult_span=None)
    return SegmentationResult(segments=[seg], texto_final="", span_final=None)


def segment(row: SourceRow) -> SegmentationResult:
    desc = row.descripcion
    t = T.fold(desc)
    nombres = T.find_nombres(t)
    if not nombres:
        return _segmento_sin_nombre(desc, t) or _no_confiable("ningun nombre de elemento reconocido (N01.01.a)")
    previo = T.PREFIJO_ELEMENTO_RE.search(t[:nombres[0].start])
    if previo is not None and previo.group("conn") and t[:previo.start()].strip():
        # 'XXXX ... con tuerca': hay un elemento anterior cuyo nombre no esta en la tabla §3
        return _no_confiable("texto unido por conector antes del primer nombre reconocido")
    inicios, mults = [0], [None]
    for prev, n in zip(nombres, nombres[1:]):
        hueco = t[prev.end:n.start]
        m = T.PREFIJO_ELEMENTO_RE.search(hueco)
        if m is None or not m.group("conn"):
            return _no_confiable(f"elemento '{n.original}' sin conector reconocible con el anterior")
        inicios.append(prev.end + m.start())
        mults.append((int(m.group("mult")), (prev.end + m.start("mult"), prev.end + m.end("mult")))
                     if m.group("mult") else None)
    fin_total = len(t)
    ini_final = _inicio_final(t, nombres[-1].end, fin_total) if len(nombres) > 1 else fin_total
    principal = next((i for i, n in enumerate(nombres) if n.valor in PRINCIPALES), 0)
    segs = []
    for i, n in enumerate(nombres):
        fin = inicios[i + 1] if i + 1 < len(nombres) else ini_final
        mult = mults[i]
        if i == principal:
            tipo, valor = "PRINCIPAL", 1
        elif mult:
            tipo, valor = "EXPLICITO", mult[0]
        else:
            tipo, valor = "SUPUESTO", 1
        segs.append(Segment(nombre=n.valor, nombre_raw=desc[n.start:n.end], texto=desc[inicios[i]:fin],
                            span=(inicios[i], fin), multiplicador=valor, multiplicador_tipo=tipo,
                            nombre_span=(n.start, n.end), mult_span=mult[1] if mult else None))
    return SegmentationResult(segments=segs, texto_final=desc[ini_final:fin_total],
                              span_final=(ini_final, fin_total) if ini_final < fin_total else None)
