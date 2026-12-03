"""Composicion del set (S01.02): subsets por principal y extrapolacion de la medida (I02.01)."""
from __future__ import annotations

from typing import NamedTuple, Optional

from mto.model import AttrTrace, FALTA, PRINCIPALES, SourceRow, motivo
from mto.lectura.extraccion.columnas import _leer_columna
from mto.lectura.extraccion.elemento import Elem


MEDIDA_EXTRAPOLADA = "I02.01.b"


def _extrapolar_medida(els: list, activa: bool = True) -> None:
    """I02.01.a: la medida es el unico atributo extrapolable, y solo si el set trae una unica medida
    y ninguna contradiccion (varios valores en un componente, o descripcion contra columna MEDIDA).
    Con varias medidas distintas o con contradiccion, el componente que no trae la suya no la
    recibe de nadie y va a revision. `activa=False` es la ablacion: no se extrapola nunca."""
    if len(els) < 2:
        return
    distintas = list(dict.fromkeys(e.valor("medida") for e in els if e.valor("medida")))
    contradiccion = any(e.incierto("medida") or any(c.startswith("medida:") for c in e.conflictos) for e in els)
    sin_medida = [e for e in els if e.valor("medida") is None and not e.incierto("medida")]
    if len(distintas) == 1 and not contradiccion:
        if not activa:
            return
        src = next(e for e in els if e.valor("medida")).attrs["medida"]
        for e in sin_medida:
            e.attrs["medida"] = AttrTrace(src.fragmento, src.original, src.normalizado,
                                          list(src.reglas) + ["I02.01.a", MEDIDA_EXTRAPOLADA], ["extrapolada"])
            e.add_flag("I02.01.b medida extrapolada")
    elif distintas:
        causa = ("varias medidas distintas en el set: " + " / ".join(distintas) if len(distintas) > 1
                 else "medida contradictoria en el set")
        for e in sin_medida:
            e.add_motivo(motivo(FALTA, "medida", causa + "; no se extrapola"))


class Composicion(NamedTuple):
    """S01.02: reparto de los componentes de una fila en subsets (indices de `els`, en orden)."""
    subsets: list
    reparto: Optional[str] = None   # causa (a)/(b): no se sabe de que principal es un secundario; None si es claro
    columna: Optional[str] = None   # causa (c): un unico grupo en la columna MATERIAL y varios principales

    @property
    def ambigua(self) -> Optional[str]:
        return self.reparto or self.columna


def _valores_propios(el: Elem) -> bool:
    return el.valor("norma") is not None or el.valor("calidad") is not None


def _grupos_de_material(col: str) -> list:
    """Grupos con valor de la columna MATERIAL (los mismos que reparte _aplicar_columna)."""
    return [g for g in _leer_columna(col)[1] if g.tiene_atributos() or g.sc.resto] if col else []


def composicion(els: list, material_col: str = "") -> Composicion:
    """S01.02. Con menos de dos principales la fila es un unico subset. Con dos o mas, cada
    principal abre un subset con los secundarios que le siguen en la descripcion, hasta el siguiente principal.
    La composicion es ambigua cuando:
    (a) un secundario no se puede atribuir a un unico principal: va antes del primer principal, o va detras del
        ultimo principal y de valores (norma/calidad) que un principal anterior no escribe (los valores y el
        secundario quedan al final, despues de todos los principales: son de todos o del ultimo);
    (b) un secundario sin medida propia sigue a un principal cuyo principal anterior no lleva secundarios: su
        medida y su multiplicidad solo se podrian extrapolar o repartir eligiendo entre principales;
    (c) la columna MATERIAL trae un unico atributo o grupo: no se sabe de que principal es, aunque alguno
        escriba su propio valor. Varios grupos que se reparten por norma (E03.02.c) no son ambiguos.
    Se llama con los componentes recien leidos de su trozo (antes de final de frase, columnas y extrapolacion):
    un valor compartido al final de la frase no hace ambigua la composicion (E05.02, E05.01.c)."""
    principales = [i for i, e in enumerate(els) if e.nombre in PRINCIPALES]
    if len(principales) < 2:
        return Composicion([list(range(len(els)))])
    subsets = [[i for i in range(len(els)) if (ini <= i or k == 0) and (fin is None or i < fin)]
               for k, (ini, fin) in enumerate(zip(principales, principales[1:] + [None]))]
    causa = None
    if principales[0] > 0:
        causa = "secundario antes del primer principal"
    elif (len(subsets[-1]) > 1 and _valores_propios(els[principales[-1]])
          and any(not _valores_propios(els[p]) for p in principales[:-1])):
        causa = "secundarios y valores al final, después de todos los principales"
    else:
        for previo, sub in zip(subsets, subsets[1:]):
            if len(previo) == 1 and any(els[i].valor("medida") is None for i in sub[1:]):
                causa = "secundario sin medida detrás de varios principales"
                break
    columna = ("un único valor en la columna MATERIAL para varios principales"
               if len(_grupos_de_material(material_col)) == 1 else None)
    return Composicion(subsets, causa, columna)


def _marcar_subsets(els: list, row: SourceRow) -> Composicion:
    comp = composicion(els, row.material_col)
    for k, sub in enumerate(comp.subsets):
        for i in sub:
            els[i].subset, els[i].composicion_ambigua = k, comp.ambigua
    return comp


def _medida_por_subset(els: list, comp: Composicion, activa: bool) -> None:
    """S01.02: la medida se extrapola (I02.01.a) dentro de cada subset, nunca entre subsets. Si el reparto
    de secundarios es ambiguo (a/b) no se extrapola: no se sabe de que principal es cada secundario."""
    if comp.reparto is None:
        for sub in comp.subsets:
            _extrapolar_medida([els[i] for i in sub], activa)
        return
    for e in els:
        if e.valor("medida") is None and not e.incierto("medida"):
            e.add_motivo(motivo(FALTA, "medida", "composición del set ambigua; no se extrapola"))
