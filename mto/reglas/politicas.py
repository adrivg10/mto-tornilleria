"""Politica de los tres sistemas. Un unico motor; el sistema (1|2|3) decide que hipotesis se aplican.

Registro unico de hipotesis: id HYPxx -> regla del motor que la aplica, nivel de evidencia (E5/E6) y sistemas
que la autorizan. E1-E4 no estan aqui: valen en los tres sistemas. La extraccion consulta
`bloqueada()` en el punto donde aplicaria la regla; una hipotesis no autorizada no produce ningun valor (ni
los que se deducirian de el) y deja el motivo FALTA_DATO_MTO con `detalle_no_autorizada()`.
`modalidad()` es una funcion pura sobre la linea serializada: no se guarda como verdad."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterable, Optional

from mto.model import RESUELTA

SISTEMA_POR_DEFECTO = 3   # todas las hipotesis autorizadas
# E04.02: sistemas en los que una traduccion del LLM que coincide con el valor del motor explica el fragmento sin
# revision. En el resto (Sistema 1) la linea va a revision y la traduccion queda como recomendacion.
SISTEMAS_CONFIRMACION_LLM = (2, 3)

AUTOMATICA, MANUAL, PENDIENTE = "AUTOMATICA", "MANUAL", "PENDIENTE"
MANUAL_EXCEPCIONAL = "MANUAL_EXCEPCIONAL"   # resuelta aceptando una incoherencia con autorización expresa
MODALIDADES = (AUTOMATICA, MANUAL, MANUAL_EXCEPCIONAL, PENDIENTE)
NIVEL_CLIENTE = "E3"   # una hipótesis aceptada formalmente por el cliente pasa a convención del cliente
ACEPTADO_EN_SET = "ACEPTADO_EN_SET"   # flag de la linea resuelta por aceptacion de otra del set


@dataclass(frozen=True)
class Sistema:
    numero: int
    nombre: str
    lema: str
    alcance: str   # que puede consolidar y que exige antes de produccion


# El Sistema 1 es la base: solo conocimiento verificado, apta para produccion sin validacion previa del cliente. Cada
# sistema siguiente sube un nivel de inferencia que el cliente debe validar (shadow, canary supervisado) antes de usarlo.
SISTEMAS = {s.numero: s for s in (
    Sistema(1, "Sistema 1", "Base", "Listo para producción: solo conocimiento verificado"),
    Sistema(2, "Sistema 2", "Ampliado", "Añade convenciones que el cliente debe validar antes de producción"),
    Sistema(3, "Sistema 3", "Extendido", "Añade hipótesis que el cliente debe validar antes de producción"),
)}


@dataclass(frozen=True)
class Hipotesis:
    id: str
    interpretacion: str            # interpretacion que asume la hipotesis
    etiqueta: str                  # texto corto para chips
    regla: str                     # id de la regla del motor que la aplica
    nivel: str                     # E5 | E6
    sistemas: tuple                # sistemas que la autorizan
    estado: Optional[str] = None   # "aceptada" por el cliente o None


HIPOTESIS = {h.id: h for h in (
    Hipotesis("HYP01", "Componente en singular sin número = 1", "Singular sin número = 1",
              "I03.01.c", "E5", (1, 2, 3), estado="aceptada"),
    Hipotesis("HYP02", "Medida métrica: longitud sin unidad = mm", "Métrica: longitud sin unidad = mm", "I01.04.a", "E5", (2, 3)),
    Hipotesis("HYP03", "Columna MEDIDA: medida aislada → componente principal del set", "Columna MEDIDA: medida → principal",
              "E03.02.b", "E5", (2, 3)),
    Hipotesis("HYP04", "Medida imperial: longitud sin unidad > 40 = mm", "Imperial: longitud sin unidad > 40 = mm", "I01.04.b", "E5", (2, 3)),
    Hipotesis("HYP05", "Medida imperial: fracción separada por espacio = fracción mixta con guion («1 1/8\"» = «1-1/8\"»)",
              "Imperial: «1 1/8\"» = «1-1/8\"»", "E01.01.b", "E5", (2, 3)),
    Hipotesis("HYP06", "Columna MATERIAL: calidad aislada (y su material) → componente principal del set",
              "Columna MATERIAL: calidad → principal", "E03.02.a", "E6", (3,)),
)}
_POR_REGLA = {h.regla: h for h in HIPOTESIS.values()}


class SistemaInvalido(ValueError):
    pass


def validar_sistema(valor) -> int:
    """Frontera (CLI, API): -> 1|2|3 o SistemaInvalido con mensaje en español."""
    try:
        n = int(valor)
    except (TypeError, ValueError):
        n = None
    if n not in SISTEMAS or isinstance(valor, bool) or (isinstance(valor, float) and valor != n):
        raise SistemaInvalido(f"sistema no válido: {valor!r}; debe ser 1, 2 o 3")
    return n


def hipotesis_de(regla: str) -> Optional[Hipotesis]:
    """Hipotesis que aplica una regla del motor (I01.04.a -> HYP02); None si la regla no es una hipotesis."""
    return _POR_REGLA.get(regla)


# Ablacion (KPI K10): hipotesis desactivadas durante una ejecucion, ademas de las que el sistema no autoriza.
_DESACTIVADAS: ContextVar[frozenset] = ContextVar("hipotesis_desactivadas", default=frozenset())


@contextmanager
def sin_hipotesis(ids: Iterable[str]):
    """Ejecuta el motor como si `ids` no estuvieran autorizadas (medir el beneficio marginal de cada una)."""
    token = _DESACTIVADAS.set(frozenset(ids))
    try:
        yield
    finally:
        _DESACTIVADAS.reset(token)


# Hipótesis aceptadas formalmente por el cliente (gobierno del cliente, no del comprador): id -> registro de la
# decisión. Una hipótesis aceptada deja de ser un supuesto pendiente: vale en los tres sistemas como E3, dentro de
# sus condiciones de aplicación. Solo se acepta o revoca a nivel de cliente; nunca desde un MTO.
_ACEPTADAS_CLIENTE: dict[str, dict] = {}


def establecer_aceptadas(registro: dict) -> None:
    """Carga las aceptaciones vigentes del cliente (las guarda la aplicación)."""
    _ACEPTADAS_CLIENTE.clear()
    _ACEPTADAS_CLIENTE.update({k: v for k, v in registro.items() if k in HIPOTESIS})


def aceptada_cliente(hid: str) -> Optional[dict]:
    return _ACEPTADAS_CLIENTE.get(hid)


def sistemas_efectivos(h: Hipotesis) -> tuple:
    return (1, 2, 3) if h.id in _ACEPTADAS_CLIENTE else h.sistemas


def nivel_efectivo(h: Hipotesis) -> str:
    return NIVEL_CLIENTE if h.id in _ACEPTADAS_CLIENTE else h.nivel


def bloqueada(regla: str, sistema: int) -> Optional[Hipotesis]:
    """La hipotesis de `regla` si el sistema NO la autoriza (o esta desactivada); None si se puede aplicar."""
    h = _POR_REGLA.get(regla)
    return h if h is not None and (sistema not in sistemas_efectivos(h) or h.id in _DESACTIVADAS.get()) else None


def texto_sistemas(sistemas: Iterable[int]) -> str:
    """(3,) -> 'el Sistema 3'; (2, 3) -> 'los Sistemas 2 y 3'."""
    ns = [str(n) for n in sistemas]
    if len(ns) == 1:
        return f"el Sistema {ns[0]}"
    return "los Sistemas " + ", ".join(ns[:-1]) + " y " + ns[-1]


def detalle_no_autorizada(h: Hipotesis, sistema: int, que: str) -> str:
    """Detalle del motivo FALTA_DATO_MTO de una hipotesis que el sistema no autoriza: solo lo que falta ('<que>').
    El motivo no menciona la hipotesis ni el sistema que la resolveria: cada sistema se evalua por si mismo. La
    hipotesis bloqueada queda en Line.hipotesis_no_autorizadas (KPI y ablacion), no en el texto."""
    return que


def _agrupar(pares: Iterable[tuple]) -> dict:
    """[(id de hipotesis, atributo)] -> {id: [atributos]} en el orden del registro, sin duplicados."""
    por_id: dict = {}
    for hid, atributo in pares:
        atributos = por_id.setdefault(hid, [])
        if atributo not in atributos:
            atributos.append(atributo)
    return {hid: por_id[hid] for hid in HIPOTESIS if hid in por_id}


def aplicadas(reglas_por_atributo: Iterable[tuple]) -> list[dict]:
    """Line.hipotesis_aplicadas. `reglas_por_atributo`: [(atributo, [ids de regla])] de los valores que la linea
    tiene de verdad. -> [{id, nivel, atributos}] en el orden del registro."""
    pares = [(h.id, atributo) for atributo, reglas in reglas_por_atributo
             for h in map(hipotesis_de, reglas) if h is not None]
    return [{"id": hid, "nivel": nivel_efectivo(HIPOTESIS[hid]), "atributos": atributos}
            for hid, atributos in _agrupar(pares).items()]


def no_autorizadas(pares: Iterable[tuple]) -> list[dict]:
    """Line.hipotesis_no_autorizadas. `pares`: [(id de hipotesis, atributo)] que el motor habria aplicado y el
    sistema bloquea. -> [{id, nivel, atributos, sistemas}] en el orden del registro."""
    return [{"id": hid, "nivel": nivel_efectivo(HIPOTESIS[hid]), "atributos": atributos,
             "sistemas": list(sistemas_efectivos(HIPOTESIS[hid]))}
            for hid, atributos in _agrupar(pares).items()]


def modalidad(linea: dict) -> str:
    """B7 «estado oficial frente a modalidad», sobre la linea serializada (Line.to_dict()).
    REVISION_MANUAL -> PENDIENTE; RESUELTA aceptando una incoherencia (en la línea o en su set) con autorización
    expresa -> MANUAL_EXCEPCIONAL; validada o corregida por una persona -> MANUAL; con alguna hipotesis aplicada de
    el resto -> AUTOMATICA (las hipótesis aplicadas están en la línea; elegir el sistema ya es aceptarlas).
    Ni MANUAL ni MANUAL_EXCEPCIONAL cuentan como automatización."""
    if linea["estado"] != RESUELTA:
        return PENDIENTE
    aceptada_en_set = ACEPTADO_EN_SET in (linea.get("flags") or [])
    if aceptada_en_set or (linea.get("validado_por_humano") and (linea.get("traza") or {}).get("incoherencias_reconocidas")):
        return MANUAL_EXCEPCIONAL
    traza = linea.get("traza") or {}
    if linea.get("validado_por_humano") or traza.get("edicion_humana"):   # corregida o validada por una persona
        return MANUAL
    return AUTOMATICA
