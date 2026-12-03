"""Descarga de la pestaña «Evaluación (KPI)»: sistemas, hipótesis, supuestos y modelo, con los supuestos aplicados."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from mto.salidas.export import _cabecera

NOTA = ("Potencial: supone que las resoluciones del sistema son correctas; no descuenta errores, integración ni "
        "mantenimiento. Medido sobre el MTO de la carga y proyectado a una obra con los supuestos (escenario, no previsión).")

_SUPUESTOS = [("filas_mto", "Filas por MTO", "filas", 1), ("proporcion_tornilleria", "Proporción de tornillería", "%", 100),
              ("revisiones_obra", "Revisiones por obra", "rev.", 1), ("t_manual_s", "Tiempo manual por fila limpia", "s", 1),
              ("coste_hora", "Coste laboral", "€/h", 1), ("t_supervision_s", "Supervisión de una fila automatizada", "s", 1),
              ("t_revision_s", "Revisión asistida de una fila pendiente", "s", 1),
              ("coste_info_fila", "Coste de infraestructura", "€/fila", 1),
              ("proporcion_filas_llm", "Filas que usan el LLM", "%", 100),
              ("coste_fila_llm", "Coste del LLM por fila que lo usa", "€/fila", 1),
              ("latencia_fila_llm_s", "Latencia de una fila que usa el LLM", "ms", 1000),
              ("coste_error", "Coste medio de un error (escenario)", "€", 1)]

_MODELO = [
    ("Propuesta de valor", "KPI 1", "Automatización", "¿Cuánto trabajo podemos automatizar?",
     "Filas originales con todos sus componentes resueltos / filas originales. «Operativa» si no depende de hipótesis "
     "sin confirmar; si no, «potencial». Explican: componentes resueltos y exportables a la RFQ.", "Ahora (potencial)"),
    ("Propuesta de valor", "KPI 2", "Ahorro económico", "¿Cuánto dinero podemos ahorrar?",
     "Ahorro asistido por obra = N_a(t_m−t_s)·c_h/3600 + N_r(t_m−t_r)·c_h/3600 (escenario conservador: solo N_a). "
     "Explican: horas liberadas, reducción de tiempo e incremental entre sistemas.", "Ahora (estimado)"),
    ("Propuesta de valor", "KPI 3", "Eficiencia del servicio", "¿Cuánto cuesta y tarda?",
     "Coste de API LLM (supuesto: % de filas que usan el LLM × coste medido por fila) y latencia de 1.000 filas. Diagnóstico: llamadas, latencia del MTO, "
     "coste del sistema por obra (infraestructura + LLM), carga pendiente.", "Ahora"),
    ("Viabilidad comercial", "KPI 4", "Riesgo de automatización", "¿Qué riesgo introducimos?",
     "Tasa de error silencioso = resoluciones automáticas incorrectas / verificadas, por sistema y por hipótesis. "
     "Diagnóstico obligatorio: omisiones, invenciones, cantidad, atributos y revisiones innecesarias.", "Posteriormente"),
    ("Viabilidad comercial", "KPI 5", "Beneficio ajustado al riesgo", "¿Nos compensa automatizar?",
     "Ahorro laboral − coste del sistema − coste esperado de errores. Por hipótesis: error de equilibrio "
     "p* = (A − C) / (N · L) con el ahorro marginal asistido.", "Simulado; real posteriormente"),
]


def _hoja(wb, titulo: str, encabezado: str, cols: list[tuple[str, int]], filas: list[list]):
    ws = wb.create_sheet(titulo)
    ws["A1"] = encabezado
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = NOTA
    ws["A2"].alignment = Alignment(wrap_text=True)
    _cabecera(ws, 4, [c for c, _ in cols])
    for i, fila in enumerate(filas, start=5):
        for j, v in enumerate(fila, start=1):
            c = ws.cell(row=i, column=j, value=v)
            c.alignment = Alignment(vertical="top", wrap_text=True)
    for j, (_, ancho) in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(j)].width = ancho
    ws.freeze_panes = "B5"
    return ws


def kpi_workbook(kpi: dict, nombre_mto: str) -> Workbook:
    """`kpi`: respuesta de GET /api/runs/{id}/kpi (medición + economía con los supuestos aplicados)."""
    wb = Workbook()
    wb.remove(wb.active)
    ss, sup = kpi["sistemas"], kpi["supuestos"]
    r = lambda v, d=0: round(v, d)  # noqa: E731
    cols = [("Indicador", 46)] + [(f"{x['id']} · {x['nombre']}", 22) for x in ss]

    def fila(etq, f):
        return [etq] + [f(x) for x in ss]

    def grupo(t):
        return [t] + [""] * len(ss)

    negocio = [
        grupo("KPI 1 · Automatización"),
        fila("Tipo", lambda x: x["automatizacion_tipo"].capitalize()),
        fila("Filas completamente automatizadas (%)", lambda x: r(100 * x["cobertura_fila"], 1)),
        fila("  Filas completas / originales", lambda x: f"{x['filas_resueltas']}/{x['filas']}"),
        fila("  Componentes resueltos / detectados", lambda x: f"{x['componentes_resueltos']}/{x['componentes']}"),
        fila("  Componentes exportables a la RFQ", lambda x: f"{x['componentes_exportables']}/{x['componentes']}"),
        fila("  Hipótesis sin confirmar de las que depende", lambda x: ", ".join(x["hipotesis_pendientes"]) or "—"),
        grupo(f"KPI 2 · Ahorro económico por obra ({r(kpi['filas_obra']):,} filas)".replace(",", ".")),
        fila("Ahorro asistido (€)", lambda x: r(x["obra"]["ahorro_asistido"])),
        fila("  Reducción de tiempo humano, asistida estimada (%)", lambda x: r(100 * x["obra"]["reduccion_tiempo"], 1)),
        fila("  Ahorro conservador (€)", lambda x: r(x["obra"]["ahorro_conservador"])),
        fila("  Reducción de tiempo humano, conservadora (%)", lambda x: r(100 * x["obra"]["reduccion_conservadora"], 1)),
        fila("  Incremental respecto al sistema anterior (€)", lambda x: r(x["incremental"]["ahorro_asistido"]) if x.get("incremental") else "—"),
        grupo("KPI 4 · Riesgo de automatización"),
        fila("Tasa de error silencioso", lambda x: "Sin evaluar (requiere resultados verificados)"),
        grupo("KPI 5 · Beneficio ajustado al riesgo"),
        fila("Beneficio sin errores (€) = ahorro asistido − coste del sistema", lambda x: r(x["obra"]["beneficio_antes_errores"])),
        fila("Coste esperado de errores", lambda x: "Sin evaluar (simulable en la aplicación)"),
    ]
    ws = _hoja(wb, "Negocio", f"Evaluación de negocio · {nombre_mto}", cols, negocio)
    for f in ws.iter_rows(min_row=5):
        if f[0].value and str(f[0].value).startswith("KPI"):
            f[0].font = Font(bold=True)

    filas_h = []
    for h in kpi["hipotesis"]:
        for clave, pf in h["perfiles"].items():
            evaluable = pf["aplicaciones"] > 0
            filas_h.append([h["id"], h["titulo"], h["estado"],
                            f"{clave}{' (introducción)' if clave == h['introduccion'] else ''}",
                            pf["delta"]["filas"], r(pf["ahorro_asistido"]),
                            ("No evaluable" if not evaluable
                             else "—" if pf["error_max_asistido"] is None else r(100 * pf["error_max_asistido"], 5)),
                            pf["aplicaciones"], pf["delta"]["componentes"], pf["delta"]["exportables"],
                            r(pf["delta"]["cobertura_fila_pp"], 1),
                            r(pf["ahorro_conservador"]),
                            "—" if pf["error_max_conservador"] is None else r(100 * pf["error_max_conservador"], 5),
                            "—" if pf["errores_por_10000"] is None else r(pf["errores_por_10000"], 3)])
    _hoja(wb, "Hipótesis", "Contribución de cada hipótesis (con y sin ella; no se suman)",
          [("Hipótesis", 10), ("Título", 28), ("Estado", 24), ("Perfil", 18), ("Filas adicionales", 11),
           ("Ahorro incremental por obra (€, asistido)", 16), (f"Error de equilibrio (%) · {r(sup['coste_error'])} € por error", 18),
           ("Detalle: aplicaciones (MTO)", 12), ("Detalle: Δ componentes", 11), ("Detalle: Δ RFQ", 10),
           ("Detalle: Δ cobertura (pp)", 11),
           ("Detalle: ahorro conservador (€)", 14), ("Detalle: equilibrio conservador (%)", 14),
           ("Detalle: errores admisibles por 10.000 aplicaciones", 16)], filas_h)

    rendimiento = [
        grupo("ESTE MTO · medido sobre la carga"),
        grupo("KPI 3 · Eficiencia del servicio"),
        fila("Latencia de este MTO (ms por fila)", lambda x: r(1000 * x["latencia_fila_s"], 3)),
        fila("Llamadas al LLM necesarias en este MTO · filas sin separar", lambda x: x["llamadas_segmentacion"]),
        fila("Llamadas al LLM necesarias en este MTO · fragmentos sin interpretar", lambda x: x["llamadas_fragmento"]),
        fila("Filas que necesitan el LLM", lambda x: x["filas_requieren_llm"]),
        fila("Coste de API LLM de este MTO (€, llamadas necesarias)", lambda x: r(x["coste_llm_llamadas_mto"], 4)),
        grupo("Carga de revisión pendiente"),
        fila("Componentes pendientes", lambda x: x["carga"]["componentes_pendientes"]),
        fila("Atributos pendientes", lambda x: x["carga"]["atributos_pendientes"]),
        fila("Incidencias bloqueantes", lambda x: x["carga"]["incidencias_bloqueantes"]),
        fila("Filas pendientes de intervención", lambda x: x["carga"]["filas_pendientes"]),
        grupo("Resultado económico"),
        fila("Ahorro asistido (€)", lambda x: r(x["mto"]["ahorro_asistido"], 2)),
        fila("Beneficio en este MTO (€, llamadas reales al LLM)", lambda x: r(x["beneficio_mto_real"], 2)),
        grupo("EXTRAPOLADO A LA OBRA · automatización del MTO aplicada a la obra, con los supuestos"),
        grupo("KPI 3 · Eficiencia del servicio"),
        fila("Latencia sin LLM (ms por fila, benchmark de 1.000 filas del MTO)", lambda x: r(1000 * x["benchmark_fila_s"], 3) if x.get("benchmark_fila_s") is not None else "—"),
        fila("Latencia con LLM (ms por fila, medida)", lambda x: r(1000 * sup["latencia_fila_llm_s"], 0)),
        fila("Latencia media por fila (ms, ponderada con el % de filas con LLM)", lambda x: r(1000 * x["latencia_obra_fila_s"], 3) if x.get("latencia_obra_fila_s") is not None else "—"),
        grupo("Coste del sistema"),
        fila("Infraestructura (€): servidor, almacenamiento y mantenimiento", lambda x: r(x["obra"]["coste_infraestructura"])),
        fila("API del LLM (€, estimado: % de filas × coste por fila)", lambda x: r(x["obra"]["coste_llm"], 2)),
        fila("Total que se resta del ahorro (€)", lambda x: r(x["obra"]["coste_informatico"], 2)),
        grupo("Ahorro"),
        fila("Trabajo manual de referencia (h)", lambda x: r(x["obra"]["horas_manual"])),
        fila("Tiempo humano restante (h)", lambda x: r(x["obra"]["horas_humanas"])),
        fila("Horas liberadas (h)", lambda x: r(x["obra"]["horas_liberadas"])),
        fila("Beneficio antes de errores (€)", lambda x: r(x["obra"]["beneficio_antes_errores"], 2)),
    ]
    ws = _hoja(wb, "Rendimiento", "Rendimiento y diagnóstico", cols, rendimiento)
    for f in ws.iter_rows(min_row=5):
        if f[1].value == "":
            f[0].font = Font(bold=True)

    obra = kpi["sistemas"][0]["obra"]
    derivados = {   # calculados a partir de los parametros, detras de los datos de los que salen
        "proporcion_tornilleria": [("Filas de tornillería por MTO", r(sup["filas_mto"] * sup["proporcion_tornilleria"]), "filas",
                                    "Calculado: filas por MTO × proporción de tornillería")],
        "revisiones_obra": [("Filas procesadas por obra", r(kpi["filas_obra"]), "filas",
                             "Calculado: filas de tornillería por MTO × revisiones por obra (cada revisión se vuelve a procesar)")],
        "t_manual_s": [("Trabajo manual por obra", r(obra["horas_manual"]), "h",
                        "Calculado: filas procesadas por obra × tiempo manual por fila")],
        "coste_hora": [("Coste manual equivalente por obra", r(obra["coste_manual"]), "€",
                        "Calculado: trabajo manual por obra × coste laboral"),
                       ("Coste manual por fila", r(sup["t_manual_s"] * sup["coste_hora"] / 3600, 4), "€/fila",
                        "Calculado: tiempo manual por fila × coste laboral")]}
    filas_sup = []
    for k, etq, u, f in _SUPUESTOS:
        filas_sup.append([etq, r(sup[k] * f, 6), u, kpi["procedencia"][k]])
        filas_sup += [[f"  {e}", v, uu, p] for e, v, uu, p in derivados.get(k, [])]
    _hoja(wb, "Supuestos", "Supuestos comunes a los tres sistemas (los calculados no se editan: salen de los parámetros)",
          [("Parámetro", 40), ("Valor", 14), ("Unidad", 10), ("Procedencia", 60)], filas_sup)

    _hoja(wb, "Modelo", "Los cinco KPI de negocio (el resto son métricas auxiliares que los explican)",
          [("Bloque", 18), ("KPI", 7), ("Nombre", 28), ("Pregunta", 32), ("Definición", 80), ("Disponibilidad", 20)],
          [list(m) for m in _MODELO])
    return wb
