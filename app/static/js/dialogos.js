/* MTO tornilleria · Ventana de una regla (desde la traza) y diálogo de confirmación. */
import { $, ETIQ_CAMPO, api, badgeFuente, h, mostrarAviso, st } from "./nucleo.js";
import { cargarCatalogos, casoDe, catalogosDeRegla, chipEntrada, irAEntrada, resolverRegla, tablaCatalogo } from "./lineas.js";

/* ---------- ventana de una regla (desde la traza): no cambia de pestaña ---------- */
// Si el index.html servido no trae la ventana (version anterior en cache), se crea aqui.
export function asegurarDialogoRegla() {
  if ($("#dlg-regla")) return;
  document.body.append(h("dialog", { id: "dlg-regla", "aria-labelledby": "dlg-regla-titulo" },
    h("form", { method: "dialog", class: "dlg-cuerpo" },
      h("h2", { id: "dlg-regla-titulo" }), h("div", { id: "dlg-regla-texto" }),
      h("div", { class: "acciones" },
        h("button", { value: "tabla", class: "btn", id: "dlg-regla-tabla" }, "Ver en su pestaña"),
        h("button", { value: "cerrar", class: "btn btn-primario", id: "dlg-regla-cerrar" }, "Cerrar")))));
}
export const textoSistemas = (ss) => (ss || []).map((n) => `S${n}`).join(", ");
// Ficha de la regla: regla principal, fuente real, fundamento, nivel de evidencia y sistemas autorizados.
export const textoSistemasLargo = (ss) => {
  const n = (ss || []).map(String);
  return n.length === 1 ? `Sistema ${n[0]}` : `Sistemas ${n.slice(0, -1).join(", ")} y ${n[n.length - 1]}`;
};
export function fichaRegla(r) {
  if (!r.principal) return null;
  const fila = (etq, ...v) => h("div", {}, h("dt", {}, etq), h("dd", {}, ...v));
  const principal = fila("Regla principal", h("strong", {}, r.principal), ` — ${r.principal_titulo}`,
    ...(r.relacionadas || []).map((x) => h("span", { class: "suave" }, ` · también ${x.id} ${x.titulo}`)));
  if (r.tipo === "hipotesis") {
    return h("dl", { class: "ficha-catalogo ficha-regla" }, principal,
      fila("Regla que la usa", r.regla_especifica ? chipEntrada(r.regla_especifica) : "—"),
      fila("Fuente", r.tipo_fuente_etiqueta),
      fila("Nivel de evidencia", r.nivel),
      fila("Sistemas habilitados", textoSistemasLargo(r.sistemas)),
      fila("Confirmación del cliente", r.confirmacion),
      fila("Riesgo", r.riesgo));
  }
  if (r.casos) {
    return h("dl", { class: "ficha-catalogo ficha-regla" }, principal,
      fila("Fuentes", r.fuentes.join(", ")),
      r.niveles.length ? fila("Nivel del fundamento", r.niveles.join(", ")) : null,
      r.hipotesis.length ? fila("Hipótesis utilizadas", ...r.hipotesis.map((x) => chipEntrada(x))) : null,
      r.verificacion ? fila("Verificación", h("span", { class: "pendiente-verif" }, r.verificacion)) : null);
  }
  return h("dl", { class: "ficha-catalogo ficha-regla" }, principal,
    fila("Fuente", r.tipo_fuente_etiqueta),
    r.referencia ? fila("Fundamento", r.referencia) : null,
    r.nivel ? fila("Nivel del fundamento", r.nivel) : null,
    r.hipotesis && r.hipotesis.length ? fila("Hipótesis utilizada", ...r.hipotesis.map((x) => chipEntrada(x))) : null,
    fila(r.sistemas_resultado ? "Se ejecuta en" : "Sistemas", textoSistemasLargo(r.sistemas)),
    r.sistemas_resultado ? fila("Resultado autorizado en", textoSistemasLargo(r.sistemas_resultado)) : null,
    r.verificacion ? fila("Verificación", h("span", { class: "pendiente-verif" }, r.verificacion)) : null);
}
// Casos de una variante: lo que aplica el motor, con su fuente y su fundamento; el caso aplicado, resaltado.
export function listaCasos(r, foco) {
  return h("details", { class: "dlg-casos", open: true },
    h("summary", {}, `Casos de ${r.regla} (${r.casos.length})`),
    h("ol", { class: "lista-casos" }, r.casos.map((c) => h("li", { class: c.regla === foco ? "caso-foco" : null },
      h("div", {}, h("code", {}, c.regla), " ", h("strong", {}, c.titulo), " ", badgeFuente(c),
        c.nivel ? h("span", { class: "mini-txt" }, ` ${c.nivel}`) : null,
        ...(c.hipotesis || []).map((x) => chipEntrada(x))),
      h("div", { class: "mini-txt" }, c.definicion),
      h("div", { class: "mini-txt suave" }, [c.referencia, c.verificacion].filter(Boolean).join(" · "))))));
}
export async function verRegla(id) {
  try {
    if (!st.reglas) st.reglas = (await api("/api/reglas")).reglas;
  } catch (e) { mostrarAviso(e.message); return; }
  const rid = resolverRegla(id);
  try {
    if (!st.catalogos) cargarCatalogos(await api("/api/catalogos"));
  } catch (_) { st.catalogos = st.catalogos || []; }
  const r = st.reglas.find((x) => x.regla === rid) || { regla: id, fuente: "", ref: "", texto: "Regla sin descripción registrada." };
  const caso = casoDe(id);
  const l = st.linea;
  const atributos = l ? [...new Set((l.traza.decisiones || []).filter((d) => resolverRegla(d.regla) === rid && d.atributo)
    .map((d) => ETIQ_CAMPO[d.atributo] || d.atributo))] : [];
  asegurarDialogoRegla();
  $("#dlg-regla-titulo").textContent = r.titulo || `Regla ${id}`;
  const apartado = (titulo, texto) => texto ? h("div", { class: "regla-apartado" }, h("h3", {}, titulo), h("p", {}, texto)) : null;
  $("#dlg-regla-texto").replaceChildren(...[
    h("p", { class: "regla-meta" }, r.tipo === "incidencia" ? null : h("code", {}, rid), " ",
      r.bloque ? h("span", { class: "suave" }, `Bloque ${r.bloque} · ${r.bloque_titulo} · `) : null,
      r.tipo !== "regla" && r.naturaleza ? h("span", { class: "chip chip-neutro chip-mini" }, r.naturaleza) : null,
      " ", badgeFuente(r)),
    r.tipo === "hipotesis" ? apartado("Premisa", r.premisa)
      : r.definicion ? apartado("Definición", r.definicion) : h("p", { class: "regla-texto" }, r.texto || ""),
    r.tipo === "hipotesis" ? apartado("Justificación", r.justificacion) : null,
    apartado("Condiciones de aplicación", r.condiciones),
    apartado("Consecuencia", r.consecuencia),
    fichaRegla(r),
    r.casos ? listaCasos(r, caso ? caso.regla : null) : null,
    r.definicion && r.texto && r.tipo !== "hipotesis" ? h("p", { class: "suave regla-tecnica" }, h("strong", {}, "Regla técnica: "), r.texto) : null,
    l && atributos.length ? h("p", { class: "suave", style: "font-size:13px" },
      `En la línea ${l.linea_id} se ha aplicado a: ${atributos.join(", ")}.`) : null,
    ...catalogosDeRegla(rid).map((c) => h("details", { class: "dlg-catalogo", open: true },
      h("summary", {}, `Catálogo: ${c.titulo} (${c.filas.length})`),
      h("div", { class: "tabla-wrap" }, tablaCatalogo(c, c.filas)))),
  ].filter(Boolean));
  const dlg = $("#dlg-regla");
  dlg.onclick = (e) => { if (e.target === dlg) dlg.close("cerrar"); };   // clic fuera: cerrar
  dlg.addEventListener("close", () => { if (dlg.returnValue === "tabla") irAEntrada(id); }, { once: true });
  dlg.returnValue = "";
  $("#dlg-regla-tabla").hidden = r.tipo === "incidencia";   // las incidencias no tienen pestaña propia
  dlg.showModal();
  $("#dlg-regla-cerrar").focus();
}

/* ---------- dialogo de confirmacion ---------- */
export function confirmar({ titulo, cuerpo, requiereCheck, textoOk, textoCheck, campos = [] }) {
  const dlg = $("#dlg");
  $("#dlg-titulo").textContent = titulo;
  $("#dlg-texto").replaceChildren(...cuerpo);
  $("#dlg-check-texto").textContent = textoCheck || "He revisado estas incoherencias y confirmo los valores de la línea";
  const check = $("#dlg-check");
  const wrap = $("#dlg-check-wrap");
  const ok = $("#dlg-ok");
  check.checked = false;
  wrap.hidden = !requiereCheck;
  ok.textContent = textoOk;
  const listo = () => (!requiereCheck || check.checked) && campos.every((c) => c.value.trim());
  ok.disabled = !listo();
  check.onchange = () => { ok.disabled = !listo(); };
  campos.forEach((c) => { c.oninput = () => { ok.disabled = !listo(); }; });
  return new Promise((resolver) => {
    dlg.addEventListener("close", () => resolver(dlg.returnValue === "ok"), { once: true });
    dlg.showModal();
    if (requiereCheck) check.focus(); else ok.focus();
  });
}
