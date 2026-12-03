"""Validacion posterior a la normalizacion DIN -> ISO. Funcion pura: validar(el).

Solo actua si hubo normalizacion (norma.original != norma.normalizado). Cada entrada de la base
normativa lleva una 'fuente' no vacia (norma + clausula o tabla); sin cita no hay entrada. Que la base no conozca una combinacion no es una incompatibilidad: no genera aviso ni
bloqueo, solo una nota en la traza.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from mto import datos as K
from mto.conocimiento import tables as T

_MEDIDA_RE = re.compile(r"^M(?P<d>\d+(?:\.\d+)?)(?:x(?P<p>\d+(?:\.\d+)?))?$")

# ---------------------------------------------------------------- base normativa (mto/datos/conocimiento/equivalencias.json)
_B = K.EQUIVALENCIAS
# Equivalencia objetivamente erronea de la tabla del cliente. No se sustituye la norma ISO: se bloquea y se pide
# autorizacion al cliente.
G4_1_ERRONEAS = {(e["original"], e["destino"]): {"correcta": e["correcta"], "fuente": e["cita"]} for e in _B["erroneas"]}
# Equivalencia condicionada al paso de rosca: paso grueso -> norma de la tabla; paso fino -> 'paso_fino'.
G4_2_PASO_GRUESO = {(e["original"], e["destino"]): {"paso_fino": e["paso_fino"], "fuente": e["cita"]}
                    for e in _B["condicionadas_paso"]}
# Dureza HV valida para ISO 7089 (las admitidas estan en normas.json).
G2_ISO_7089 = {"fuente": _B["dureza_iso_7089"]["cita"]}
# Entrecaras: diferencia dimensional conocida. Tamanos M -> (s origen, s destino) en mm.
_ENTRECARAS = {float(k): tuple(v) for k, v in _B["entrecaras"]["tamanos_mm"].items()}
G3_ENTRECARAS = {(e["original"], e["destino"]): {
    "tamanos": {float(k): tuple(v) for k, v in e["tamanos_mm"].items()} if "tamanos_mm" in e else _ENTRECARAS,
    "fuente": e["cita"]} for e in _B["entrecaras"]["pares"]}
# Altura de tuerca.
G3_ALTURA_TUERCA = {(e["original"], e["destino"]): {"fuente": e["cita"]} for e in _B["altura_tuerca"]}
# Normas ISO de paso grueso y su equivalente de paso fino (validacion de la pieza, no de la equivalencia DIN -> ISO).
NORMAS_PASO_GRUESO = dict(_B["normas_paso_grueso"]["normas"])
CITA_PASO_GRUESO = _B["normas_paso_grueso"]["cita"]
# Arandelas: medidas iguales hasta un diámetro; desde él cambian el diámetro interior y, a veces, el espesor.
G3_DIMENSIONES_ARANDELA = {(e["original"], e["destino"]): {"desde": float(_B["dimensiones_arandela"]["desde_mm"]),
                                                            "fuente": _B["dimensiones_arandela"]["cita"]}
                           for e in _B["dimensiones_arandela"]["pares"]}
# Calidad o material no contemplado en la norma destino. Vacio mientras no haya fuente verificada.
G1_NO_CONTEMPLADO: dict = {(e["original"], e["destino"]): e for e in _B["no_contemplado"]}

_PARES_CONOCIDOS = (set(G4_1_ERRONEAS) | set(G4_2_PASO_GRUESO) | set(G3_ENTRECARAS) | set(G3_ALTURA_TUERCA)
                    | set(G3_DIMENSIONES_ARANDELA)
                    | {(e["original"], e["destino"]) for e in _B["sin_incidencias"]})


@dataclass(frozen=True)
class Resultado:
    codigo: str
    grupo: str
    regla: str
    bloqueante: bool
    evidencia: str
    detalle: str


@dataclass
class ResultadoEquivalencia:
    norma_original: Optional[str]
    norma_normalizada: Optional[str]
    en_alcance: bool
    resultados: list[Resultado] = field(default_factory=list)
    notas: list[str] = field(default_factory=list)

    @property
    def bloqueos(self) -> list[Resultado]:
        return [r for r in self.resultados if r.bloqueante]

    @property
    def avisos(self) -> list[Resultado]:
        return [r for r in self.resultados if not r.bloqueante]

    @property
    def reglas(self) -> list[str]:
        """N02.02.b siempre que hubo normalizacion; mas las reglas de cada resultado."""
        if not self.en_alcance:
            return []
        out = ["N02.02.b"]
        out += [r.regla for r in self.resultados if r.regla not in out]
        return out

    def to_traza(self) -> dict:
        return {"norma_original": self.norma_original, "norma_normalizada": self.norma_normalizada,
                "resultados": [{"codigo": r.codigo, "grupo": r.grupo, "regla": r.regla,
                                "bloqueante": r.bloqueante, "evidencia": r.evidencia, "detalle": r.detalle}
                               for r in self.resultados],
                "notas": list(self.notas)}


def norma_original(el) -> Optional[str]:
    """Norma canonica original; sin normalizacion es la propia norma; sin norma, None."""
    n = el.attrs.get("norma")
    if n is None:
        return None
    return n.original or n.normalizado


def avisos_linea(res: ResultadoEquivalencia) -> list[str]:
    """Line.avisos: 'CODIGO (detalle)', mismo formato que los avisos esperados de las pruebas."""
    return [f"{r.codigo} ({r.detalle})" for r in res.avisos]


def _medida(medida: Optional[str]) -> Optional[tuple[float, Optional[float]]]:
    """-> (diametro, paso explicito o None) para medidas metricas; None si no lo son."""
    m = _MEDIDA_RE.match(medida or "")
    if not m:
        return None
    return float(m.group("d")), (float(m.group("p")) if m.group("p") else None)


def validar(el) -> ResultadoEquivalencia:
    orig, norm = norma_original(el), (el.valor("norma"))
    n = el.attrs.get("norma")
    en_alcance = n is not None and n.original is not None and n.original != n.normalizado
    out = ResultadoEquivalencia(orig, norm, en_alcance)
    if not en_alcance:
        return out
    par = (orig, norm)
    calidad = el.valor("calidad") or ""
    medida = el.valor("medida")
    m = _medida(medida)

    if par in G4_1_ERRONEAS:
        e = G4_1_ERRONEAS[par]
        out.resultados.append(Resultado(
            "INC_EQUIV_ERRONEA", "Equivalencia errónea", "V03.01.d", True, e["fuente"],
            f"{orig} -> {norm} es equivalencia erronea; equivalente tecnico: {e['correcta']}; "
            f"requiere autorizacion del cliente (la norma no se sustituye)"))

    if par in G4_2_PASO_GRUESO:
        e = G4_2_PASO_GRUESO[par]
        if m is None:
            out.resultados.append(Resultado(
                "AV_PASO_NO_VERIFICABLE", "Equivalencia condicionada", "V03.01.e", False, e["fuente"],
                f"{orig} -> {norm}: medida '{medida or ''}' no permite verificar el paso de rosca"))
        else:
            d, p = m
            grueso = T.paso_grueso(d)
            if grueso is None:
                out.resultados.append(Resultado(
                    "AV_PASO_NO_VERIFICABLE", "Equivalencia condicionada", "V03.01.e", False, e["fuente"],
                    f"{orig} -> {norm}: M{d:g} no esta en la tabla ISO 261; paso no verificable"))
            elif p is not None and p != grueso:
                out.resultados.append(Resultado(
                    "INC_EQUIV_PASO", "Equivalencia condicionada", "V03.01.e", True, e["fuente"],
                    f"{orig} {medida}: paso fino ({T.fmt_num(str(p))}) -> {e['paso_fino']}, no {norm}"))

    if norm == "ISO 7089" and calidad.endswith("HV") and calidad not in T.ISO_7089_DUREZAS:
        out.resultados.append(Resultado(
            "INC_EQUIV_DUREZA", "Incompatibilidad", "V03.01.b", True, G2_ISO_7089["fuente"],
            f"{orig} con {calidad} -> ISO 7089 (solo define {' y '.join(T.ISO_7089_DUREZAS)})"))

    e3 = G3_ENTRECARAS.get(par)
    if e3 and m is not None and m[0] in e3["tamanos"]:
        d = int(m[0])
        s_din, s_iso = e3["tamanos"][d]
        out.resultados.append(Resultado(
            "AV_DIFERENCIA_ENTRECARAS", "Diferencia dimensional", "V03.01.c", False, e3["fuente"],
            f"{orig}->{norm} M{d}: s {s_din} -> {s_iso} mm"))

    e3a = G3_DIMENSIONES_ARANDELA.get(par)
    if e3a and m is not None and m[0] >= e3a["desde"]:
        out.resultados.append(Resultado(
            "AV_DIFERENCIA_DIMENSION_ARANDELA", "Diferencia dimensional", "V03.01.c", False, e3a["fuente"],
            f"{orig}->{norm} M{m[0]:g}: cambian el diámetro interior y puede cambiar el espesor"))

    if par in G3_ALTURA_TUERCA and m is not None:
        out.resultados.append(Resultado(
            "AV_DIFERENCIA_ALTURA_TUERCA", "Diferencia dimensional", "V03.01.c", False, G3_ALTURA_TUERCA[par]["fuente"],
            f"{orig}->{norm}"))

    if par not in _PARES_CONOCIDOS:
        out.notas.append(f"sin entrada en la base normativa para {orig}->{norm}; "
                         f"desconocido no es incompatible")
    return out
