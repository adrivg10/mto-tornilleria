"""Orquestacion: fuente -> RunResult. Cascara fina; la logica vive en segment/extract/verificacion."""
from __future__ import annotations

import re
import time
from dataclasses import asdict
from pathlib import Path
from typing import Optional, Union

from mto.verificacion import coherence
from mto.conocimiento import descriptores
from mto.reglas import fuentes
from mto.conocimiento import equivalencias
from mto.reglas import politicas
from mto.conocimiento import tables as T
from mto.verificacion import componente as verificacion
from mto.lectura.extract import Elem, cantidad_valida, extract
from mto.lectura.ingest import read_xlsx
from mto.model import ATRIBUTOS, FALTA, INCERTIDUMBRE, LLM, LLM_NO_DISPONIBLE, REVISION_MANUAL, Line, LLMUsage, PipelineConfig, RunResult, SegmentationResult, SourceRow, motivo
from mto.lectura.segment import segment as segmentar_determinista

__all__ = ["run", "PipelineConfig"]


def _componentes_llm(config: PipelineConfig):
    """(segmentador, localizador, cliente) LLM. Sin LLM disponible, un contador: misma salida que el modo
    determinista, pero registra las llamadas que se habrian hecho (estimacion de coste)."""
    from mto.llm import build_components, build_contador
    seg, res = (config.llm_segmenter, config.llm_fragment_resolver) if config.use_llm else (None, None)
    ad = config.llm_adapter if config.use_llm else None
    if seg is not None and res is not None:
        return seg, res, None
    comps = build_components(ad) if ad is not None and ad.is_available() else build_contador()
    return seg or comps.segmenter, res or comps.resolver, comps.client


_TOKEN_CHARS = frozenset("./\"'-=")   # caracteres que forman parte de un token (1/8", 8.8, M10-ZN)
_CONECTOR_RE = re.compile(T.CONECTOR)


def _limite_dentro_de_token_o_valor(fd: str, sr: SegmentationResult) -> bool:
    """E04.02.b: ningun limite de span (segmentos y span_final) cae dentro de un token o de un
    valor reconocido sobre la descripcion completa (norma, medida, calidad, acabado, material)."""
    limites = {p for s in sr.segments for p in s.span}
    if sr.span_final:
        limites |= set(sr.span_final)
    sc = T.scan(fd)
    valores = sc.norma + sc.medida + sc.calidad + sc.acabado + sc.material
    for p in limites:
        if 0 < p < len(fd):
            izq, der = fd[p - 1], fd[p]
            if (izq.isalnum() or izq in _TOKEN_CHARS) and (der.isalnum() or der in _TOKEN_CHARS):
                return True
        if any(v.start < p < v.end for v in valores):
            return True
    return False


def _cola_es_modificador(fd: str, sr: SegmentationResult) -> bool:
    """span_final cuenta como cubierto solo si cada clausula por comas es modificador de conjunto
    (calidad/acabado/material). El modificador va detras del ultimo elemento."""
    a, b = sr.span_final
    ult = sr.segments[-1]
    tiene_norma = bool(T.scan(fd[ult.span[0]:ult.span[1]]).norma)
    clausulas = [c for c in T.SEP_CLAUSULA_RE.split(fd[a:b]) if c.strip()]
    return bool(clausulas) and all(T.clausula_modificadora(c, tiene_norma) for c in clausulas)


def _texto_tecnico_fuera_de_trozos(fd: str, sr: SegmentationResult) -> bool:
    """E04.02.c: fuera de los spans solo puede haber conectores, puntuacion y espacios."""
    cubierto = [False] * len(fd)
    for s in sr.segments:
        for i in range(*s.span):
            cubierto[i] = True
    if sr.span_final and _cola_es_modificador(fd, sr):
        for i in range(*sr.span_final):
            cubierto[i] = True
    for m in _CONECTOR_RE.finditer(fd):
        for i in range(m.start(), m.end()):
            cubierto[i] = True
    return any(not cubierto[i] and fd[i].isalnum() for i in range(len(fd)))


