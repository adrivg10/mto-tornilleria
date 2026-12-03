/* MTO tornilleria · Rutas y pantalla de carga del MTO (selector de sistema). */
import { $, ID_RE, SISTEMAS_UI, TEXTO_SISTEMA_3, api, h, mostrarAviso, ocultarAviso, st } from "./nucleo.js";
import { abrirCarga } from "./lineas.js";
import { pantallaAdministracion } from "./referencia.js";

/* ---------- rutas ---------- */
export function ruta() {
  const m = location.hash.match(ID_RE);
  if (m) abrirCarga(m[1]);
  else if (location.hash === "#/administracion") pantallaAdministracion();
  else pantallaCargar();
}
window.addEventListener("hashchange", ruta);

/* ---------- pantalla 1: cargar ---------- */
export function pantallaCargar() {
  st.run = null; st.linea = null;
  $("#nav-nueva").hidden = true;
  document.title = "Cargar MTO · MTO tornillería";
  const input = h("input", {
    type: "file", accept: ".xlsx", class: "oculto", id: "fichero", "aria-hidden": "true",
    onchange: (e) => { const f = e.target.files[0]; if (f) subir(f); e.target.value = ""; },
  });
  const zona = h("div", {
    class: "zona", tabindex: "0", role: "button", "aria-label": "Arrastre aquí el Excel del MTO o pulse para elegirlo",
    ondragover: (e) => { e.preventDefault(); zona.classList.add("activa"); },
    ondragleave: () => zona.classList.remove("activa"),
    ondrop: (e) => {
      e.preventDefault(); zona.classList.remove("activa");
      const f = e.dataTransfer && e.dataTransfer.files[0];
      if (f) subir(f);
    },
    onclick: () => input.click(),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } },
  },
    h("strong", {}, "Arrastre aquí el Excel del MTO (.xlsx)"),
    h("div", { class: "suave" }, "o pulse para elegir el fichero desde su ordenador"),
    h("button", { type: "button", class: "btn btn-primario", onclick: (e) => { e.stopPropagation(); input.click(); } },
      "Elegir fichero"),
  );
  const muestra = h("div", { class: "tarjeta" },
    h("h2", {}, "¿Quiere ver cómo funciona?"),
    h("p", { class: "suave" }, "Cargue el MTO de ejemplo que incluye la aplicación: 10 filas de tornillería."),
    h("button", { type: "button", class: "btn", onclick: () => subir(null, true) }, "Usar MTO de ejemplo"),
  );
  const modo = h("p", { class: "linea-ayuda", id: "texto-modo" });
  $("#vista").replaceChildren(h("div", { class: "cargar" },
    h("div", {}, h("h1", {}, "Cargue el MTO"),
      h("p", { class: "suave" },
        "El sistema separa cada fila en elementos, normaliza sus atributos y marca lo que necesita revisión. ",
        "Después podrá revisar la cola, corregir líneas y exportar la solicitud de oferta (RFQ) y la cola de ingeniería.")),
    selectorSistema(), input, zona, muestra, modo,
  ));
  actualizarTextoModo();
}

// Elegir el sistema antes de procesar (muestra o fichero). Se puede reprocesar la carga después.
export function selectorSistema() {
  const grupo = h("fieldset", { class: "sistemas", id: "selector-sistema" },
    h("legend", {}, "Sistema de tratamiento"),
    SISTEMAS_UI.map((s) => h("label", { class: "sistema-op" },
      h("input", {
        type: "radio", name: "sistema", value: String(s.n), checked: st.sistema === s.n ? true : null,
        onchange: () => { st.sistema = s.n; },
      }),
      h("span", { class: "sistema-nombre" }, `Sistema ${s.n}`),
      h("span", { class: "suave" }, ` · ${s.lema} (${s.alcance})`))));
  return h("div", { class: "selector-sistema-wrap" }, grupo, h("p", { class: "linea-ayuda", id: "explica-sistema-3" }, TEXTO_SISTEMA_3));
}

export function actualizarTextoModo() {
  const el = $("#texto-modo");
  if (!el || st.llm === undefined) return;
  el.textContent = st.llm
    ? "Modo determinista + LLM: las filas que las reglas no pueden separar se revisan con un modelo, y cada resultado se verifica contra el texto original."
    : "Modo determinista: todo se calcula con reglas, sin servicios externos.";
}

export async function subir(fichero, usarMuestra = false) {
  if (!usarMuestra && !/\.xlsx$/i.test(fichero.name)) {
    mostrarAviso("Suba un fichero Excel .xlsx (no .xls ni .csv).");
    return;
  }
  ocultarAviso();
  setOcupado(true, usarMuestra ? "Procesando el MTO de ejemplo…" : `Procesando ${fichero ? fichero.name : "el MTO"}…`);
  try {
    let r;
    if (usarMuestra) {
      r = await api(`/api/runs?sample=1&sistema=${st.sistema}`, { method: "POST" });
    } else {
      const form = new FormData();
      form.append("file", fichero, fichero.name);
      r = await api(`/api/runs?sistema=${st.sistema}`, { method: "POST", form });
    }
    location.hash = `#/carga/${r.id}`;
  } catch (e) {
    setOcupado(false);
    mostrarAviso(e.message);
  }
}

export function setOcupado(on, texto) {
  st.ocupado = on;
  document.querySelectorAll("#vista button, #vista .zona").forEach((b) => { b.disabled = on; });
  const z = document.querySelector("#vista .zona");
  if (z) z.classList.toggle("zona-ocupada", on);
  if (on) {
    $("#vista").prepend(h("div", { class: "progreso", id: "progreso", role: "status" }, texto));
  } else {
    const p = $("#progreso");
    if (p) p.remove();
  }
}
