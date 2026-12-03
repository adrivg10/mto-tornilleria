"""Alcance de los modificadores en un set (E05): final de la frase, frases sin frontera, cuantificadores de conjunto y
acabado en set."""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Optional

from mto.conocimiento import tables as T
from mto.model import ACABADO_ALCANCE_AMBIGUO, AttrTrace, FALTA, FragmentResolver, INCERTIDUMBRE, SegmentationResult, SourceRow, motivo
from mto.lectura.extraccion.elemento import Elem, _distintos, _traza
from mto.lectura.extraccion.fragmentos import FRAGMENTO_NO_RECONOCIDO, _resolver_llm
from mto.lectura.extraccion.lectura import _scan_modificadores


E05_03_B = "E05.03.b"
_TODO_SINGULAR = ("TODO", "TODA")   # E05.01.d: no es un cuantificador de conjunto (solo todos/todas/all)


def _fragmentos_no_reconocidos(clausula: str) -> list:
    """Textos literales no reconocidos de una clausula del final de la frase. Si la clausula no trae
    ninguna calidad/acabado/material, toda ella es el fragmento ('with zinc', 'plain')."""
    literal = clausula.strip()
    if not literal:
        return []
    sc, calidades = _scan_modificadores(T.fold(clausula))
    if not (calidades or sc.acabado or sc.material):
        return [literal]
    # E05.01.d: 'todo zincado' es un acabado sin cuantificador de conjunto (E05.01.c), no un texto desconocido
    return [clausula[a:b] for a, b, tok in sc.resto if not (sc.acabado and tok in _TODO_SINGULAR)]


def _clausulas_no_reconocidas(els: list, destino: Elem, row: SourceRow, texto: str,
                              resolver: Optional[FragmentResolver]) -> None:
    """E05.03.b. El final de la frase se delimita por posicion, asi que puede traer clausulas que no
    son calidad/acabado/material. No se descartan ni se atribuyen a un componente: en un set TODOS los
    componentes van a revision con INCERTIDUMBRE_SISTEMA:fragmento no reconocido (<texto literal>). No se
    amplia la tabla de acabados del cliente para absorberlas. Como el fragmento puede ser un acabado
    ('electrozincado'), el acabado del componente que no trae uno propio queda sin decidir: no se afirma
    'sin acabado'. El resto de atributos sigue sus reglas (lo que falte sale como FALTA_DATO_MTO)."""
    for clausula in T.SEP_CLAUSULA_RE.split(texto):
        for fragmento in _fragmentos_no_reconocidos(clausula):
            if _resolver_llm(destino, row, fragmento, resolver):
                continue
            for el in els:
                el.add_motivo(motivo(INCERTIDUMBRE, FRAGMENTO_NO_RECONOCIDO, fragmento))
                el.sin_decidir.add("acabado")
                if E05_03_B not in el.set_reglas:
                    el.set_reglas.append(E05_03_B)


def _aplicar_final_de_frase(els: list, principal: Optional[int], row: SourceRow, sr: SegmentationResult,
                            resolver: Optional[FragmentResolver] = None) -> None:
    if not sr.span_final:
        return
    a, b = sr.span_final
    texto = row.descripcion[a:b]
    sc, _ = _scan_modificadores(T.fold(texto))   # la calidad del final la trata _calidad_final_en_set (E05.02)
    p = els[principal] if principal is not None else None
    ultimo = els[-1]
    _clausulas_no_reconocidas(els, p if p is not None else ultimo, row, texto, resolver)
    mats = _distintos(sc.material)
    if len(mats) == 1 and p is not None and p.valor("material") is None:  # no se hereda
        p.attrs["material"] = _traza(mats[0], texto.strip(" ,;"), ("I02.02.a",), ("final de frase",))


ALCANCE_NO_DECIDIBLE = "E05.03.a"
_RAZON_ALCANCE = "no se puede decidir si el modificador es del conjunto o del último elemento"


def _alcance_sin_frontera(els: list, principal: Optional[int], row: SourceRow) -> None:
    """Sin coma entre el ultimo elemento y una calidad/material ('BOLT M16x60 with NUT M16 8.8') el
    texto no dice si el modificador es de ese elemento o del conjunto (final de la frase ->
    principal, I02.02.a). No se adivina: el atributo queda sin determinar en los
    dos y ambos van a revision. Si el principal ya trae ese atributo, la lectura de conjunto no
    aplica y el modificador es del elemento al que esta pegado. El acabado no entra aqui: pegado a
    un elemento es de ese elemento (E05.01.a)."""
    if principal is None or principal == len(els) - 1:
        return
    p, ultimo = els[principal], els[-1]
    seg = ultimo.seg
    cabeza = T.SEP_CLAUSULA_RE.split(row.descripcion[seg.nombre_span[1]:seg.span[1]])[0]
    sc = T.scan(T.fold(cabeza))
    for attr in ("calidad", "material"):
        tr = ultimo.attrs.get(attr)
        pegado = tr is not None and any(m.valor == tr.normalizado for m in getattr(sc, attr))
        if not pegado or p.valor(attr) is not None or p.incierto(attr):
            continue
        for el in (p, ultimo):
            el.attrs[attr] = AttrTrace(tr.fragmento, tr.original, None, [ALCANCE_NO_DECIDIBLE], ["sin determinar"])
            el.add_motivo(motivo(INCERTIDUMBRE, attr, f"{_RAZON_ALCANCE}: '{tr.fragmento}'"))


