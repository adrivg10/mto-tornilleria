/* MTO tornilleria · Filtros, recarga y tabla de líneas agrupada por set. */
import { $, AYUDA_GRUPO_GR, CLASE_MODALIDAD, ETIQ_MODALIDAD, ETIQ_RETENIDA_RFQ, MARCA_SIN_CALIDAD, SIN_ACABADO, SIN_DETERMINAR, celdaVacia, etiquetaHipotesis, h, mostrarAviso, st } from "./nucleo.js";
import { cargarLineas, renderCab, renderFiltros, tablaReglas, vistaCatalogos } from "./lineas.js";
import { vistaEvaluacion } from "./kpi.js";
import { vistaHipotesis, vistaPoliticas } from "./referencia.js";
import { badgeAviso, chipMotivo, panelLinea, seleccionar } from "./panel.js";

export function filtrarMotivo(cat) {
  st.motivo = cat;
  recargar();
}
export function limpiarFiltros() {
  st.motivo = ""; st.atributo = ""; st.q = "";
  recargar();
}

// Recarga la lista. El campo de busqueda no se re-renderiza para no perder el foco al escribir.
export async function recargar({ conFiltros = true } = {}) {
  try {
    await cargarLineas();
    renderCab();
    if (conFiltros) renderFiltros();
    renderCuerpo();
  } catch (e) {
    mostrarAviso(e.message);
  }
}

export function renderCuerpo() {
  const hayPanel = !!st.linea;
  const layout = h("div", { class: `lineas-layout ${hayPanel ? "con-panel" : ""}` },
    h("div", {}, ({ reglas: tablaReglas, catalogos: vistaCatalogos, hipotesis: vistaHipotesis,
      politicas: vistaPoliticas, evaluacion: vistaEvaluacion }[st.pestana] || tablaLineas)()),
    hayPanel ? panelLinea() : null,
  );
  const cuerpo = $("#cuerpo");
  cuerpo.replaceChildren(layout);
}

export function tablaLineas() {
  const cabeceras = ["Item", "Nombre", "Material", "Calidad", "Medida", "Longitud", "Norma", "Acabado", "Cant.", "Estado", "Motivos"];
  const filas = filasAgrupadas(st.lineas, cabeceras.length);
  let cuerpoTabla;
  if (filas.length === 0) {
    cuerpoTabla = h("tbody", {}, h("tr", {}, h("td", { colspan: String(cabeceras.length) },
      h("div", { class: "vacio-tabla" }, vacioTexto(),
        (st.motivo || st.atributo || st.q) ? h("div", {}, h("button", { type: "button", class: "btn", onclick: limpiarFiltros }, "Quitar filtros")) : null))));
  } else {
    cuerpoTabla = h("tbody", {}, filas);
  }
  return h("div", { class: "tabla-wrap" },
    h("table", { class: "lineas", "aria-label": "Líneas del MTO" },
      h("thead", {}, h("tr", {}, cabeceras.map((c) => h("th", { scope: "col" }, c)))),
      cuerpoTabla));
}

// Los componentes de un set en revisión se muestran juntos bajo su item (una cabecera por set).
export function filasAgrupadas(lineas, ncols) {
  const porItem = new Map();
  for (const l of lineas) {
    if (l.estado_set !== "EN_REVISION") continue;
    const k = String(l.item_origen);
    if (!porItem.has(k)) porItem.set(k, []);
    porItem.get(k).push(l);
  }
  const hechos = new Set();
  const out = [];
  for (const l of lineas) {
    const k = String(l.item_origen);
    const grupo = l.estado_set === "EN_REVISION" ? porItem.get(k) : null;
    if (!grupo || grupo.length < 2) { out.push(filaLinea(l)); continue; }
    if (hechos.has(k)) continue;
    hechos.add(k);
    out.push(h("tr", { class: "grupo-set", "data-grupo-item": k },
      h("td", { colspan: String(ncols) },
        h("strong", {}, `Item ${k}`), " ",
        h("span", { class: "chip chip-rev chip-mini" }, "Set en revisión"),
        h("span", { class: "suave" }, ` · ${grupo.length} componentes`))));
    grupo.forEach((c) => out.push(filaLinea(c, true)));
  }
  return out;
}

// La cola de revision incluye las lineas de sets en revision (componentes RESUELTA retenidos).
// Es suma de conteos que ya trae el API; el estado de cada set no se calcula aqui.
export function contarRevision(res) {
  if (res.lineas_set_en_revision !== undefined) return res.lineas_set_en_revision;
  return (res.en_revision || 0) + (res.lineas_retenidas_rfq || 0);
}

export function vacioTexto() {
  const res = st.run.resumen;
  if (st.motivo || st.atributo || st.q) return "Ninguna línea coincide con los filtros.";
  if (st.vista === "revision") return contarRevision(res) === 0 ? "No quedan líneas en revisión. Ya puede exportar la RFQ." : "No hay líneas en esta vista.";
  if (st.vista === "resueltas") return "Todavía no hay líneas resueltas. Revise la cola de revisión.";
  return "Esta carga no tiene líneas.";
}