def _verificar_segmentacion(row: SourceRow, sr: SegmentationResult) -> SegmentationResult:
    """La salida de un segmentador LLM son spans: deben ser subcadenas literales de la fila y el
    nombre se normaliza por tablas. Si algo no cuadra, la segmentacion no es confiable.
    Verificacion fail-safe: ningun limite dentro de un token o valor, y ningun texto tecnico fuera de los trozos."""
    desc = row.descripcion
    sq = lambda s: re.sub(r"\s+", "", T.fold(s))
    if not sr.confiable or not sr.segments:
        return SegmentationResult([], confiable=False, componente=LLM, razon=sr.razon or "LLM sin segmentos")
    prev_end = 0
    for s in sr.segments:
        a, b = s.span
        if not (prev_end <= a < b <= len(desc)) or sq(desc[a:b]) != sq(s.texto):
            return SegmentationResult([], confiable=False, componente=LLM, razon="span LLM no literal o solapado")
        prev_end = b
        ns = T.find_nombres(T.fold(s.nombre_raw or ""))
        pos = T.fold(desc[a:b]).find(T.fold(s.nombre_raw)) if s.nombre_raw else -1
        if len(ns) != 1 or pos < 0:
            return SegmentationResult([], confiable=False, componente=LLM, razon="nombre LLM no verificable")
        s.nombre, s.nombre_span = ns[0].valor, (a + pos, a + pos + len(s.nombre_raw))
    fd = T.fold(desc)
    fallos = []
    if _limite_dentro_de_token_o_valor(fd, sr):
        fallos.append("E04.02.b limite dentro de un token o valor")
    if _texto_tecnico_fuera_de_trozos(fd, sr):
        fallos.append("E04.02.c texto tecnico fuera de los trozos")
    if fallos:
        return SegmentationResult([], confiable=False, componente=LLM, razon="; ".join(fallos))
    sr.componente = LLM
    return sr


_REGLA_LLM = "E04.02.a"


def _marcar_llm(el: Elem, segmento_llm: bool) -> None:
    """Atributos LLM-derivados: todos los de un elemento segmentado por el LLM, y los fragmentos que
    el LLM localizo (regla E04.02.a). Traza componente LLM + flag extraido_llm_verificado."""
    for tr in el.attrs.values():
        if not (segmento_llm or _REGLA_LLM in tr.reglas):
            continue
        tr.componente = LLM
        if "extraido_llm_verificado" not in tr.flags:
            tr.flags.append("extraido_llm_verificado")


def _hipotesis_aplicadas(el: Elem) -> list[dict]:
    """Hipotesis de las que depende algun valor de la linea (un atributo sin valor no aplica ninguna).
    El material derivado de una calidad depende de la hipotesis que dio esa calidad."""
    pares = [(a, el.attrs[a].reglas) for a in ATRIBUTOS if a in el.attrs and el.attrs[a].normalizado is not None]
    material = el.attrs.get("material")
    if material is not None and "derivado" in material.flags and el.valor("calidad") is not None:
        pares.append(("material", el.attrs["calidad"].reglas))
    pares.append(("cantidad", el.cantidad_reglas))
    return politicas.aplicadas(pares)


