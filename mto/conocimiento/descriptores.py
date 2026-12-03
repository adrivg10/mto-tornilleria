"""Descriptores geometricos como evidencia (E01.04.a..E01.04.b). Modulo puro: no corrige nada.

Los descriptores que acompañan al nombre (Allen, hexagonal, autoblocante, rosca completa/parcial) no
cambian el NOMBRE, pero se conservan y se contrastan con la geometria que define la norma escrita.
Contradiccion demostrada -> INC_DESCRIPTOR_NORMA; sin entrada en la base -> no verificado.
Todos los textos llegan ya en fold (mayusculas sin acentos, misma longitud que el original).
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from mto import datos as K

ALLEN, HEX = "ALLEN", "HEX"
AUTOBLOCANTE = "AUTOBLOCANTE"
ROSCA_COMPLETA, ROSCA_PARCIAL = "ROSCA_COMPLETA", "ROSCA_PARCIAL"

ACCIONAMIENTO, BLOQUEO, ROSCA = "accionamiento", "bloqueo", "rosca"
COMPATIBLE, INCOMPATIBLE, NO_VERIFICADO = "COMPATIBLE", "INCOMPATIBLE", "NO_VERIFICADO"
CODIGO = "INC_DESCRIPTOR_NORMA"

_B = K.DESCRIPTORES
# descriptor -> (faceta, valor que afirma)
FACETA = {d: (e["faceta"], e["afirma"]) for d, e in _B["descriptores"].items()}
# Texto visible de cada geometria (motivos y traza).
GEOMETRIA = {(g["faceta"], g["valor"]): g["texto"] for g in _B["geometrias"]}
ETIQUETA = {d: e["etiqueta"] for d, e in _B["descriptores"].items()}
# (frase en fold, descriptor, compuesta). Las frases compuestas se reconocen antes que sus palabras sueltas y consumen
# su tramo: 'HEX SOCKET' es ALLEN y nunca HEX.
_FRASES = tuple((f["patron"], f["descriptor"], f["compuesta"]) for f in _B["frases"])
_FRASES_RE = tuple((re.compile(rf"(?<![A-Z0-9]){p}(?![A-Z0-9])"), d, c) for p, d, c in _FRASES)
# Para el prefijo de un elemento (tables.PREFIJO_ELEMENTO_RE): frases cuyas palabras no son, sueltas, vocabulario.
FRASES_PREFIJO = tuple(p for p, _d, compuesta in _FRASES if compuesta)
# Palabras que solo se ignoran dentro de una frase reconocida; el resto ya es vocabulario sin atributo.
PALABRAS_SUELTAS = tuple(_B["palabras_sueltas"])


class Descriptor(NamedTuple):
    texto: str          # en fold
    descriptor: str     # ALLEN | HEX | AUTOBLOCANTE | ROSCA_COMPLETA | ROSCA_PARCIAL
    faceta: str
    start: int
    end: int
    compuesta: bool     # frase compuesta


def reconocer(texto: str) -> list[Descriptor]:
    """Descriptores de un texto en fold, en orden de aparicion. Spans relativos al texto."""
    ocupado = [False] * len(texto)
    out = []
    for rx, desc, compuesta in _FRASES_RE:
        for m in rx.finditer(texto):
            if any(ocupado[m.start():m.end()]):
                continue
            ocupado[m.start():m.end()] = [True] * (m.end() - m.start())
            out.append(Descriptor(m.group(0), desc, FACETA[desc][0], m.start(), m.end(), compuesta))
    return sorted(out, key=lambda d: d.start)


class Geometria(NamedTuple):
    facetas: dict       # faceta -> valor que la norma fija. Solo las que la norma define.
    cita: str           # designacion + titulo de la norma que define la geometria


# Norma -> geometria, solo con cita (designacion + titulo de la norma). Una norma de material (ASTM A193/A194/F436) no
# define cabeza ni rosca: no tiene entrada -> no verificado.
BASE = {n: Geometria(dict(g["facetas"]), g["cita"]) for n, g in _B["normas"].items()}


class Verificacion(NamedTuple):
    descriptor: Descriptor
    resultado: str              # COMPATIBLE | INCOMPATIBLE | NO_VERIFICADO
    norma: Optional[str]        # norma que decide el resultado (None si no verificado)
    cita: Optional[str]

    @property
    def detalle(self) -> str:
        geo = GEOMETRIA[(self.descriptor.faceta, BASE[self.norma].facetas[self.descriptor.faceta])]
        return f"{ETIQUETA[self.descriptor.descriptor]} no compatible con {self.norma}: {geo}"

    @property
    def reglas(self) -> list[str]:
        """Ids de regla para la traza: E01.04.a siempre; E01.04.b frase compuesta; V02.04.c comparacion citada;
        V02.04.a incompatible; V02.04.b no verificado."""
        out = ["E01.04.a"] + (["E01.04.b"] if self.descriptor.compuesta else [])
        if self.resultado == NO_VERIFICADO:
            return out + ["V02.04.b"]
        return out + ["V02.04.c"] + (["V02.04.a"] if self.resultado == INCOMPATIBLE else [])


def _normas_escritas(norma) -> list[str]:
    """Normas escritas en el MTO, como en la validacion nombre <-> norma: la original y, si difiere, la normalizada. Una norma que
    solo ha inferido el motor (sin original) no se comprueba."""
    if norma is None or norma.original is None:
        return []
    return list(dict.fromkeys([norma.original, norma.normalizado]))


def verificar(texto: str, norma) -> list[Verificacion]:
    """texto: segmento del elemento en fold. norma: AttrTrace de la norma (o None). Una Verificacion por
    descriptor. Desconocido no es incompatible (V02.04.b)."""
    normas = _normas_escritas(norma)
    out = []
    for d in reconocer(texto):
        afirma = FACETA[d.descriptor][1]
        fijan = [n for n in normas if n in BASE and d.faceta in BASE[n].facetas]
        contra = [n for n in fijan if BASE[n].facetas[d.faceta] != afirma]
        if contra:
            out.append(Verificacion(d, INCOMPATIBLE, contra[0], BASE[contra[0]].cita))
        elif fijan:
            out.append(Verificacion(d, COMPATIBLE, fijan[0], BASE[fijan[0]].cita))
        else:
            out.append(Verificacion(d, NO_VERIFICADO, None, None))
    return out


def incompatibles(verificaciones: list[Verificacion]) -> list[Verificacion]:
    """Una incompatibilidad por descriptor (sin duplicar el mismo descriptor repetido en el texto)."""
    vistos, out = set(), []
    for v in verificaciones:
        if v.resultado == INCOMPATIBLE and v.descriptor.descriptor not in vistos:
            vistos.add(v.descriptor.descriptor)
            out.append(v)
    return out


def traza(verificaciones: list[Verificacion], segmento: str, desplazamiento: int = 0) -> list[dict]:
    """traza["descriptores"]. texto = tal como lo escribe el MTO (segmento sin fold); span absoluto en la
    descripcion (desplazamiento = inicio del segmento)."""
    return [{"texto": segmento[v.descriptor.start:v.descriptor.end], "descriptor": v.descriptor.descriptor, "faceta": v.descriptor.faceta,
             "span": [desplazamiento + v.descriptor.start, desplazamiento + v.descriptor.end],
             "resultado": v.resultado, "norma": v.norma, "cita": v.cita} for v in verificaciones]


def reglas(verificaciones: list[Verificacion]) -> list[str]:
    return list(dict.fromkeys(r for v in verificaciones for r in v.reglas))
