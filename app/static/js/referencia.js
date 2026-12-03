/* MTO tornilleria · Administración del cliente y pestañas Hipótesis, Políticas e Incidencias. */
import { $, api, badgeFuente, h, mostrarAviso, st } from "./nucleo.js";
import { textoSistemasLargo, verRegla } from "./dialogos.js";
import { chipEntrada, fecha, pantallaError } from "./lineas.js";

/* ---------- Administración del cliente: gobierno de las hipótesis ---------- */
export async function pantallaAdministracion() {
  st.run = null; st.linea = null;
  $("#nav-nueva").hidden = false;
  document.title = "Administración del cliente · MTO tornillería";
  let datos;
  try { datos = await api("/api/cliente/hipotesis"); } catch (e) { pantallaError(e.message); return; }
  const ESTADO = { aceptada: ["Aceptada por el cliente", "chip-ok"], revocada: ["Revocada", "chip-rev"], pendiente: ["Pendiente de decisión", "chip-neutro"] };
  const tarjeta = (x) => {
    const [txt, clase] = ESTADO[x.estado];
    const accion = x.estado === "aceptada" ? "revocar" : "aceptar";
    const resp = h("input", { type: "text", placeholder: "Responsable del cliente", name: "responsable" });
    const just = h("input", { type: "text", placeholder: "Justificación", name: "justificacion" });
    const cond = h("input", { type: "text", placeholder: "Condiciones de aplicación (opcional)", name: "condiciones" });
    const btn = h("button", { type: "button", class: `btn ${accion === "aceptar" ? "btn-primario" : ""}`, id: `btn-${accion}-${x.id}`,
      onclick: async () => {
        try {
          await api(`/api/cliente/hipotesis/${x.id}/${accion}`, { method: "POST",
            body: { responsable: resp.value, justificacion: just.value, condiciones: cond.value } });
          st.reglas = null; st.politicas = null; st.kpi = null;
          pantallaAdministracion();
        } catch (e) { mostrarAviso(e.message); }
      } }, accion === "aceptar" ? "Aceptar para todo el cliente" : "Revocar");
    return h("section", { class: "ficha-hipotesis", id: `admin-${x.id}` },
      h("h3", {}, h("code", {}, x.id), " ", x.titulo, " ", h("span", { class: `chip chip-mini ${clase}` }, txt)),
      h("p", { class: "premisa" }, x.premisa),
      h("dl", { class: "ficha-catalogo" },
        h("div", {}, h("dt", {}, "Nivel y sistemas"), h("dd", {}, `${x.nivel} · ${textoSistemasLargo(x.sistemas)}`,
          x.estado === "aceptada" ? h("span", { class: "suave" }, ` (antes ${x.nivel_original} · ${textoSistemasLargo(x.sistemas_original)})`) : null)),
        h("div", {}, h("dt", {}, "Riesgo"), h("dd", {}, x.riesgo)),
        x.aceptacion ? h("div", {}, h("dt", {}, "Aceptación vigente"), h("dd", {},
          `${x.aceptacion.responsable} · ${fecha(x.aceptacion.fecha)} · «${x.aceptacion.justificacion}»`,
          x.aceptacion.condiciones ? ` · condiciones: ${x.aceptacion.condiciones}` : "")) : null,
        x.historial.length ? h("div", {}, h("dt", {}, "Historial"), h("dd", {}, h("ul", { class: "lista-hip" },
          x.historial.map((d) => h("li", {}, `${d.accion === "aceptar" ? "Aceptada" : "Revocada"} · ${d.responsable} · ${fecha(d.fecha)} · «${d.justificacion}»`))))) : null),
      h("div", { class: "decision-cliente" }, resp, just, accion === "aceptar" ? cond : null, btn));
  };
  $("#vista").replaceChildren(h("div", { class: "admin" },
    h("h1", {}, "Administración del cliente"),
    h("p", { class: "suave" }, "Gobierno de la automatización. Aquí se aceptan o revocan las hipótesis para todo el cliente; ",
      "en Compras solo se confirman valores concretos o se autorizan excepciones de una línea. Una hipótesis aceptada pasa a ",
      "convención del cliente (E3) y vale en los tres sistemas. Las cargas ya procesadas no cambian hasta que se reprocesan."),
    h("div", { class: "tres-condiciones" },
      h("div", {}, h("strong", {}, "El sistema"), h("div", { class: "mini-txt" }, "Detecta, propone y calcula el valor de cada hipótesis.")),
      h("div", {}, h("strong", {}, "El comprador"), h("div", { class: "mini-txt" }, "Corrige referencias y autoriza excepciones concretas.")),
      h("div", {}, h("strong", {}, "El responsable del cliente"), h("div", { class: "mini-txt" }, "Acepta o revoca hipótesis para todo el cliente."))),
    ...datos.hipotesis.map(tarjeta)));
}

