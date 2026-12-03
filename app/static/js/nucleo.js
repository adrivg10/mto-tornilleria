/* MTO tornilleria · Constantes de pantalla, estado, utilidades DOM y API. */
import { verRegla } from "./dialogos.js";
import { ruta } from "./carga.js";
import { casoDe, resolverRegla } from "./lineas.js";

export const ATRIBUTOS = [
  ["nombre", "Nombre"], ["material", "Material"], ["calidad", "Calidad"], ["medida", "Medida"],
  ["longitud", "Longitud"], ["norma", "Norma"], ["acabado", "Acabado"],
];
export const ETIQ_CAMPO = Object.fromEntries([...ATRIBUTOS, ["cantidad", "Cantidad"]]);
export const ETIQ_ATRIBUTO_FILTRO = { ...ETIQ_CAMPO, segmentacion: "Separación de la fila" };
export const ETIQ_CATEGORIA = {
  FALTA_DATO_MTO: "Falta dato en MTO", INCOHERENCIA: "Incoherencia", INCERTIDUMBRE_SISTEMA: "Incertidumbre del sistema",
};
export const ETIQ_COMPONENTE = { DETERMINISTA: "Reglas", LLM: "Modelo (LLM)", HUMANO: "Persona" };
// Descriptor conservado como evidencia y su contraste con la norma escrita.
export const ETIQ_DESCRIPTOR = { COMPATIBLE: "compatible con", INCOMPATIBLE: "no compatible con" };
export const textoDescriptor = (d) => (ETIQ_DESCRIPTOR[d.resultado]
  ? `«${d.texto}» · ${ETIQ_DESCRIPTOR[d.resultado]} ${d.cita || d.norma}`
  : `«${d.texto}» · no verificado (la norma no define esta geometría o no está en la base)`);
// H04.01.b: texto de la confirmacion para validar sin calidad y de la marca en la linea.
export const TEXTO_SIN_CALIDAD_CHECK = "Confirmo que esta línea se crea sin calidad";
export const MARCA_SIN_CALIDAD = "Validado por humano sin calidad";
export const AYUDA_GRUPO_GR = "GR = calidad fuera de la tabla; no implica equivalencia";
export const SIN_DETERMINAR = "Sin determinar";
export const SIN_ACABADO = "Sin acabado";
export const SIN_LEER = "—";
// Estado interno del acabado de la traza (campo estado_acabado). null = no leido (ejecucion guardada u otra causa).
export const ETIQ_ESTADO_ACABADO = {
  EXPLICITO: ["Explícito", "EXPLICITO"],
  NO_ESPECIFICADO: ["No especificado (blanco válido)", "NO_ESPECIFICADO"],
  ALCANCE_AMBIGUO: ["Alcance ambiguo en el set → revisión", "ALCANCE_AMBIGUO"],
};
export const VALOR_SIN_ACABADO = "__SIN_ACABADO__"; // opcion del selector que se envia como ""
export const VISTAS = [["todas", "Todas"], ["revision", "Cola de revisión"], ["resueltas", "Resueltas"]];
export const ID_RE = /^#\/carga\/([0-9a-f]{32})$/;

export const st = {
  run: null, lineas: [], linea: null, set: null, vista: "todas", pestana: "lineas", reglas: null, reglaFoco: null, qRegla: "", catalogos: null, qCat: "", motivo: "", atributo: "", q: "", ocupado: false,
  sistema: 3,   // sistema con el que se procesa la proxima carga (por defecto 3)
};
// Sistemas, modalidad e hipotesis. Lemas y nombres llegan del API; aqui solo textos de pantalla.
export const SISTEMAS_UI = [
  { n: 1, lema: "Base", alcance: "listo para producción" },
  { n: 2, lema: "Ampliado", alcance: "+ convenciones por validar" },
  { n: 3, lema: "Extendido", alcance: "+ hipótesis por validar" },
];
// Se explica UNA vez, en el selector de sistema: el resto de la interfaz solo muestra el sistema activo.
export const TEXTO_SISTEMA_3 = "El Sistema 1 es la base: solo conocimiento verificado, apto para producción. Los Sistemas 2 y 3 " +
  "suben un nivel de inferencia cada uno; el cliente debe validarlo (shadow, canary supervisado) antes de usarlo en producción.";
export const ETIQ_MODALIDAD = { AUTOMATICA: "Automática", MANUAL: "Manual", MANUAL_EXCEPCIONAL: "Manual excepcional",
  PENDIENTE: "Pendiente" };
export const CLASE_MODALIDAD = { AUTOMATICA: "chip-ok", MANUAL: "chip-val", MANUAL_EXCEPCIONAL: "chip-exc", PENDIENTE: "chip-rev" };
export const etiquetaHipotesis = (hip) => `${hip.id} · ${hip.nivel}`;
// Etiquetas de las marcas que llegan en crudo desde el servidor.
export const ETIQ_MARCA = { ACEPTADO_EN_SET: "aceptado en set" };
// Texto del chip de un componente retenido (el estado lo da el API, aqui solo se pinta).
export const TEXTO_RETENIDA_RFQ = "set en revisión · no va a la RFQ";
export const ETIQ_RETENIDA_RFQ = () => h("span", { class: "chip chip-rev chip-mini retenida-rfq" }, TEXTO_RETENIDA_RFQ);

