"""Texto no interpretado: motivo del fragmento, respaldo del LLM (propuestas verificadas, confirmadas o rechazadas,
E04.02) y conciliacion de la medida propuesta con la del set."""
from __future__ import annotations

import re
from typing import Optional

from mto.reglas import politicas as P
from mto.conocimiento import tables as T
from mto.model import AttrTrace, FragmentResolver, INCERTIDUMBRE, LLM, SourceRow, motivo
from mto.lectura.extraccion.elemento import Elem, _FINDERS, _distintos, _traza


FRAGMENTO_NO_RECONOCIDO = "fragmento no reconocido"


_CON_UNIDAD_RE = re.compile(r"^\d+(?:[.,]\d+)?\s*(?:MM|\"|''|IN|INCH(?:ES)?)$")


def _atributo_probable(token: str) -> str:
    """Solo etiqueta el motivo: un numero con unidad de longitud ('12MM') es una medida; otro fragmento con
    digitos puede ser una calidad no marcada (N03.01.a: no se extrae); uno alfabetico, un acabado/material."""
    if _CON_UNIDAD_RE.match(token.strip()):
        return "medida"
    return "calidad" if any(c.isdigit() for c in token) else "acabado"


def _sin_espacios(s: str) -> str:
    return re.sub(r"\s+", "", T.fold(s))


_NUMEROS_RE = re.compile(r"\d+(?:[./]\d+)?")


def _valor_catalogo(attr: str, valor: str) -> Optional[str]:
    """Valor normalizado si `valor` es una entrada valida del catalogo del atributo (lista cerrada); si no, None."""
    v = T.fold(valor or "").strip()
    if not v:
        return None
    if attr == "medida":
        ms = [m for m in T.find_medidas(v) if m.start == 0 and m.end == len(v) and m.valor and m.extra.get("long") is None]
    elif attr == "calidad":
        return v if v in T.GRUPOS or v in T.GRADOS_ASTM else None
    elif attr == "acabado":
        return v if v in {a for _p, a in T.ACABADOS} else None
    elif attr == "material":
        return v if v in {m for _p, m, _r in T.MATERIALES} else None
    else:
        ms = [m for m in T.find_normas(v) if m.start == 0 and m.end == len(v)]
    return ms[0].valor if len(ms) == 1 else None


def _verificar_propuesta(el: Elem, token: str, h) -> tuple[Optional[str], str]:
    """E04.02.a (propuesta): el LLM traduce el fragmento no interpretado a un valor del catalogo. El motor comprueba
    lo que puede comprobar de forma determinista; nunca la da por buena: queda para que la persona la confirme.
    -> (valor normalizado, '') o (None, razon del rechazo)."""
    if not h.valor:
        return None, "sin valor normalizado"
    if el.valor(h.attr) is not None:
        return None, f"el componente ya tiene {h.attr}"
    a, b = _sin_espacios(h.texto), _sin_espacios(token)
    if not (b in a or a in b):
        return None, "el texto propuesto no corresponde al fragmento"
    valor = _valor_catalogo(h.attr, h.valor)
    if valor is None:
        return None, f"«{h.valor}» no es un valor del catálogo de {h.attr}"
    if not set(_NUMEROS_RE.findall(T.fold(valor))) <= set(_NUMEROS_RE.findall(T.fold(h.texto))):
        return None, f"los números de «{valor}» no están en «{h.texto}»"
    return valor, ""


def _traduccion(h, finder) -> Optional[str]:
    """Valor normalizado de la propuesta: el texto literal por tablas o, si no, el valor del catalogo que propone el
    LLM con los mismos numeros que el texto. None si no hay traduccion verificable."""
    ms = _distintos(finder(T.fold(h.texto)))
    if len(ms) == 1:
        return ms[0].valor
    valor = _valor_catalogo(h.attr, h.valor) if h.valor else None
    if valor and set(_NUMEROS_RE.findall(T.fold(valor))) <= set(_NUMEROS_RE.findall(T.fold(h.texto))):
        return valor
    return None


