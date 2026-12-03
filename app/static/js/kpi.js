/* MTO tornilleria · Pestaña Evaluación (KPI): negocio, hipótesis, rendimiento y supuestos. */
import { $, api, h, mostrarAviso, st } from "./nucleo.js";
import { chipEntrada, kpi, renderFiltros } from "./lineas.js";
import { renderCuerpo } from "./tabla.js";

/* ---------- pestaña Evaluación (KPI bloque 1: potencial de automatización) ---------- */
export const SUPUESTOS_ETIQ = [
  ["filas_mto", "Filas por MTO", "filas", 1], ["proporcion_tornilleria", "Proporción de tornillería", "%", 100],
  ["revisiones_obra", "Revisiones por obra", "rev.", 1], ["t_manual_s", "Tiempo manual por fila limpia", "s", 1],
  ["coste_hora", "Coste laboral", "€/h", 1], ["t_supervision_s", "Supervisión de una fila automatizada", "s", 1],
  ["t_revision_s", "Revisión asistida de una fila pendiente", "s", 1],
  ["coste_info_fila", "Coste de infraestructura", "€/fila", 1],
  ["proporcion_filas_llm", "Filas que usan el LLM", "%", 100], ["coste_fila_llm", "Coste del LLM por fila que lo usa", "€/fila", 1],
  ["latencia_fila_llm_s", "Latencia de una fila que usa el LLM", "ms", 1000],
  ["coste_error", "Coste medio de un error (escenario)", "€", 1]];
// Valores calculados a partir de los parámetros: se muestran en la tabla, sin poder editarse, detrás de sus datos.
export const SUPUESTOS_DERIVADOS = {
  proporcion_tornilleria: [["filas_tornilleria_mto", "Filas de tornillería por MTO", "filas",
    (s) => s.filas_mto * s.proporcion_tornilleria, "Calculado: filas por MTO × proporción de tornillería", 0]],
  revisiones_obra: [["filas_obra", "Filas procesadas por obra", "filas", (s) => s.filas_mto * s.proporcion_tornilleria * s.revisiones_obra,
    "Calculado: filas de tornillería por MTO × revisiones por obra (cada revisión se vuelve a procesar)", 0]],
  t_manual_s: [["horas_manual", "Trabajo manual por obra", "h",
    (s) => s.filas_mto * s.proporcion_tornilleria * s.revisiones_obra * s.t_manual_s / 3600,
    "Calculado: filas procesadas por obra × tiempo manual por fila", 0]],
  coste_hora: [["coste_manual", "Coste manual equivalente por obra", "€",
    (s) => s.filas_mto * s.proporcion_tornilleria * s.revisiones_obra * s.t_manual_s / 3600 * s.coste_hora,
    "Calculado: trabajo manual por obra × coste laboral", 0],
    ["coste_manual_fila", "Coste manual por fila", "€/fila", (s) => s.t_manual_s * s.coste_hora / 3600,
      "Calculado: tiempo manual por fila × coste laboral", 4]],
};
SUPUESTOS_DERIVADOS.coste_fila_llm = [["coste_llm_obra", "Coste del LLM por obra", "€",
  (s) => s.filas_mto * s.proporcion_tornilleria * s.revisiones_obra * s.proporcion_filas_llm * s.coste_fila_llm,
  "Calculado: filas procesadas por obra × filas que usan el LLM × coste por fila", 2]];