/* ---------- utilidades DOM ---------- */
export const $ = (s, r = document) => r.querySelector(s);
export function h(tag, attrs, ...hijos) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of hijos.flat()) {
    if (c === null || c === undefined || c === false) continue;
    n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return n;
}
export const vacio = (v) => v === null || v === undefined || v === "";
export const celdaVacia = () => h("span", { class: "muted-dash", title: "Sin valor" }, "—");
// acabado "" = la fila no indica acabado. acabado null: "Sin determinar" solo con alcance ambiguo en el set
// (ALCANCE_AMBIGUO); en otro caso (no leido, ejecucion guardada) "—".
export const textoAcabado = (v, estado) => {
  if (v === null || v === undefined) return estado === "ALCANCE_AMBIGUO" ? SIN_DETERMINAR : SIN_LEER;
  return v === "" ? SIN_ACABADO : String(v);
};
// Fuente real de una regla (Cliente, Norma técnica, Diseño propio, Hipótesis, Mixta), del catálogo de reglas.
export function reglaDe(id) {
  if (!st.reglas) return null;
  return st.reglas.find((r) => r.regla === resolverRegla(id)) || null;
}
export function etiquetaFuente(f) {
  if (f.tipo_fuente_etiqueta) return f.tipo_fuente_etiqueta;
  if (f.fuentes) return f.fuentes.join(" · ");
  const r = casoDe(f.regla) || reglaDe(f.regla);
  return r ? r.tipo_fuente_etiqueta || (r.fuentes || []).join(" · ") : "";
}
export const CLAVE_FUENTE = { "Cliente": "CLIENTE", "Norma técnica": "NORMA_TECNICA", "Mixta": "MIXTA",
  "Diseño propio": "DISENO_PROPIO", "Convención propuesta": "HIPOTESIS" };
export const CLASE_FUENTE = { CLIENTE: "fuente-regla", NORMA_TECNICA: "fuente-norma", MIXTA: "fuente-norma",
  HIPOTESIS: "fuente-hipotesis", DISENO_PROPIO: "fuente-propio" };
export function badgeFuente(f) {
  if (f.fuentes) return h("span", {}, f.fuentes.map((x) => h("span", {
    class: `chip chip-neutro chip-mini badge-fuente ${CLASE_FUENTE[CLAVE_FUENTE[x]] || ""}` }, x)));
  const r = f.tipo_fuente ? f : casoDe(f.regla) || reglaDe(f.regla) || {};
  return h("span", { class: `chip chip-neutro chip-mini badge-fuente ${CLASE_FUENTE[r.tipo_fuente] || ""}`,
    title: r.referencia || "" }, etiquetaFuente(r.tipo_fuente ? r : f) || "—");
}
// Enlace a una regla de la pestaña «Reglas» (tabla común). El id «§n:detalle» lleva a la sección §n.
export function enlaceRegla(f) {
  const r = casoDe(f.regla) || reglaDe(f.regla) || {};
  const fuente = etiquetaFuente(r) || "";
  const visible = resolverRegla(f.regla);
  return h("button", {
    type: "button", class: `chip chip-neutro chip-mini badge-fuente enlace-regla ${CLASE_FUENTE[r.tipo_fuente] || ""}`,
    "data-regla": f.regla,
    "aria-label": fuente ? `${visible} · ${fuente}` : visible,
    title: `${r.titulo || visible}${fuente ? ` · ${fuente}` : ""} · pulse para ver la explicación de la regla`,
    onclick: (e) => { e.stopPropagation(); verRegla(f.regla); },
  }, visible);
}

export function anunciar(texto) { $("#estado").textContent = texto; }
export function mostrarAviso(texto) {
  const box = $("#aviso");
  box.replaceChildren(h("span", { text: texto }),
    h("button", { type: "button", onclick: () => { box.hidden = true; } }, "Cerrar"));
  box.hidden = false;
  box.setAttribute("tabindex", "-1");
  box.focus();
}
export function ocultarAviso() { $("#aviso").hidden = true; }

/* ---------- API ---------- */
export async function api(ruta, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  if (opts.form) init.body = opts.form;
  let r;
  try {
    r = await fetch(ruta, init);
  } catch (_) {
    throw new Error("No hay conexión con el servidor. Compruebe que la aplicación está en marcha (./start.sh).");
  }
  const texto = await r.text();
  let datos = null;
  try { datos = texto ? JSON.parse(texto) : null; } catch (_) { datos = null; }
  if (!r.ok) {
    const d = datos && datos.detail;
    const err = new Error(typeof d === "string" ? d : "Los datos enviados no son válidos.");
    err.status = r.status;
    err.detalle = datos && datos.detalle;
    if (!d && r.status >= 500) err.message = "El servidor no pudo completar la operación. Inténtelo de nuevo.";
    throw err;
  }
  return datos;
}