def _resolver_llm(el: Elem, row: SourceRow, token: str, resolver: Optional[FragmentResolver]) -> bool:
    """True si el LLM localiza el fragmento y la propuesta se verifica (subcadena literal + tablas). Si el texto no
    se normaliza por tablas pero el LLM lo traduce a un valor del catalogo que pasa las comprobaciones, queda como
    propuesta para la persona (la linea sigue en revision). Todo resultado queda en la traza (el.llm)."""
    if resolver is None:
        return False
    resuelto = False
    hints = resolver.resolve(row.texto, token, componente=el.seg.texto)
    if hints is None:   # LLM no disponible: misma salida que el modo determinista
        return False
    if not hints:
        el.llm.append({"fragmento": token, "atributo": None, "texto": None, "valor": None,
                       "resultado": "sin_propuesta", "razon": "el LLM no propuso ninguna interpretación"})
    for h in hints:
        reg = {"fragmento": token, "atributo": h.attr, "texto": h.texto, "valor": getattr(h, "valor", None)}
        finder = _FINDERS.get(h.attr)
        # la propuesta debe ser subcadena literal de la fila y normalizarse por tablas
        if finder is None or not h.texto or _sin_espacios(h.texto) not in _sin_espacios(row.texto):
            el.llm.append({**reg, "resultado": "rechazada", "razon": "el texto propuesto no está literal en la fila"})
            continue
        a, b = _sin_espacios(h.texto), _sin_espacios(token)
        if not (b in a or a in b):
            # el texto senalado esta en la fila pero no es el fragmento: no lo explica (no se da por resuelto)
            el.llm.append({**reg, "resultado": "rechazada", "razon": "el texto propuesto no corresponde al fragmento"})
            continue
        if el.valor(h.attr) is not None:
            # El fragmento repite un valor que el motor ya tiene (p. ej. 'zincato' junto a 'zincado'): si la traduccion
            # del LLM coincide con el, el fragmento queda explicado y no se envia a revision por el.
            if _traduccion(h, finder) == el.valor(h.attr):
                # se confirma (o queda como recomendacion, segun el sistema) en la conciliacion de extract()
                el.llm.append({**reg, "valor": el.valor(h.attr), "resultado": "propuesta"})
            else:
                propuesto = _traduccion(h, finder)
                el.llm.append({**reg, "resultado": "rechazada", "razon": f"el componente ya tiene {h.attr} {el.valor(h.attr)}"
                               + (f" y la propuesta es {propuesto}" if propuesto else "")})
            continue
        ms = _distintos(finder(T.fold(h.texto)))
        if len(ms) == 1:
            resuelto = True
            el.attrs[h.attr] = _traza(ms[0], h.texto, ("E04.02.a",), componente=LLM)
            el.llm.append({**reg, "valor": ms[0].valor, "resultado": "aceptada"})
            continue
        valor, razon = _verificar_propuesta(el, token, h)
        if valor is None:
            el.llm.append({**reg, "resultado": "rechazada",
                           "razon": f"«{h.texto}» no se reconoce como {h.attr}" + (f"; {razon}" if razon else "")})
        else:
            el.llm.append({**reg, "valor": valor, "resultado": "propuesta"})
    return resuelto


def _resolver_resto(el: Elem, row: SourceRow, token: str, resolver: Optional[FragmentResolver]) -> None:
    previas = len(el.llm)
    if _resolver_llm(el, row, token, resolver):
        return
    attr = _atributo_probable(token)
    if el.valor(attr) is not None:
        # El atributo probable ya tiene valor (p. ej. calidad A4-80 escrita): el fragmento no es ese atributo y el
        # motivo no debe señalarlo. Queda como fragmento no reconocido, con su texto literal.
        m = motivo(INCERTIDUMBRE, FRAGMENTO_NO_RECONOCIDO, token)
    else:
        # Hay un valor pero no se sabe si es una calidad -> no se extrae; el texto queda en el motivo
        detalle = f"valor no identificable: {token}" if attr in ("calidad", "medida") else f"fragmento no reconocido: '{token}'"
        m = motivo(INCERTIDUMBRE, attr, detalle)
    el.add_motivo(m)
    for reg in el.llm[previas:]:   # la propuesta pendiente sabe que motivo retira si el motor la confirma despues
        if reg["resultado"] == "propuesta":
            reg["motivo"] = m


def _confirmar_propuesta(el: Elem, reg: dict, valor_motor: str, origen: str) -> None:
    """La propuesta pendiente coincide con lo que el motor resuelve por sus reglas: el fragmento queda explicado."""
    if reg.get("motivo") in el.motivos:
        el.motivos.remove(reg.pop("motivo"))
    reg["resultado"], reg["razon"] = "confirmada", f"coincide con {origen} ({reg['atributo']} {valor_motor})"


def _conciliar_medida_llm(els: list, comp: "Composicion", sistema: int) -> None:
    """E04.02 + I02.01.a: la medida que el LLM lee en el fragmento ('12mm' -> M12) coincide con la unica medida del
    subset. El valor lo da el motor (medida del set) y el fragmento lo confirma: en los Sistemas 2 y 3 se asigna sin
    revision; en el Sistema 1 la linea va a revision y la propuesta queda como recomendacion."""
    for sub in comp.subsets:
        miembros = [els[i] for i in sub]
        distintas = {e.valor("medida") for e in miembros if e.valor("medida")}
        if len(distintas) != 1 or any(c.startswith("medida:") for e in miembros for c in e.conflictos):
            continue
        (medida,) = distintas
        src = next(e for e in miembros if e.valor("medida")).attrs["medida"]
        for e in miembros:
            if e.valor("medida") is not None:
                continue
            props = [r for r in e.llm if r["resultado"] == "propuesta" and r["atributo"] == "medida"]
            otras_dudas = [m for m in e.motivos if m.startswith(f"{INCERTIDUMBRE}:medida")
                           and m not in {r.get("motivo") for r in props}]
            if props and any(r["valor"] != medida for r in props):
                for r in props:
                    r["razon"] = f"distinta de la medida del set ({medida})"
                continue
            if not props or otras_dudas:
                continue
            if sistema not in P.SISTEMAS_CONFIRMACION_LLM:
                for r in props:
                    r["razon"] = f"coincide con la medida del set; en el Sistema {sistema} la confirma una persona"
                continue
            for r in props:
                _confirmar_propuesta(e, r, medida, "la medida del set")
            e.attrs["medida"] = AttrTrace(props[0]["texto"], props[0]["texto"], medida,
                                          list(src.reglas) + ["I02.01.a", "E04.02.a"], ["confirmado por el LLM"], LLM)