/* ---------- pestaña Hipótesis ---------- */
export function vistaHipotesis() {
  const res = (st.run && st.run.resumen) || {};
  const sistema = st.run ? st.run.sistema : null;
  const hips = (st.reglas || []).filter((r) => r.tipo === "hipotesis").sort((a, b) => a.regla.localeCompare(b.regla));
  const campo = (etq, ...v) => h("div", {}, h("dt", {}, etq), h("dd", {}, ...v));
  return h("div", { class: "vista-hipotesis" },
    h("p", { class: "suave intro-ref" }, "Premisas que una regla utiliza cuando la información explícita no basta. ",
      "La regla es el mecanismo; la hipótesis es lo que se supone; la política decide qué sistemas pueden usarla."),
    ...hips.map((r) => {
      const autorizada = sistema ? r.sistemas.includes(sistema) : null;
      return h("section", { class: "ficha-hipotesis", id: `entrada-${r.regla}` },
        h("h3", {}, h("code", {}, r.regla), " ", r.titulo, " ",
          h("span", { class: "chip chip-mini chip-hipotesis" }, r.nivel)),
        h("p", { class: "premisa" }, r.premisa),
        h("dl", { class: "ficha-catalogo" },
          campo("Condiciones", r.condiciones),
          campo("Justificación", r.justificacion),
          campo("Regla que la usa", r.regla_especifica ? chipEntrada(r.regla_especifica) : "—",
            ` · ${r.principal} ${r.principal_titulo}`),
          campo("Sistemas habilitados", textoSistemasLargo(r.sistemas)),
          campo("Confirmación del cliente", r.confirmacion),
          campo("Riesgo", r.riesgo),
          st.run ? campo("En esta carga", `${res.por_hipotesis ? res.por_hipotesis[r.regla] || 0 : 0} líneas la usan`,
            autorizada === null ? "" : ` · ${autorizada ? "autorizada" : "no autorizada"} en el Sistema ${sistema}`) : null));
    }));
}

/* ---------- pestaña Políticas ---------- */
export function vistaPoliticas() {
  const actual = st.run ? st.run.sistema : null;
  return h("div", {},
    h("p", { class: "suave intro-ref" }, "Las reglas son las mismas en los tres sistemas. Lo que cambia es qué niveles de ",
      "evidencia e hipótesis puede consolidar cada uno; una hipótesis no autorizada deja la línea en revisión indicando ",
      "qué sistema podría resolverla."),
    h("div", { class: "politicas" }, (st.politicas || []).map((p) => h("section", {
      class: `politica ${p.numero === actual ? "politica-actual" : ""}`, id: `politica-${p.numero}` },
      h("h3", {}, h("code", {}, p.id), " ", p.nombre, h("span", { class: "suave" }, ` · ${p.lema}`),
        p.numero === actual ? h("span", { class: "chip chip-mini chip-sistema" }, "Esta carga") : null),
      h("dl", { class: "ficha-catalogo" },
        p.alcance ? h("div", {}, h("dt", {}, "Alcance"), h("dd", {}, p.alcance)) : null,
        h("div", {}, h("dt", {}, "Niveles aceptados"), h("dd", {}, p.niveles)),
        h("div", {}, h("dt", {}, "Hipótesis autorizadas"), h("dd", {}, p.hipotesis.length
          ? h("ul", { class: "lista-hip" }, p.hipotesis.map((x) => h("li", {}, chipEntrada(x.id),
            ` ${x.titulo} (${x.nivel})`)))
          : "Ninguna")),
        h("div", {}, h("dt", {}, "RFQ"), h("dd", {}, p.rfq)),
        p.llm ? h("div", {}, h("dt", {}, "Respaldo LLM"), h("dd", {}, p.llm)) : null)))));
}