def _linea(n: int, row: SourceRow, sr: SegmentationResult, el: Elem, config: PipelineConfig,
           hallazgos_set: tuple = (), motivos_set: tuple = ()) -> Line:
    """`hallazgos_set`: incoherencias de alcance SET del subset del componente (V02.05.a/S01.02).
    `motivos_set`: FALTA_DATO_MTO:set de la fila si su composicion es ambigua (S01.02); va a todas sus lineas."""
    _marcar_llm(el, sr.componente == LLM)
    ver = verificacion.verificar(el, el.motivos, hallazgos_set, motivos_set, coherencia=config.coherence,
                                 equivalencia=config.norm_validation)
    estado, motivos, hallazgos, res, desc = ver.estado, ver.motivos, ver.hallazgos, ver.equivalencia, ver.descriptores
    avisos_cod = [r.codigo for r in res.avisos] if res is not None else []
    reglas = []
    for a in ATRIBUTOS:
        for r in (el.attrs[a].reglas if a in el.attrs else []):
            if r not in reglas:
                reglas.append(r)
    decisiones_norma = res.reglas if res is not None else []
    cod_hallazgos = [c for h in hallazgos for c in (h.codigo, coherence.CAL_VAL.get(h.codigo)) if c]
    cod_hallazgos += [c for c in coherence.reglas_nombre_norma(el) if c not in cod_hallazgos]  # reglas de nombre/norma
    cod_hallazgos += [c for c in descriptores.reglas(desc) if c not in cod_hallazgos]
    if hallazgos_set:
        cod_hallazgos += list(coherence.REGLAS_SET)
    if motivos_set:
        cod_hallazgos.append("S01.02")
    cal = el.attrs.get("calidad")
    grupo = verificacion.grupo_calidad(el)
    reglas += [r for r in el.cantidad_reglas + cod_hallazgos + avisos_cod + decisiones_norma + el.set_reglas
               if r not in reglas]
    hyp = _hipotesis_aplicadas(el)   # las hipotesis aplicadas quedan en la traza junto a sus reglas
    reglas += [h["id"] for h in hyp]
    traza = {
        "fila_texto": row.texto,
        "segmento": {"texto": el.seg.texto, "span": list(el.seg.span), "componente": sr.componente},
        "atributos": {a: {**asdict(el.attrs[a]), "fuentes": fuentes.fuentes_de(el.attrs[a].reglas)}
                      for a in ATRIBUTOS if a in el.attrs},
        "cantidad": {"mto": el.cantidad_mto, "multiplicidad": el.multiplicidad, "final": el.cantidad,
                     "fragmento": el.seg.nombre_raw if el.en_set else None,
                     "fuentes": fuentes.fuentes_de(el.cantidad_reglas)},
        "reglas": reglas,
        "coherencias": [h._asdict() for h in hallazgos],
        "descriptores": descriptores.traza(desc, el.seg.texto, el.seg.span[0]),
        "equivalencia": res.to_traza() if res is not None else None,
        "decisiones": fuentes.decisiones(
            [(a, el.attrs[a].reglas + (decisiones_norma if a == "norma" else []))
             for a in ATRIBUTOS if a in el.attrs]
            + [("cantidad", el.cantidad_reglas), (None, cod_hallazgos + avisos_cod + el.set_reglas)]
            + [(a, [h["id"]]) for h in hyp for a in h["atributos"]]),
        "no_decidible": fuentes.no_decidible(motivos),
        "estado_acabado": el.estado_acabado,
        "subset": el.subset,   # subset de la fila al que pertenece el componente
    }
    if el.composicion_ambigua:
        traza["composicion_ambigua"] = el.composicion_ambigua
    if el.llm:
        traza["llm"] = el.llm   # E04.02: propuestas del LLM aceptadas, pendientes de confirmar o rechazadas
    if cal:
        traza["atributos"]["calidad"]["grupo_calidad"] = grupo
    v = el.valor
    return Line(linea_id=f"L{n:03d}", item_origen=row.item, nombre=el.nombre, material=v("material"),
                calidad=v("calidad"), medida=v("medida"), longitud=v("longitud"), norma=v("norma"),
                acabado=v("acabado"), cantidad=el.cantidad, estado=estado, motivos=motivos,
                flags=list(el.flags), validado_por_humano=False, traza=traza,
                norma_original=equivalencias.norma_original(el),
                avisos=ver.avisos,
                estado_acabado=el.estado_acabado, grupo_calidad=grupo, sistema=config.sistema,
                hipotesis_aplicadas=hyp, hipotesis_no_autorizadas=politicas.no_autorizadas(el.no_autorizadas))


