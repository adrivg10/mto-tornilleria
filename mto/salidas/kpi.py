"""KPI de evaluación.

Cinco KPI de negocio: 1 Automatización · 2 Ahorro económico · 3 Eficiencia del servicio
(ahora) y 4 Riesgo de automatización · 5 Beneficio ajustado al riesgo (cuando haya resultados verificados; el 5 ya se
puede simular). Lo demás (coberturas por componente y RFQ, horas, reducción, incremental, carga
pendiente, latencia del MTO, llamadas…) son métricas auxiliares que explican esos cinco; se calculan igual.
Los identificadores Kxx de abajo son los internos de cada cálculo.

Bloque 1 · Potencial de automatización (implementado): cuánto trabajo y dinero se podría ahorrar con cada sistema,
suponiendo que sus resoluciones son correctas. K01-K10.
Bloque 2 · Viabilidad (modelo definido, sin datos verificados todavía): si el riesgo de cada hipótesis es asumible
una vez conocida su tasa de error. K11-K18; aquí solo el umbral de error admisible (K15), simulado.

Dos pasos separados: `medir_lineas` cuenta sobre las líneas que produce el motor (sin juzgar si son correctas) y
`economia` proyecta con los supuestos. Todo lo económico es POTENCIAL: no descuenta errores, integración ni
mantenimiento."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from mto.reglas import politicas as P
from mto.model import RESUELTA
from mto.verificacion.sets import elegibles_rfq

VERSION_MEDICION = 9      # cambia al cambiar lo que mide `_medir` (la medición guardada se rehace)
FILAS_BENCHMARK = 1000    # latencia exigida por el cliente: 1.000 filas (las del MTO repetidas)

# Coste medio de una fila que necesita el LLM, medido con llamadas reales sobre filas que el motor no interpreta solo.
_RUTA_COSTE_LLM = Path(__file__).resolve().parents[1] / "datos" / "coste_llm.json"
try:
    COSTE_LLM = json.loads(_RUTA_COSTE_LLM.read_text(encoding="utf-8"))
except (OSError, ValueError):
    COSTE_LLM = {}
# Coste medio de cada tipo de llamada (mismo set): el coste real de un MTO sale de las llamadas que necesita.
COSTE_POR_LLAMADA = {t: float((COSTE_LLM.get(t) or {}).get("coste_medio_eur") or 0.0) for t in ("segmentacion", "fragmento")}


@dataclass
class Supuestos:
    """Parámetros comunes a los tres sistemas (la comparación solo vale con los mismos)."""
    filas_mto: int = 20_000              # filas por MTO (cliente)
    proporcion_tornilleria: float = 0.20  # cliente
    revisiones_obra: int = 25            # revisiones por obra (cliente)
    t_manual_s: float = 90               # tiempo manual por fila limpia (cliente)
    coste_hora: float = 26.18            # coste laboral €/h (referencia INE)
    t_supervision_s: float = 5           # supervisión de una fila automatizada (supuesto propio, sin medir)
    t_revision_s: float = 45             # revisión asistida de una fila pendiente (supuesto propio, sin medir)
    coste_info_fila: float = 0.0         # servidor, almacenamiento y mantenimiento €/fila
    proporcion_filas_llm: float = 0.10   # filas que necesitan el LLM (supuesto)
    coste_fila_llm: float = float(COSTE_LLM.get("coste_medio_fila_eur") or 0.0)   # € por fila que usa el LLM (medido)
    latencia_fila_llm_s: float = float(COSTE_LLM.get("latencia_media_fila_s") or 0.0)   # s por fila que usa el LLM (medido)
    coste_error: float = 100.0           # pérdida media por aplicación incorrecta de una hipótesis (escenario K15)

    @classmethod
    def desde(cls, valores: dict) -> "Supuestos":
        base = asdict(cls())
        for f in fields(cls):
            if valores.get(f.name) not in (None, ""):
                v = float(valores[f.name])
                base[f.name] = int(v) if f.type in ("int", int) else v
        s = cls(**base)
        if not (0 <= s.proporcion_tornilleria <= 1 and 0 <= s.proporcion_filas_llm <= 1):
            raise ValueError("proporciones entre 0 y 1")
        if min(s.filas_mto, s.revisiones_obra, s.t_manual_s, s.coste_hora) <= 0 or min(
                s.t_supervision_s, s.t_revision_s, s.coste_info_fila, s.coste_error, s.coste_fila_llm, s.latencia_fila_llm_s) < 0:
            raise ValueError("valores fuera de rango")
        return s

    @property
    def filas_obra(self) -> float:
        return self.filas_mto * self.proporcion_tornilleria * self.revisiones_obra

    @property
    def coste_llm_fila(self) -> float:
        """Coste del LLM repartido entre todas las filas: proporción que lo usa × coste de cada una."""
        return self.proporcion_filas_llm * self.coste_fila_llm

    def latencia_obra_fila(self, latencia_sin_llm_s: float) -> float:
        """Latencia media por fila en la obra: las filas sin LLM con la latencia medida del motor y la proporción
        que usa el LLM con su latencia medida."""
        p = self.proporcion_filas_llm
        return (1 - p) * latencia_sin_llm_s + p * self.latencia_fila_llm_s


PROCEDENCIA = {
    "filas_mto": "Cliente", "proporcion_tornilleria": "Cliente",
    "revisiones_obra": "Cliente", "t_manual_s": "Cliente", "coste_hora": "Referencia INE",
    "t_supervision_s": "Supuesto propio, sin medir", "t_revision_s": "Supuesto propio, sin medir",
    "coste_info_fila": "Servidor, almacenamiento y mantenimiento del sistema",
    "proporcion_filas_llm": "Supuesto: filas con texto que el motor no interpreta solo",
    "latencia_fila_llm_s": (f"Medido con {COSTE_LLM.get('modelo', 'el LLM')}: {COSTE_LLM.get('filas', 0)} filas, "
                            f"{str(COSTE_LLM.get('llamadas_por_fila', 0)).replace('.', ',')} llamadas por fila"),
    "coste_fila_llm": (f"Medido con {COSTE_LLM.get('modelo', 'el LLM')}: {COSTE_LLM.get('filas', 0)} filas, "
                       f"{str(COSTE_LLM.get('llamadas_por_fila', 0)).replace('.', ',')} llamadas por fila"),
    "coste_error": "Escenario de riesgo (bloque 2)",
}


# ---------------------------------------------------------------- medición (sin juzgar la corrección)
def medir_lineas(lineas: list[dict], filas_origen: int) -> dict:
    """K01-K03 y aplicaciones de hipótesis sobre las líneas de una ejecución (formato serializado)."""
    por_fila: dict = defaultdict(list)
    for l in lineas:
        por_fila[str(l["item_origen"])].append(l)
    filas_resueltas = sum(1 for ls in por_fila.values() if all(l["estado"] == RESUELTA for l in ls))
    resueltas = sum(1 for l in lineas if l["estado"] == RESUELTA)
    exportables = len(elegibles_rfq(lineas))
    aplicaciones = {h: sum(1 for l in lineas if any(x["id"] == h for x in l.get("hipotesis_aplicadas") or []))
                    for h in P.HIPOTESIS}
    n = len(lineas)
    pendientes = [l for l in lineas if l["estado"] != RESUELTA]
    # K19 · carga de revisión pendiente (sin ground truth): lo que queda para una persona.
    carga = {"componentes_pendientes": len(pendientes),
             "atributos_pendientes": len({(l["linea_id"], m.split(" ")[0]) for l in pendientes for m in l["motivos"]}),
             "incidencias_bloqueantes": sum(len(l["motivos"]) for l in pendientes),
             "filas_pendientes": filas_origen - filas_resueltas}
    return {"componentes": n, "carga": carga, "componentes_resueltos": resueltas, "filas": filas_origen,
            "filas_resueltas": filas_resueltas, "componentes_exportables": exportables,
            "cobertura_componente": resueltas / n if n else 0.0,          # K01
            "cobertura_fila": filas_resueltas / filas_origen if filas_origen else 0.0,   # K02
            "cobertura_rfq": exportables / n if n else 0.0,               # K03
            "aplicaciones": aplicaciones}


def marginal(base: dict, sin: dict) -> dict:
    """K10: lo que aporta una hipótesis = ejecución con ella (base) − ejecución sin ella."""
    return {"componentes": base["componentes_resueltos"] - sin["componentes_resueltos"],
            "filas": base["filas_resueltas"] - sin["filas_resueltas"],
            "llamadas_segmentacion": base.get("llamadas_segmentacion", 0) - sin.get("llamadas_segmentacion", 0),
            "llamadas_fragmento": base.get("llamadas_fragmento", 0) - sin.get("llamadas_fragmento", 0),
            "exportables": base["componentes_exportables"] - sin["componentes_exportables"],
            "cobertura_fila_pp": 100 * (base["cobertura_fila"] - sin["cobertura_fila"])}


# ---------------------------------------------------------------- economía (potencial)
def proyeccion(cobertura_fila: float, s: Supuestos, filas: float | None = None, coste_llm_fila: float = 0.0) -> dict:
    """K04-K07 para `filas` filas (por defecto, las acumuladas de una obra). Conservador: solo filas automatizadas.
    Asistido: además, las pendientes se revisan en t_revision en vez de t_manual. K07: el coste del sistema es el de
    infraestructura más el del LLM (proporción de filas que lo usan × coste por fila), y se resta del ahorro."""
    N = s.filas_obra if filas is None else filas
    na, nr = cobertura_fila * N, (1 - cobertura_fila) * N
    euro_s = s.coste_hora / 3600
    horas_manual = N * s.t_manual_s / 3600
    s_cons = na * (s.t_manual_s - s.t_supervision_s)
    s_asis = s_cons + nr * (s.t_manual_s - s.t_revision_s)
    coste_infra, coste_llm = N * s.coste_info_fila, N * coste_llm_fila
    coste_info = coste_infra + coste_llm
    horas_humanas = (na * s.t_supervision_s + nr * s.t_revision_s) / 3600   # K04 (escenario asistido)
    return {"filas": N, "filas_automatizadas": na, "filas_pendientes": nr,
            "coste_manual": horas_manual * s.coste_hora, "horas_manual": horas_manual,
            "horas_humanas": horas_humanas,
            "horas_liberadas_conservador": s_cons / 3600, "horas_liberadas": s_asis / 3600,   # K05
            "ahorro_conservador": s_cons * euro_s, "ahorro_asistido": s_asis * euro_s,       # K06
            "reduccion_tiempo": (s_asis / 3600) / horas_manual if horas_manual else 0.0,
            "reduccion_conservadora": (s_cons / 3600) / horas_manual if horas_manual else 0.0,
            "coste_infraestructura": coste_infra, "coste_llm": coste_llm,                    # K07
            "coste_informatico": coste_info,
            "beneficio_antes_errores": s_asis * euro_s - coste_info}


def umbral_error(ahorro: float, coste_incremental: float, aplicaciones: float, coste_error: float) -> float | None:
    """K15: p* = (A_h − C_h) / (N_h · L_h). Tasa de error por aplicación a partir de la cual la hipótesis deja de
    compensar. None si no hay aplicaciones o el coste del error es 0."""
    if aplicaciones <= 0 or coste_error <= 0:
        return None
    return max(0.0, (ahorro - coste_incremental) / (aplicaciones * coste_error))


def economia(medicion: dict, s: Supuestos) -> dict:
    """Bloque 1 completo sobre una medición (`medir_ejecuciones` del servidor): sistemas, incrementos e hipótesis."""
    sistemas = []
    for m in medicion["sistemas"]:
        filas_eval = m["filas"] or 1
        coste_medido_fila = s.coste_llm_fila                                              # K07 supuesto
        # Coste real de este MTO: llamadas necesarias × coste medio de cada tipo de llamada.
        coste_llamadas = (m.get("llamadas_segmentacion", 0) * COSTE_POR_LLAMADA["segmentacion"]
                          + m.get("llamadas_fragmento", 0) * COSTE_POR_LLAMADA["fragmento"])
        sistemas.append({**m, "coste_llm_mto": coste_medido_fila * m["filas"], "coste_medido_fila": coste_medido_fila,
                         "coste_llm_llamadas_mto": coste_llamadas,
                         "latencia_fila_s": m["latencia_s"] / filas_eval,                 # K08
                         "benchmark_fila_s": (m["benchmark_s"] / m["benchmark_filas"]) if m.get("benchmark_filas") else None,
                         # obra: el benchmark del motor para las filas sin LLM y la latencia medida con LLM para el resto
                         "latencia_obra_fila_s": (s.latencia_obra_fila(m["benchmark_s"] / m["benchmark_filas"])
                                                  if m.get("benchmark_filas") else None),
                         "obra": proyeccion(m["cobertura_fila"], s, coste_llm_fila=coste_medido_fila),
                         "mto": proyeccion(m["cobertura_fila"], s, filas=m["filas"], coste_llm_fila=coste_medido_fila),
                         })
        mto = sistemas[-1]["mto"]
        sistemas[-1]["beneficio_mto_real"] = mto["ahorro_asistido"] - mto["coste_infraestructura"] - coste_llamadas
        # KPI 1: «operativa» si lo resuelto no depende de hipótesis pendientes de confirmar; si no, «potencial».
        pendientes = [h for h, n in m["aplicaciones"].items()
                      if n and P.HIPOTESIS[h].estado != "aceptada" and not P.aceptada_cliente(h)]
        sistemas[-1]["automatizacion_tipo"] = "potencial" if pendientes else "operativa"
        sistemas[-1]["hipotesis_pendientes"] = pendientes
    for prev, act in zip(sistemas, sistemas[1:]):                                          # K09
        act["incremental"] = {k: act["obra"][k] - prev["obra"][k]
                              for k in ("ahorro_conservador", "ahorro_asistido", "horas_liberadas", "filas_automatizadas",
                                        "coste_llm", "coste_informatico", "beneficio_antes_errores")}
    hip = []
    filas_eval = medicion["sistemas"][-1]["filas"] or 1
    escala = s.filas_obra / filas_eval
    euro_s = s.coste_hora / 3600
    for h in medicion["hipotesis"]:
        perfiles = {}
        for clave, pf in h["perfiles"].items():
            d_filas_obra = pf["delta"]["filas"] * escala
            n_obra = pf["aplicaciones"] * escala
            # Conservador: la fila pasa de manual a automática. Asistido (referencia): la fila ya se revisaba asistida,
            # así que la hipótesis solo ahorra la diferencia entre revisarla y supervisarla.
            cons = d_filas_obra * (s.t_manual_s - s.t_supervision_s) * euro_s
            asis = d_filas_obra * (s.t_revision_s - s.t_supervision_s) * euro_s
            # C_h: con el supuesto de proporción fija, el coste del LLM no depende de la hipótesis.
            c_h = 0.0
            p_asis = umbral_error(asis, c_h, n_obra, s.coste_error)
            perfiles[clave] = {**pf, "filas_obra": d_filas_obra, "aplicaciones_obra": n_obra,
                               "horas_conservador": d_filas_obra * (s.t_manual_s - s.t_supervision_s) / 3600,
                               "horas_asistido": d_filas_obra * (s.t_revision_s - s.t_supervision_s) / 3600,
                               "ahorro_conservador": cons, "ahorro_asistido": asis, "coste_incremental": c_h,
                               "error_max_asistido": p_asis,
                               "error_max_conservador": umbral_error(cons, c_h, n_obra, s.coste_error),
                               "errores_por_10000": None if p_asis is None else p_asis * 10_000}
        aplicaciones = max(pf["aplicaciones"] for pf in h["perfiles"].values())
        estado = "Sin casos aplicables en este MTO" if aplicaciones == 0 else "Aplicada"
        hip.append({**h, "estado": estado, "perfiles": perfiles})
    return {"supuestos": asdict(s), "procedencia": PROCEDENCIA, "filas_obra": s.filas_obra,
            "coste_por_llamada": COSTE_POR_LLAMADA,
            "sistemas": sistemas, "hipotesis": hip}