export function filaLinea(l, enGrupo = false) {
  const seleccionada = st.linea && st.linea.linea_id === l.linea_id;
  const supuesto = (attr) => {
    const t = l.traza.atributos && l.traza.atributos[attr];
    const flags = t && t.flags ? t.flags.filter((f) => f !== "EDITADO_HUMANO") : [];
    return flags.length ? flags.join("; ") : null;
  };
  const celda = (attr, valor, extra = "") => {
    const s = supuesto(attr);
    if (valor === null || valor === undefined) return h("td", { class: extra }, celdaVacia());
    if (valor === "") return h("td", { class: extra }, celdaVacia());
    return h("td", { class: extra }, s ? h("span", { class: "supuesto", title: `Supuesto: ${s}` }, String(valor)) : String(valor));
  };
  const estado = l.validado_por_humano
    ? h("span", { class: "chip chip-val chip-mini" }, "Validada por persona")
    : l.estado === "RESUELTA"
      ? h("span", { class: "chip chip-ok chip-mini" }, "Resuelta")
      : h("span", { class: "chip chip-rev chip-mini" }, "En revisión");
  if (l.validado_sin_calidad) estado.append(" ", h("span", { class: "chip chip-val-sin-cal chip-mini" }, MARCA_SIN_CALIDAD));
  estado.append(" ", h("span", { class: `chip chip-mini ${CLASE_MODALIDAD[l.modalidad]}`, "data-modalidad": l.modalidad },
    ETIQ_MODALIDAD[l.modalidad]));
  // Componente resuelto que no va a la RFQ porque su set sigue en revisión (estado_set del API).
  if (l.estado_set === "EN_REVISION" && l.estado === "RESUELTA") estado.append(" ", ETIQ_RETENIDA_RFQ());
  const motivos = h("div", { class: "motivos-celda" },
    (l.motivos_detalle || []).map((d) => chipMotivo(d)),
    l.editada ? h("span", { class: "chip chip-neutro chip-mini", title: "Ha sido editada por una persona" }, "Editada") : null,
    (l.hipotesis_aplicadas || []).map((hip) => h("span", {
      class: "chip chip-mini chip-hip", title: hip.interpretacion, "data-hip": hip.id,
    }, etiquetaHipotesis(hip))),
  );
  // Avisos de validacion de norma: informativos, nunca envian la linea a revision; estilo propio (no es un motivo).
  const avisos = (l.avisos_detalle || []).length
    ? h("div", { class: "avisos-celda" }, l.avisos_detalle.map((a) => badgeAviso(a)))
    : null;
  // Calidad con su grupo: solo visualizacion; el grupo nunca edita la calidad.
  const calidadTd = celda("calidad", l.calidad);
  if (l.calidad && l.grupo_calidad) {
    calidadTd.append(h("span", { class: "suave grupo-calidad", "data-grupo": l.grupo_calidad,
      title: l.grupo_calidad === "GR" ? AYUDA_GRUPO_GR : `Grupo de equivalencia ${l.grupo_calidad}` },
    ` · ${l.grupo_calidad}`));
  }
  // Norma: si la norma pedida difiere de la normalizada, se muestra junto a ella.
  const normaTd = celda("norma", l.norma);
  if (l.norma && l.norma_original && l.norma_original !== l.norma) {
    normaTd.append(h("span", { class: "suave norma-pedida", title: "Norma pedida en el MTO antes de normalizar" },
      ` (pedido: ${l.norma_original})`));
  }
  return h("tr", {
    tabindex: "0", "aria-selected": seleccionada ? "true" : "false", "data-linea": l.linea_id,
    class: enGrupo ? "en-grupo-set" : null,
    onclick: () => seleccionar(l.linea_id),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); seleccionar(l.linea_id); } },
  },
    h("td", { class: "num" }, enGrupo ? h("span", { class: "suave", title: `Componente del set del item ${l.item_origen}` }, "↳") : String(l.item_origen)),
    celda("nombre", l.nombre),
    celda("material", l.material),
    calidadTd,
    celda("medida", l.medida),
    celda("longitud", l.longitud),
    normaTd,
    l.acabado === null || l.acabado === undefined
      ? h("td", {}, l.estado_acabado === "ALCANCE_AMBIGUO"
        ? h("span", { class: "chip chip-incert chip-mini" }, SIN_DETERMINAR) : celdaVacia())
      : l.acabado === "" ? h("td", {}, h("span", { class: "suave" }, SIN_ACABADO)) : celda("acabado", l.acabado),
    h("td", { class: "num" }, l.cantidad === null || l.cantidad === undefined ? celdaVacia() : String(l.cantidad)),
    h("td", {}, estado),
    h("td", {}, motivos, avisos));
}

// Modalidad, hipotesis aplicadas y no autorizadas, y causas de retencion en la RFQ (en el panel de la linea).