E05_02 = "E05.02"                            # calidad al final de la frase de un set
E05_02_FLAG = "E05.02 alcance ambiguo"
E03_02_A_FLAG = "E03.02.a calidad de columna → principal"
E03_03_FLAG = "E03.03 sin calidad propia"
E05_01_D = "E05.01.d"
E05_01_C_FLAG = "E05.01.c alcance ambiguo"
I02_02_D_FLAG = "I02.02.d acabado de otro componente, no extrapolado"
_CUANTIFICADOR_RE = T.CUANTIFICADOR_CONJUNTO_RE
_CUANTIFICADOR_PREVIO_RE = re.compile(T.CUANTIFICADOR_CONJUNTO_RE.pattern + r"\s+$")


def _acabados_de_conjunto(row: SourceRow) -> tuple[list, SourceRow]:
    """E05.01.b: acabados escritos justo detras de un cuantificador explicito de conjunto
    ('todos zincados', 'all zinc plated'). -> ([(Match, fragmento literal)], fila con esos tramos en
    blanco, de la misma longitud) para que no se lean ademas como acabado del componente al que
    quedan pegados ni como fragmento no reconocido."""
    desc = row.descripcion
    t = T.fold(desc)
    hallados, buf = [], list(desc)
    for m in T.find_acabados(t):
        q = _CUANTIFICADOR_PREVIO_RE.search(t[:m.start])
        if q is None:
            continue
        hallados.append((m, desc[q.start():m.end]))
        buf[q.start():m.end] = " " * (m.end - q.start())
    return hallados, (replace(row, descripcion="".join(buf)) if hallados else row)


def _acabado_en_set(els: list, texto_final: str, guarda: bool, de_conjunto: list = ()) -> None:
    """N01.01.a. En un set el acabado se asigna solo cuando se conoce su alcance:
    E05.01.a pegado a un componente -> de ese componente (ya lo leyo _parse_elemento);
    E05.01.b con cuantificador explicito de conjunto -> de todos;
    V01.01.c la fila no menciona acabado -> en blanco (valido);
    E05.01.c acabado al final de la frase sin cuantificador -> alcance ambiguo: todo componente sin
           acabado propio queda sin determinar (None) con FALTA_DATO_MTO:acabado (alcance ambiguo en set);
    I02.02.d el acabado es de otro componente -> no se extrapola; este queda en blanco (valido).
    E05.01.d: sin 'todos' / 'todas' / 'all' el acabado del final es E05.01.c, tambien con adjetivo en
    plural (', zincados') o con 'todo' / 'toda' en singular (', todo zincado').

    Ablacion (PipelineConfig.alcance_acabado_set=False, guarda=False): extrapolacion ingenua. El acabado del
    final de la frase se aplica a todos los componentes sin acabado propio, sin motivo ni flag:
    el error silencioso que E05.01.c evita."""
    if len(els) < 2:
        return
    globales = _distintos([m for m, _ in de_conjunto])
    sueltos = _distintos(T.find_acabados(T.fold(texto_final)))
    pegados = [e.valor("acabado") for e in els if e.valor("acabado")]
    todo_singular = any(tok in _TODO_SINGULAR for _, _, tok in T.scan(T.fold(texto_final)).resto)
    if len(globales) > 1:
        for el in els:
            el.attrs["acabado"] = AttrTrace(None, None, None, ["E05.01.b"], ["sin determinar"])
            el.add_motivo(motivo(INCERTIDUMBRE, "acabado", "varios acabados para todo el conjunto: "
                                 + " / ".join(m.valor for m in globales)))
        return
    for el in els:
        propio = el.valor("acabado")
        if propio is not None:
            el.attrs["acabado"].reglas.append("E05.01.a")
            otros = [m.valor for m in sueltos + globales if m.valor != propio]
            if guarda and otros:
                el.add_motivo(motivo(INCERTIDUMBRE, "acabado", "'" + " / ".join(otros)
                                     + f"' al final de la frase y el elemento ya tiene {propio}"))
            continue
        if globales:
            if el.incierto("acabado"):
                continue
            g, frag = de_conjunto[0]
            el.attrs["acabado"] = _traza(g, frag, ("E05.01.b",), ("de todo el conjunto",))
            if guarda and any(m.valor != g.valor for m in sueltos):
                el.add_motivo(motivo(INCERTIDUMBRE, "acabado", "'" + " / ".join(m.valor for m in sueltos)
                                     + f"' al final de la frase y el conjunto indica {g.valor}"))
            continue
        if el.incierto("acabado") and not (guarda and sueltos):
            continue
        if sueltos and not guarda:
            if len(sueltos) == 1:
                el.attrs["acabado"] = _traza(sueltos[0], texto_final.strip(" ,;"), (),
                                             ("final de frase", "extrapolado sin guarda"))
            continue
        if sueltos:
            el.attrs["acabado"] = AttrTrace(None, None, None, ["E05.01.c"] + ([E05_01_D] if todo_singular else []),
                                            ["sin determinar"])
            el.estado_acabado = ACABADO_ALCANCE_AMBIGUO
            el.add_motivo(motivo(FALTA, "acabado", "alcance ambiguo en set"))
            el.add_flag(E05_01_C_FLAG)
        elif pegados:
            el.attrs["acabado"] = AttrTrace(None, None, "", ["N01.03:en blanco", "I02.02.d"])
            el.add_flag(I02_02_D_FLAG)
        else:
            el.attrs["acabado"] = AttrTrace(None, None, "", ["N01.03:en blanco", "V01.01.c"])
