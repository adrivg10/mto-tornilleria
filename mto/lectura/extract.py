"""Extraccion de componentes: fila del MTO + segmentacion -> list[Elem]. Funciones puras.

Orquesta los pasos, cada uno en su modulo de mto/lectura/extraccion/: lectura del trozo de cada componente, texto no
interpretado y respaldo del LLM, alcance de los modificadores en un set, columnas del MTO, composicion del set y
cierre de cada componente (longitud, nombre, norma, calidad, material, acabado y cantidad)."""
from __future__ import annotations

from typing import Optional

from mto.reglas import politicas as P
from mto.lectura.extraccion.alcance import _acabado_en_set, _acabados_de_conjunto, _alcance_sin_frontera, _aplicar_final_de_frase
from mto.lectura.extraccion.columnas import _aplicar_columnas, _calidad_final_en_set, _marcar_sin_calidad_propia
from mto.lectura.extraccion.completar import Longitud, _finalizar, cantidad_de_set, cantidad_valida, fracciones_separadas, resolver_longitud
from mto.lectura.extraccion.composicion import Composicion, _marcar_subsets, _medida_por_subset, composicion
from mto.lectura.extraccion.elemento import Elem
from mto.lectura.extraccion.fragmentos import FRAGMENTO_NO_RECONOCIDO, _conciliar_medida_llm, _confirmar_propuesta
from mto.lectura.extraccion.lectura import _parse_elemento
from mto.model import PRINCIPALES, FragmentResolver, PipelineConfig, SegmentationResult, SourceRow

__all__ = ["extract", "Elem", "cantidad_valida", "composicion", "Composicion", "resolver_longitud", "Longitud",
           "FRAGMENTO_NO_RECONOCIDO"]


def extract(row: SourceRow, sr: SegmentationResult, config: PipelineConfig,
            resolver: Optional[FragmentResolver] = None) -> list[Elem]:
    en_set = len(sr.segments) > 1
    de_conjunto, row = _acabados_de_conjunto(row) if en_set else ([], row)
    els = [_parse_elemento(row, seg, resolver) for seg in sr.segments]
    for el in els:   # S01.01.b (no se completa por convencion) rige tambien en la fila de un solo elemento
        el.en_set = en_set
        el.set_reglas = ["S01.01.a", "D03.02.a", "S01.01.b", "D01.01.b", "D03.02.b"] if en_set else ["S01.01.b"]
    # principal para el alcance de atributos (material final, columnas E03.02.a/E03.02.b): tornillo/esparrago/varilla; en
    # una fila de un solo elemento, ese elemento.
    principal = next((i for i, e in enumerate(els) if e.nombre in PRINCIPALES), 0 if len(els) == 1 else None)
    comp = _marcar_subsets(els, row)   # sobre lo que cada componente escribe en su trozo
    _aplicar_final_de_frase(els, principal, row, sr, resolver)
    _alcance_sin_frontera(els, principal, row)
    _aplicar_columnas(els, principal, row, config.sistema)
    fracciones_separadas(els, config.sistema)   # antes de extrapolar: una medida no autorizada no se reparte
    _calidad_final_en_set(els, principal, row, sr)
    _acabado_en_set(els, row.descripcion[slice(*sr.span_final)] if sr.span_final else "", config.alcance_acabado_set, de_conjunto)
    if comp.reparto is None:
        _conciliar_medida_llm(els, comp, config.sistema)
    _medida_por_subset(els, comp, config.medida_extrapolation)
    for el in els:
        _finalizar(el, row, config)
        for reg in el.llm:   # el fragmento repite el valor del motor (p. ej. 'zincato' con 'zincado' ya extraido)
            if reg["resultado"] != "propuesta" or "motivo" not in reg or el.valor(reg["atributo"]) != reg["valor"]:
                continue
            if config.sistema in P.SISTEMAS_CONFIRMACION_LLM:
                _confirmar_propuesta(el, reg, reg["valor"], "el valor del motor")
            else:
                reg["razon"] = f"coincide con el valor del motor; en el Sistema {config.sistema} lo confirma una persona"
    cantidad_de_set(els, row)
    _marcar_sin_calidad_propia(els, principal)
    return els
