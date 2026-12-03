"""Verificacion de un componente: deduccion del material, validacion de equivalencias, coherencias y estado.

La usan el procesamiento del MTO (mto/pipeline.py) y la re-verificacion tras una edicion humana (app/runs.py): las
mismas reglas en los dos caminos, sin copias de la logica."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from mto.verificacion import coherence
from mto.conocimiento import equivalencias
from mto.conocimiento import tables as T
from mto.verificacion.decide import decide
from mto.model import INCOHERENCIA, AttrTrace, motivo


def deducir_material(el, equivalencia: bool, coherencia: bool = True,
                     conflictos=None) -> tuple[Optional[tuple[str, str]], list[str]]:
    """I01.02 / I01.06 -> ((material, regla) o None, bloqueos). Con la calidad incoherente no se deduce nada de ella
    (bloqueos no vacio); el material que fija la propia norma se mantiene. `conflictos`: los de descripcion-columna,
    cuando el componente se reconstruye desde una linea guardada."""
    bloqueos = coherence.calidad_incoherente(el, equivalencia=equivalencia, conflictos=conflictos) if coherencia else []
    if bloqueos:
        return T.material_sin_calidad(bloqueos, el.valor("norma")), bloqueos
    return T.derivar_material(el.nombre, el.valor("calidad"), el.valor("norma")), []


def traza_material(deduccion: tuple[str, str]) -> AttrTrace:
    valor, regla = deduccion
    return AttrTrace(None, None, valor, [regla], ["derivado"])


def grupo_calidad(el) -> Optional[str]:
    """N03.02.a / N03.02.b: grupo del cliente de la calidad original, o GR si se extrajo por su marca fuera de la tabla."""
    cal = el.attrs.get("calidad")
    if cal is None or cal.normalizado is None:
        return None
    return T.GRUPO_EXTERNO if T.CAL_EXTERNA in cal.reglas else T.GRUPOS.get(cal.normalizado)


@dataclass
class Verificacion:
    estado: str
    motivos: list
    hallazgos: list
    equivalencia: Optional[equivalencias.ResultadoEquivalencia]
    descriptores: list

    @property
    def avisos(self) -> list:
        return equivalencias.avisos_linea(self.equivalencia) if self.equivalencia is not None else []


def verificar(el, motivos: list, hallazgos_set=(), motivos_set=(), coherencia: bool = True,
              equivalencia: bool = True) -> Verificacion:
    """Validacion de equivalencias (V03), coherencias del componente (V02) y de su set, y estado (D01).
    `motivos`: los de la extraccion; `hallazgos_set`: incoherencias de alcance de set del subset del componente;
    `motivos_set`: FALTA_DATO_MTO:set de la fila si su composicion es ambigua. La validacion de equivalencias depende de
    las coherencias: sin coherencias no se valida."""
    equivalencia_on = coherencia and equivalencia
    res = equivalencias.validar(el) if equivalencia_on else None
    hallazgos = coherence.check(el, equivalencia=equivalencia_on) if coherencia else []
    if res is not None:
        hallazgos += [coherence.Hallazgo(r.codigo, r.detalle, r.evidencia) for r in res.bloqueos]
    hallazgos += list(hallazgos_set)
    todos = list(motivos) + [motivo(INCOHERENCIA, h.codigo, h.detalle) for h in hallazgos] + list(motivos_set)
    estado, todos = decide(el.attrs, el.cantidad, todos)
    desc = coherence.descriptores(el) if coherencia else []
    return Verificacion(estado, todos, hallazgos, res, desc)