export const CLAVE_SUPUESTOS = "mto-kpi-supuestos";
export function supuestosGuardados() {
  try { return JSON.parse(localStorage.getItem(CLAVE_SUPUESTOS) || "{}"); } catch (_) { return {}; }
}
export const eur = (v, d = 0) => `${Number(v).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d })} €`;
export const num = (v, d = 0) => Number(v).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
export const pct = (v, d = 1) => `${num(100 * v, d)} %`;
export async function cargarKpi(recalcular = false) {
  const q = new URLSearchParams({ ...(st.supuestos || {}), ...(recalcular ? { recalcular: "true" } : {}) });
  st.kpi = await api(`/api/runs/${st.run.id}/kpi?${q}`);
}
export async function irAEvaluacion() {
  st.pestana = "evaluacion";
  if (!["negocio", "hipotesis", "rendimiento", "supuestos"].includes(st.subEval)) st.subEval = "negocio";
  if (!st.supuestos) st.supuestos = supuestosGuardados();
  renderFiltros();
  $("#cuerpo").replaceChildren(h("div", { class: "progreso" }, "Midiendo los tres sistemas y las hipótesis sobre este MTO…"));
  try { await cargarKpi(); } catch (e) { mostrarAviso(e.message); return; }
  renderCuerpo();
}
export function vistaEvaluacion() {
  if (!st.kpi) return h("div", { class: "progreso" }, "Midiendo…");
  return { negocio: kpiNegocio, hipotesis: kpiHipotesis, rendimiento: kpiRendimiento, supuestos: kpiSupuestos }[st.subEval || "negocio"]();
}
export function botonVolverAMedir() {
  return h("div", { class: "controles-kpi" }, h("button", { type: "button", class: "btn btn-mini", onclick: async () => {
      try { await cargarKpi(true); renderCuerpo(); } catch (e) { mostrarAviso(e.message); } } }, "Volver a medir"));
}
// Sensibilidad: los dos tiempos sin medir se ajustan aquí mismo (son los que más mueven el resultado).
export function controlSensibilidad() {
  const sup = st.kpi.supuestos;
  let temporizador = null;
  const deslizador = (clave, etq, max) => {
    const salida = h("strong", {}, `${sup[clave]} s`);
    return h("label", { class: "sens" }, etq, h("input", { type: "range", min: "0", max: String(max), step: "1", value: String(sup[clave]),
      oninput: (e) => {
        salida.textContent = `${e.target.value} s`;
        st.supuestos = { ...(st.supuestos || {}), [clave]: Number(e.target.value) };
        clearTimeout(temporizador);
        temporizador = setTimeout(async () => {
          try { localStorage.setItem(CLAVE_SUPUESTOS, JSON.stringify(st.supuestos)); } catch (_) { /* nada */ }
          try { await cargarKpi(); renderCuerpo(); } catch (err) { mostrarAviso(err.message); }
        }, 350);
      } }), salida);
  };
  return h("div", { class: "sensibilidad" }, h("span", { class: "mini-txt suave" }, "Sensibilidad (tiempos sin medir):"),
    deslizador("t_revision_s", "Revisión asistida", sup.t_manual_s), deslizador("t_supervision_s", "Supervisión automática", 30));
}
// Negocio: los KPI 1, 2, 4 y 5 por sistema, legibles en 30 segundos. El resto explica, no compite.
export function kpiNegocio() {
  const k = st.kpi, ss = k.sistemas, sup = k.supuestos;
  const ref = ss[0].obra.coste_manual;
  const barra = (v, max) => h("div", { class: "barra-kpi" }, h("span", { style: `width:${Math.max(0, Math.min(100, 100 * v / max))}%` }));
  const tarjeta = (x) => h("section", { class: `kpi-sistema ${x.sistema === st.run.sistema ? "kpi-actual" : ""}` },
    h("h3", {}, h("code", {}, x.id), " ", x.nombre, h("span", { class: "suave" }, ` · ${x.lema}`)),
    h("div", { class: "kpi-bloque" },
      h("div", { class: "kpi-etq" }, `1 · Automatización ${x.automatizacion_tipo}`),
      h("div", { class: "big-kpi" }, pct(x.cobertura_fila)),
      h("div", { class: "mini-txt suave" }, `${x.filas_resueltas}/${x.filas} filas completas · ${x.componentes_resueltos}/${x.componentes} componentes resueltos · `,
        `${x.componentes_exportables}/${x.componentes} exportables`),
      x.hipotesis_pendientes.length ? h("div", { class: "mini-txt suave" }, "Depende de hipótesis sin confirmar: ",
        ...x.hipotesis_pendientes.map((id) => chipEntrada(id))) : null),
    h("div", { class: "kpi-bloque" },
      h("div", { class: "kpi-etq" }, "2 · Ahorro económico por obra"),
      h("div", { class: "big-kpi" }, eur(x.obra.ahorro_asistido, 2)),
      barra(x.obra.ahorro_asistido, ref),
      h("div", { class: "mini-txt suave" }, `−${pct(x.obra.reduccion_tiempo)} de tiempo humano (${num(x.obra.horas_liberadas)} h)`)),
    h("div", { class: "kpi-bloque" },
      h("div", { class: "kpi-etq" }, "4 · Riesgo real"), h("div", { class: "kpi-pend" }, "Sin evaluar"),
      h("div", { class: "mini-txt suave" }, "Tasa de error silencioso: requiere resultados verificados")));
  const inc = ss.slice(1).map((x, i) => h("div", { class: "dato-kpi" }, h("span", {}, `${ss[i].id} → ${x.id}`),
    h("strong", {}, `${x.incremental.ahorro_asistido >= 0 ? "+" : ""}${eur(x.incremental.ahorro_asistido)}/obra`),
    h("small", {}, `${signo(x.filas_resueltas - ss[i].filas_resueltas)} filas completas en este MTO`)));
  return h("div", { class: "vista-kpi" }, botonVolverAMedir(),
    h("div", { class: "kpi-sistemas" }, ss.map(tarjeta)),
    h("section", { class: "resumen-kpi" }, h("h3", {}, "Decisión incremental"), h("div", { class: "datos-kpi" }, ...inc),
      h("p", { class: "mini-txt suave" }, `El ahorro usa tiempos de supervisión (${sup.t_supervision_s} s) y de revisión asistida `,
        `(${sup.t_revision_s} s) estimados, no medidos.`)),
    controlSensibilidad(),
    simuladorRiesgo(),
    h("p", { class: "mini-txt suave" }, "Un sistema que completa más componentes sin completar más filas no ahorra en este modelo, ",
      "pero reduce la carga pendiente (ver Rendimiento). El ahorro no incluye integración ni mantenimiento."));
}
// KPI 5 · Beneficio ajustado al riesgo (simulado): ahorro − coste del sistema − errores × coste medio del error.
// Los errores y su coste se fijan en el simulador de Negocio; Rendimiento usa los mismos.
export function simRiesgo() {
  st.simRiesgo = st.simRiesgo || { coste: st.kpi.supuestos.coste_error, errores: Object.fromEntries(st.kpi.sistemas.map((x) => [x.id, 0])) };
  return st.simRiesgo;
}
export const costeErrores = (y) => (simRiesgo().errores[y.id] || 0) * simRiesgo().coste;
export const beneficioFinal = (y) => y.obra.beneficio_antes_errores - costeErrores(y);
export function simuladorRiesgo() {
  const k = st.kpi, ss = k.sistemas;
  const x = simRiesgo();
  const salida = h("div", { class: "datos-kpi" });
  const calcular = () => {
    const filas = ss.map((y) => ({ y, costeErr: costeErrores(y), b: beneficioFinal(y) }));
    const mejor = Math.max(...filas.map((f) => f.b));
    salida.replaceChildren(...filas.map((f) => h("div", { class: `dato-kpi ${f.b === mejor ? "dato-mejor" : ""}` },
      h("span", {}, f.y.id), h("strong", {}, eur(f.b, 2)), h("small", {}, `coste de errores ${eur(f.costeErr, 2)}`))),
      h("div", { class: "dato-kpi" }, h("span", {}, "Mayor beneficio"), h("strong", {}, filas.filter((f) => f.b === mejor).map((f) => f.y.id).join(" y "))));
  };
  const entrada = (etq, valor, fijar) => h("label", {}, etq, h("input", { type: "number", min: "0", step: "any", value: String(valor),
    oninput: (e) => { fijar(Number(e.target.value) || 0); calcular(); } }));
  calcular();
  return h("section", { class: "simulador sim-riesgo" },
    h("h3", {}, "5 · Beneficio ajustado al riesgo", h("span", { class: "suave" }, " · simulación por obra; los errores no son observados")),
    // Errores de cada sistema encima de su resultado; el coste por error, en la cuarta columna (encima de «Mayor beneficio»).
    h("div", { class: "sim-campos" }, ...ss.map((y) => entrada(`Errores por obra en ${y.id}`, x.errores[y.id] || 0, (v) => { x.errores[y.id] = v; })),
      entrada("Coste medio por error (€)", x.coste, (v) => { x.coste = v; })),
    salida,
    h("p", { class: "mini-txt suave" }, "Beneficio = ahorro asistido − coste del sistema (infraestructura + LLM) − errores × coste medio. ",
      "El sistema que más automatiza no tiene por qué ser el que más valor aporta."));
}
// Rendimiento: KPI 3 (coste y latencia de 1.000 filas) y diagnóstico técnico.
export function kpiRendimiento() {
  const k = st.kpi, ss = k.sistemas, sup = k.supuestos;
  const fila = (etq, f, ayuda) => h("tr", {}, h("td", {}, etq, ayuda ? h("div", { class: "mini-txt suave" }, ayuda) : null),
    ...ss.map((x) => h("td", {}, f(x))));
  const grupo = (t) => h("tr", { class: "grupo-principal" }, h("td", { colspan: "4" }, t));
  const seccion = (t, sub) => h("tr", { class: "grupo-seccion" }, h("td", { colspan: "4" }, t, h("span", { class: "suave" }, ` · ${sub}`)));
  return h("div", { class: "vista-kpi" }, botonVolverAMedir(),
    h("div", { class: "tabla-wrap" }, h("table", { class: "lineas tabla-kpi", "aria-label": "Rendimiento" },
      h("thead", {}, h("tr", {}, h("th", {}, "Indicador"), ...ss.map((x) => h("th", {}, `${x.id} · ${x.nombre}`)))),
      h("tbody", {},
        // ---- 1. Lo medido sobre el MTO cargado
        seccion(`Este MTO (${ss[0].filas} filas)`, "medido sobre la carga"),
        grupo("3 · Eficiencia del servicio"),
        fila("Latencia de este MTO", (x) => `${num(1000 * x.latencia_fila_s, 3)} ms por fila`, "Una ejecución pequeña: no sirve para comparar sistemas"),
        fila("Llamadas al LLM necesarias en este MTO", (x) => `${x.llamadas_segmentacion + x.llamadas_fragmento} `
          + `(${x.llamadas_segmentacion} filas sin separar · ${x.llamadas_fragmento} fragmentos) en ${x.filas_requieren_llm} filas`,
          "Esté o no activo el LLM"),
        fila("Coste de API LLM de este MTO (llamadas necesarias)", (x) => h("strong", {}, eur(x.coste_llm_llamadas_mto, 4)),
          `Llamadas × coste medio por llamada (${eur(k.coste_por_llamada.segmentacion, 6)} fila sin separar · `
          + `${eur(k.coste_por_llamada.fragmento, 6)} fragmento)`),
        grupo("Carga de revisión pendiente"),
        fila("Componentes pendientes", (x) => String(x.carga.componentes_pendientes)),
        fila("Atributos pendientes", (x) => String(x.carga.atributos_pendientes)),
        fila("Incidencias bloqueantes", (x) => String(x.carga.incidencias_bloqueantes)),
        fila("Filas pendientes de intervención", (x) => String(x.carga.filas_pendientes)),
        grupo("Resultado económico"),
        fila("Ahorro asistido", (x) => eur(x.mto.ahorro_asistido, 2), "Sobre las filas del MTO, sin proyectar"),
        fila("Beneficio en este MTO", (x) => h("strong", {}, eur(x.beneficio_mto_real, 2)),
          "Ahorro asistido − coste del sistema con las llamadas reales al LLM"),
        // ---- 2. Proyección a la obra con los supuestos
        seccion(`Extrapolado a la obra (${num(k.filas_obra)} filas)`, "automatización del MTO aplicada a la obra, con los supuestos"),
        grupo("3 · Eficiencia del servicio"),
        fila("Latencia media por fila", (x) => x.latencia_obra_fila_s == null ? "—" : h("span", {},
          h("strong", {}, `${num(1000 * x.latencia_obra_fila_s, 3)} ms por fila`),
          h("div", { class: "mini-txt suave" }, `(${num(1000 * x.benchmark_fila_s, 3)} ms · ${num(1000 * sup.latencia_fila_llm_s, 0)} ms)`)),
          `${pct(1 - sup.proporcion_filas_llm, 0)} de las filas sin LLM (benchmark de ${num(ss[0].benchmark_filas || 1000)} filas del MTO) `
          + `· ${pct(sup.proporcion_filas_llm, 0)} con LLM (latencia medida por fila)`),
        grupo("Coste del sistema"),
        fila("Infraestructura", (x) => eur(x.obra.coste_infraestructura), "Servidor, almacenamiento y mantenimiento del sistema"),
        fila("API del LLM (estimado)", (x) => eur(x.obra.coste_llm, 2), `${pct(sup.proporcion_filas_llm, 0)} de las filas de la obra × ${eur(sup.coste_fila_llm, 6)} por fila (ver Supuestos)`),
        fila("Total que se resta del ahorro", (x) => h("strong", {}, eur(x.obra.coste_informatico, 2))),
        grupo("Ahorro"),
        fila("Tiempo humano restante", (x) => `${num(x.obra.horas_humanas)} h`, `De ${num(ss[0].obra.horas_manual)} h manuales`),
        fila("Horas liberadas", (x) => `${num(x.obra.horas_liberadas)} h`),
        fila("Beneficio antes de errores", (x) => eur(x.obra.beneficio_antes_errores, 2)),
        fila("Beneficio final", (x) => h("strong", {}, eur(beneficioFinal(x), 2)),
          `Beneficio antes de errores − errores × ${eur(simRiesgo().coste, 2)} (simulación de Negocio: `
          + `${ss.map((y) => `${(simRiesgo().errores[y.id] || 0).toLocaleString("es-ES", { maximumFractionDigits: 2 })} en ${y.id}`).join(", ")})`)))));
}
export function kpiHipotesis() {
  const k = st.kpi, sup = k.supuestos;
  st.perfilAbl = st.perfilAbl || "introduccion";
  const perfilDe = (x) => x.perfiles[st.perfilAbl === "introduccion" ? x.introduccion : st.perfilAbl];
  const filas = k.hipotesis.flatMap((x) => {
    const pf = perfilDe(x);
    const cabecera = h("td", {}, chipEntrada(x.id), " ", x.titulo, h("div", { class: "mini-txt suave" }, `${x.estado} · ${x.nivel} · ${x.sistemas.map((n) => `S${n}`).join(", ")}`));
    if (!pf) return [h("tr", {}, cabecera, h("td", { colspan: "4", class: "suave" }, `No autorizada en el ${st.perfilAbl.replace("S", "Sistema ")}`))];
    const equilibrio = pf.aplicaciones === 0 ? "No evaluable"
      : pf.error_max_asistido == null ? "—" : pct(pf.error_max_asistido, 4);
    const principal = h("tr", {}, cabecera,
      h("td", {}, signo(pf.delta.filas)),
      h("td", {}, eur(pf.ahorro_asistido)),
      h("td", {}, equilibrio),
      h("td", {}, pf.aplicaciones ? h("button", { type: "button", class: "btn btn-mini", onclick: () => simularHipotesis(x, pf) }, "Simular") : null));
    return [principal];
  });
  const chipsCoste = [10, 100, 1000, 10000].map((v) => h("button", { type: "button",
    class: `chip ${sup.coste_error === v ? "chip-sistema" : "chip-neutro"}`, onclick: async () => {
      st.supuestos = { ...(st.supuestos || {}), coste_error: v };
      try { localStorage.setItem(CLAVE_SUPUESTOS, JSON.stringify(st.supuestos)); } catch (_) { /* nada */ }
      try { await cargarKpi(); renderCuerpo(); } catch (e) { mostrarAviso(e.message); } } }, eur(v)));
  const perfiles = [["introduccion", "Sistema donde se introduce"], ["S1", "Sistema 1"], ["S2", "Sistema 2"], ["S3", "Sistema 3"]].map(([id, txt]) =>
    h("button", { type: "button", class: `chip ${st.perfilAbl === id ? "chip-sistema" : "chip-neutro"}`,
      onclick: () => { st.perfilAbl = id; renderCuerpo(); } }, txt));
  return h("div", { class: "vista-kpi" }, botonVolverAMedir(),
    h("p", { class: "mini-txt" }, "Contribución de cada hipótesis a los mismos KPI de negocio: cada sistema que la autoriza, con y sin ella. ",
      "Un ahorro de cero (HYP06) significa que el modelo actual no lo cuantifica, no que la hipótesis no valga: puede completar ",
      "componentes sin desbloquear filas. Las hipótesis interactúan: sus ahorros no se suman."),
    h("div", { class: "controles-kpi" }, h("span", { class: "mini-txt suave" }, "Perfil de la ablación:"), ...perfiles),
    h("div", { class: "controles-kpi" }, h("span", { class: "mini-txt suave" }, "Coste medio de un error (escenario):"), ...chipsCoste),
    h("div", { class: "tabla-wrap" }, h("table", { class: "lineas tabla-kpi", "aria-label": "Beneficio marginal por hipótesis" },
      h("thead", {}, h("tr", {}, ["Hipótesis", "Filas adicionales", "Ahorro incremental por obra",
        `Error de equilibrio (${eur(sup.coste_error)} por error)`, ""].map((c) => h("th", {}, c)))),
      h("tbody", {}, filas))),
    simuladorViabilidad());
}
export const signo = (v) => (v > 0 ? `+${v}` : String(v));
// Simulador de viabilidad de una hipótesis (modelo del bloque 2: B = A − C − N·p·L).
export function simularHipotesis(x, pf) {
  const sup = st.kpi.supuestos;
  // Segundos ahorrados por aplicación = ahorro marginal asistido repartido entre sus aplicaciones (mismo p*).
  const n = Math.round(pf.aplicaciones_obra);
  const seg = n > 0 ? +(pf.ahorro_asistido * 3600 / sup.coste_hora / n).toFixed(2) : 0;
  st.sim = { hip: `${x.id} · S${pf.sistema}`, n: n || 0, l: sup.coste_error, ch: sup.coste_hora,
    c: +(pf.coste_incremental || 0).toFixed(2), seg, p: 0.1 };
  renderCuerpo();
  const el = document.getElementById("simulador"); if (el) el.scrollIntoView({ block: "start", behavior: "smooth" });
}
export function simuladorViabilidad() {
  const sup = st.kpi.supuestos;
  st.sim = st.sim || { hip: null, n: 5000, l: 100, ch: sup.coste_hora, c: 0, seg: 60, p: 0.1 };
  const x = st.sim;
  const salida = h("div", { class: "sim-salida" });
  const calcular = () => {
    const ahorro = x.n * x.seg * x.ch / 3600, coste = x.n * (x.p / 100) * x.l, neto = ahorro - x.c - coste;
    const pmax = x.n > 0 && x.l > 0 ? Math.max(0, (ahorro - x.c) / (x.n * x.l)) : null;
    salida.replaceChildren(
      h("div", {}, "Ahorro laboral", h("strong", {}, eur(ahorro, 2))),
      h("div", {}, "Errores esperados", h("strong", {}, num(x.n * x.p / 100, 2))),
      h("div", {}, "Coste esperado de errores", h("strong", {}, eur(coste, 2))),
      h("div", {}, "Error máximo de equilibrio", h("strong", {}, pmax == null ? "—" : pct(pmax, 4))),
      h("div", { class: neto >= 0 ? "sim-ok" : "sim-mal" }, "Beneficio neto esperado", h("strong", {}, eur(neto, 2)),
        h("span", {}, neto >= 0 ? "El ahorro cubre el riesgo" : "El riesgo económico supera el ahorro")));
  };
  const campo = (clave, etq, paso) => h("label", {}, etq, h("input", { type: "number", step: paso, min: "0", value: String(x[clave]),
    oninput: (e) => { x[clave] = Number(e.target.value) || 0; calcular(); } }));
  calcular();
  return h("section", { class: "simulador", id: "simulador" },
    h("h3", {}, "Simulador de viabilidad", x.hip ? h("span", { class: "suave" }, ` · ${x.hip}`) : null),
    h("div", { class: "sim-campos" }, campo("n", "Aplicaciones previstas", "1"), campo("seg", "Segundos ahorrados por aplicación", "1"),
      campo("ch", "Coste laboral (€/h)", "0.01"), campo("c", "Coste incremental (€)", "1"),
      campo("l", "Coste por error (€)", "1"), campo("p", "Tasa de error hipotética (%)", "0.001")),
    salida,
    h("p", { class: "mini-txt suave" }, "La viabilidad económica no sustituye la autorización técnica ni la del cliente."));
}
export function kpiSupuestos() {
  const k = st.kpi, sup = k.supuestos;
  let temporizador = null;
  const actuales = () => ({ ...sup, ...(st.supuestos || {}) });
  // Los calculados se actualizan al momento con los valores escritos; el resto de KPI, al recalcular en el servidor.
  const refrescarDerivados = () => Object.values(SUPUESTOS_DERIVADOS).flat().forEach(([id, , unidad, f, , dec]) => {
    const celda = document.getElementById(`derivado-${id}`);
    if (celda) celda.textContent = textoDerivado(f(actuales()), unidad, dec);
  });
  const textoDerivado = (v, unidad, dec) => (unidad === "€" || unidad === "€/fila" ? eur(v, dec) : `${num(v, dec)} ${unidad}`);
  const aplicar = () => { refrescarDerivados(); clearTimeout(temporizador); temporizador = setTimeout(async () => {
    try { localStorage.setItem(CLAVE_SUPUESTOS, JSON.stringify(st.supuestos)); } catch (_) { /* sin almacenamiento */ }
    try { await cargarKpi(); } catch (e) { mostrarAviso(e.message); }
  }, 400); };
  const filaParametro = ([clave, etq, unidad, factor]) => h("tr", {},
    h("td", {}, etq), h("td", {}, h("input", { type: "number", min: "0", step: "any", class: "in-supuesto", name: clave,
      value: String(+(sup[clave] * factor).toFixed(6)),
      oninput: (e) => { st.supuestos = { ...(st.supuestos || {}), [clave]: Number(e.target.value) / factor }; aplicar(); } }),
      " ", unidad),
    h("td", { class: "suave" }, k.procedencia[clave]));
  const filaDerivada = ([id, etq, unidad, f, formula, dec]) => h("tr", { class: "fila-derivada" },
    h("td", {}, etq), h("td", { id: `derivado-${id}` }, h("strong", {}, textoDerivado(f(actuales()), unidad, dec))),
    h("td", { class: "suave" }, formula));
  return h("div", { class: "vista-kpi" },
    h("div", { class: "tabla-wrap" }, h("table", { class: "lineas tabla-kpi" },
      h("thead", {}, h("tr", {}, h("th", {}, "Parámetro"), h("th", {}, "Valor"), h("th", {}, "Procedencia"))),
      h("tbody", {}, SUPUESTOS_ETIQ.flatMap((p) => [filaParametro(p), ...(SUPUESTOS_DERIVADOS[p[0]] || []).map(filaDerivada)])))),
    h("button", { type: "button", class: "btn", onclick: async () => {
      st.supuestos = {}; try { localStorage.removeItem(CLAVE_SUPUESTOS); } catch (_) { /* nada */ }
      await cargarKpi(); renderCuerpo(); } }, "Restablecer valores iniciales"));
}
