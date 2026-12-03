"""Componente en extraccion (Elem) y utilidades comunes para asignar valores reconocidos con su traza."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from mto.reglas import politicas as P
from mto.conocimiento import tables as T
from mto.model import AttrTrace, DETERMINISTA, FALTA, INCERTIDUMBRE, Segment, motivo


@dataclass
class Elem:
    seg: Segment
    nombre: Optional[str]
    attrs: dict = field(default_factory=dict)       # attr -> AttrTrace
    motivos: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    cantidad: Optional[int] = None
    cantidad_reglas: list = field(default_factory=list)
    cantidad_mto: Optional[int] = None              # CANT. de la fila del MTO (traza de la cantidad)
    multiplicidad: Optional[int] = None             # unidades del componente por set (None: no determinada)
    conflictos: list = field(default_factory=list)  # descripcion vs columnas (lo evalua coherence)
    long_raw: Optional[tuple] = None                # (numero, unidad|None, fragmento)
    estado_acabado: Optional[str] = None            # EXPLICITO | NO_ESPECIFICADO | ALCANCE_AMBIGUO
    en_set: bool = False                            # la fila describe mas de un componente
    set_reglas: list = field(default_factory=list)  # reglas de descomposicion aplicadas
    sin_decidir: set = field(default_factory=set)   # atributos que un fragmento no reconocido deja sin decidir (E05.03.b)
    calidad_columna: Optional[str] = None           # calidad que la columna asigna o confirma a este componente
    subset: int = 0                                 # subset de la fila (un principal y sus secundarios)
    composicion_ambigua: Optional[str] = None       # causa, si la composicion de la fila es ambigua
    no_autorizadas: list = field(default_factory=list)  # (id de hipotesis, atributo) que el sistema bloquea
    llm: list = field(default_factory=list)  # E04.02: resultado de cada propuesta del LLM (aceptada/propuesta/rechazada)

    def valor(self, attr: str) -> Optional[str]:
        a = self.attrs.get(attr)
        return a.normalizado if a else None

    def incierto(self, attr: str) -> bool:
        return attr in self.sin_decidir or any(m.startswith(f"{INCERTIDUMBRE}:{attr}") for m in self.motivos)

    def add_motivo(self, m: str) -> None:
        if m not in self.motivos:
            self.motivos.append(m)

    def add_flag(self, f: str) -> None:
        if f not in self.flags:
            self.flags.append(f)

    def bloquear(self, h: P.Hipotesis, attr: str, sistema: int, que: str) -> None:
        """El sistema no autoriza la hipotesis que daria `attr`. No se asigna nada: el atributo queda sin
        valor y la linea va a revision con FALTA_DATO_MTO:<attr> nombrando la hipotesis."""
        if (h.id, attr) not in self.no_autorizadas:
            self.no_autorizadas.append((h.id, attr))
        self.add_motivo(motivo(FALTA, attr, P.detalle_no_autorizada(h, sistema, que)))


_FINDERS = {"norma": T.find_normas, "calidad": lambda t: _validas(T.find_calidades(t)), "acabado": T.find_acabados,
            "material": T.find_materiales, "medida": lambda t: [m for m in T.find_medidas(t) if m.valor]}


def _traza(m: T.Match, fragmento: str, extra_reglas=(), flags=(), componente=DETERMINISTA) -> AttrTrace:
    return AttrTrace(fragmento=fragmento, original=m.original, normalizado=m.valor,
                     reglas=list(m.reglas) + list(extra_reglas), flags=list(flags), componente=componente)


def _validas(calidades: list) -> list:
    """Calidades con valor: fuera las de valor ambiguo (E01.02.d)."""
    return [c for c in calidades if not T.es_ambigua(c)]


def _valor_ambiguo(el: "Elem", fragmento: str, original: str) -> None:
    """E01.02.d: 'GR 5' / 'GR. 8' / 'GR 2' pueden ser un grado SAE o una clase. No se extrae (E01.02.c):
    el componente queda sin calidad, sin inferencia de material, y va a revision."""
    el.attrs["calidad"] = AttrTrace(fragmento, original, None, [T.CAL_AMBIGUA], ["sin determinar"])
    el.add_motivo(motivo(INCERTIDUMBRE, "calidad", f"valor ambiguo: {fragmento}"))


def _distintos(matches: list) -> list:
    vistos, out = set(), []
    for m in matches:
        if m.valor not in vistos:
            vistos.add(m.valor)
            out.append(m)
    return out


def _asignar_unico(el: Elem, attr: str, matches: list, frag) -> None:
    d = _distintos(matches)
    if len(d) == 1:
        el.attrs[attr] = _traza(d[0], frag(d[0]))
    elif len(d) > 1:
        el.add_motivo(motivo(INCERTIDUMBRE, attr, "valores multiples en el elemento: " + " / ".join(m.valor for m in d)))