def _linea_sin_segmentar(n: int, row: SourceRow, sr: SegmentationResult, sistema: int) -> Line:
    """Nunca en silencio: una fila que no se sabe segmentar sale como una linea a revision."""
    motivos = [motivo(INCERTIDUMBRE, "segmentacion", sr.razon)]
    cantidad = cantidad_valida(row.cantidad)
    reglas = ["S01.03"] + [c for c in ("E04.02.b", "E04.02.c") if c in sr.razon]
    if cantidad is None:
        motivos.append(motivo(FALTA, "cantidad", "I03.02.d: cantidad ausente o no valida en el MTO"))
        reglas.append("I03.02.d")
    return Line(linea_id=f"L{n:03d}", item_origen=row.item, nombre=None, material=None, calidad=None,
                medida=None, longitud=None, norma=None, acabado=None, cantidad=cantidad,
                estado=REVISION_MANUAL, motivos=motivos, flags=[],
                validado_por_humano=False,
                traza={"fila_texto": row.texto,
                       "segmento": {"texto": row.descripcion, "span": [0, len(row.descripcion)],
                                    "componente": sr.componente},
                       "atributos": {}, "reglas": reglas, "coherencias": [],
                       "equivalencia": None,
                       "decisiones": fuentes.decisiones([(None, reglas)]),
                       "no_decidible": fuentes.no_decidible(motivos), "estado_acabado": None},
                norma_original=None, avisos=[], sistema=sistema)


def process_row(row: SourceRow, config: PipelineConfig, n0: int, llm=(None, None)) -> list[Line]:
    seg_llm, resolver = llm
    sr = segmentar_determinista(row)
    if not sr.confiable and seg_llm is not None:
        cand = _verificar_segmentacion(row, seg_llm.segment(row))
        # sin backend LLM la fila sale exactamente como en modo solo determinista (misma razon)
        if cand.confiable or cand.razon != LLM_NO_DISPONIBLE:
            sr = cand
    if not sr.confiable:
        return [_linea_sin_segmentar(n0, row, sr, config.sistema)]
    els = extract(row, sr, config, resolver)
    # Los componentes de cada subset se validan tambien juntos (detecta, no corrige). La
    # fila con varios principales se divide en subsets; solo la composicion ambigua manda a todos a revision.
    n = len(els)
    del_set = (coherence.check_subsets([(el.nombre, el.valor("medida"), el.subset) for el in els])
               if config.coherence else [[]] * n)
    falta_set = ((motivo(FALTA, coherence.FALTA_SET, coherence.DETALLE_COMPOSICION_AMBIGUA),)
                 if config.coherence and any(el.composicion_ambigua for el in els) else ())
    return [_linea(n0 + i, row, sr, el, config, tuple(del_set[i]), falta_set) for i, el in enumerate(els)]


def run(source: Union[str, Path, list], config: Optional[PipelineConfig] = None) -> RunResult:
    config = config or PipelineConfig()
    politicas.validar_sistema(config.sistema)   # frontera del motor: 1|2|3
    t0 = time.perf_counter()
    rows = read_xlsx(source) if isinstance(source, (str, Path)) else list(source)
    seg, res, client = _componentes_llm(config)
    lines, per_row, filas_llm, filas_requieren = [], [], 0, 0
    necesita = lambda: client.usage.llamadas_segmentacion + client.usage.llamadas_fragmento if client is not None else 0
    for row in rows:
        t = time.perf_counter()
        antes, antes_n = (client.requests() if client is not None else 0), necesita()
        lines.extend(process_row(row, config, len(lines) + 1, (seg, res)))
        if client is not None and client.requests() > antes:
            filas_llm += 1
        filas_requieren += necesita() > antes_n
        per_row.append(round(time.perf_counter() - t, 6))
    usage = LLMUsage()
    if client is not None:
        usage = client.usage
        usage.rows_with_llm = filas_llm
        usage.filas_requieren_llm = filas_requieren
    return RunResult(lines=lines, usage=usage, rows=rows,
                     timings={"total_s": round(time.perf_counter() - t0, 6), "per_row_s": per_row})
