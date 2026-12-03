/* MTO tornilleria · Panel de una línea: motivo de revisión, edición, validación, set y traza. */
import { $, ATRIBUTOS, CLASE_MODALIDAD, ETIQ_CAMPO, ETIQ_COMPONENTE, ETIQ_ESTADO_ACABADO, ETIQ_MARCA, ETIQ_MODALIDAD, ETIQ_RETENIDA_RFQ, MARCA_SIN_CALIDAD, SIN_ACABADO, SIN_DETERMINAR, SIN_LEER, TEXTO_SIN_CALIDAD_CHECK, VALOR_SIN_ACABADO, anunciar, api, celdaVacia, enlaceRegla, etiquetaHipotesis, reglaDe, h, st, textoAcabado, textoDescriptor, vacio } from "./nucleo.js";
import { confirmar, verRegla } from "./dialogos.js";
import { cargarSet, chipEntrada, fecha, refrescar } from "./lineas.js";
import { renderCuerpo } from "./tabla.js";

export function seccionModalidad(l) {
  const aplicadas = l.hipotesis_aplicadas || [];
  const causas = l.retencion_rfq || [];
  return h("div", { id: "seccion-modalidad" },
    h("h3", {}, "Modalidad e hipótesis"),
    h("p", {}, h("span", { class: `chip ${CLASE_MODALIDAD[l.modalidad]}`, id: "modalidad-linea", "data-modalidad": l.modalidad },
      ETIQ_MODALIDAD[l.modalidad])),
    aplicadas.length ? h("ul", { class: "hipotesis", "aria-label": "Hipótesis aplicadas" },
      aplicadas.map((hip) => h("li", {}, h("button", {
        type: "button", class: "chip chip-mini chip-hip enlace-regla", "data-hip": hip.id, "data-regla": hip.id,
        title: "Pulse para ver la explicación de la hipótesis", onclick: () => verRegla(hip.id),
      }, etiquetaHipotesis(hip)),
        " ", hip.etiqueta, h("span", { class: "suave" }, ` · ${hip.atributos.map((a) => ETIQ_CAMPO[a] || a).join(", ")}`)))) : null,
    causas.length ? h("p", { class: "suave", id: "retencion-rfq", style: "font-size:13px" },
      `Fuera de la RFQ: ${causas.map((c) => c.etiqueta).join("; ")}.`) : null,
  );
}

export function claseCategoria(cat) {
  return { FALTA_DATO_MTO: "chip-falta", INCOHERENCIA: "chip-inc", INCERTIDUMBRE_SISTEMA: "chip-incert" }[cat] || "chip-neutro";
}

// Estado del acabado de la linea (EXPLICITO / NO_ESPECIFICADO / ALCANCE_AMBIGUO), en espanol.
// Sin estado (null o ausente en ejecuciones guardadas) se muestra "—".
export function seccionAcabado(l) {
  const e = ETIQ_ESTADO_ACABADO[l.estado_acabado];
  return h("p", { class: "acabado-estado", id: "acabado-estado", title: e ? e[1] : "" },
    h("span", { class: "etq" }, "Acabado: "), e ? e[0] : SIN_LEER);
}

// Todos los componentes de la fila (set) juntos. El componente que rompe la coherencia
// lo marca el servidor (rompe_coherencia); aqui solo se pinta. Sin set (fila de 1 componente) no hay bloque.
export function seccionSet(l) {
  const s = st.set;
  if (!s || String(s.item_origen) !== String(l.item_origen) || !Array.isArray(s.lineas) || s.lineas.length < 2) return null;
  // Un componente RESUELTA dentro de un set EN_REVISION conserva su estado, pero queda retenido (D01.03).
  const estadoComponente = (c) => {
    if (c.estado !== "RESUELTA") return h("span", { class: "chip chip-rev chip-mini" }, "En revisión");
    return c.estado_set === "EN_REVISION"
      ? h("span", {}, h("span", { class: "chip chip-ok chip-mini" }, "Resuelta"), " ", ETIQ_RETENIDA_RFQ())
      : h("span", { class: "chip chip-ok chip-mini" }, "Resuelta");
  };
  const marcasComponente = (c) => {
    const marcas = [];
    if (c.validado_por_humano) marcas.push("validada por persona");
    if ((c.flags || []).includes("ACEPTADO_EN_SET")) marcas.push(ETIQ_MARCA.ACEPTADO_EN_SET);
    return marcas.join(" · ");
  };
  const incs = s.incoherencias || [];
  const reconocidas = s.incoherencias_reconocidas || [];
  const reconocidos = new Set(reconocidas.map((i) => i.codigo));
  const pendientes = incs.filter((i) => !reconocidos.has(i.codigo));
  // Tras aceptar el set, la incoherencia sigue existiendo pero ya está aceptada: se dice así.
  const aceptado = incs.length > 0 && pendientes.length === 0;
  let subsetAnterior = null;
  const filas = s.lineas.flatMap((c) => {
    const actual = c.linea_id === l.linea_id;
    const rompe = !!c.rompe_coherencia;
    // Todo componente del set se edita desde el bloque (tambien RESUELTA, validado o aceptado en set).
    const accion = rompe
      ? h("button", { type: "button", class: "btn btn-mini", onclick: () => corregirComponente(c.linea_id, "medida") }, "Corregir")
      : h("button", { type: "button", class: "btn btn-mini", onclick: () => corregirComponente(c.linea_id, "nombre") }, "Editar");
    const subsetFila = c.subset || 0;
    const cabecera = s.subsets > 1 && subsetFila !== subsetAnterior
      ? h("tr", { class: "set-subset", "data-subset": subsetFila },
        h("th", { colspan: 4, scope: "colgroup", style: "font-size:12px" }, `Subset ${subsetFila + 1} de ${s.subsets}`))
      : null;
    subsetAnterior = subsetFila;
    return [cabecera, h("tr", { class: `${rompe ? "set-rompe" : ""}${actual ? " set-actual" : ""}`.trim(), "data-set-linea": c.linea_id },
      h("td", {}, c.nombre || celdaVacia(),
        rompe ? h("div", {}, aceptado
          ? h("span", { class: "chip chip-mini chip-neutro" }, "Incoherencia aceptada")
          : h("span", { class: "chip chip-mini chip-rev" }, "Rompe la coherencia")) : null,
        marcasComponente(c) ? h("div", { class: "suave", style: "font-size:12px" }, marcasComponente(c)) : null,
        h("div", {}, accion)),
      h("td", {}, c.medida || celdaVacia()),
      h("td", {}, c.calidad || celdaVacia()),
      h("td", {}, estadoComponente(c)),
    )];
  });
  return h("section", { class: "set-bloque", id: "set-fila", "aria-label": `Set de la fila ${s.item_origen}` },
    h("h3", {}, `Set de la fila ${s.item_origen}`),
    h("p", { class: "set-estado" },
      // «Set incoherente» solo si hay incoherencia de medida; la composicion ambigua tiene su chip.
      s.coherente && !s.composicion_ambigua ? h("span", { class: "chip chip-ok" }, "Set coherente") : null,
      !s.coherente ? h("span", { class: aceptado ? "chip chip-neutro" : "chip chip-rev" }, aceptado ? "Set incoherente · aceptado" : "Set incoherente") : null,
      !s.coherente && s.composicion_ambigua ? " " : null,
      s.composicion_ambigua ? h("span", { class: aceptado ? "chip chip-neutro" : "chip chip-rev", id: "set-composicion-chip" },
        aceptado ? "Composición ambigua · aceptado" : "Composición ambigua") : null,
      // Estado propio del set, dado por el API (estado_set). Solo EN_REVISION se retiene de la RFQ.
      s.estado_set === "EN_REVISION" ? " " : null,
      s.estado_set === "EN_REVISION" ? h("span", { class: "chip chip-rev", id: "set-estado-rfq" }, "Set en revisión") : null,
      s.estado_set === "RESUELTO" ? " " : null,
      s.estado_set === "RESUELTO" ? h("span", { class: "chip chip-ok", id: "set-estado-rfq" }, "Set resuelto") : null),
    s.composicion_ambigua
      ? h("p", { class: "suave", id: "set-composicion", style: "font-size:13px" },
        "Varios principales en la fila: no se sabe a qué principal corresponde cada componente. Revise la composición.")
      : null,
    s.estado_set === "EN_REVISION"
      ? h("p", { class: "suave set-retenido", style: "font-size:13px" },
        "Ningún componente de este set va a la RFQ hasta que el set esté resuelto.")
      : null,
    h("div", { class: "tabla-wrap set-tabla-wrap" },
      h("table", { class: "set-tabla", "aria-label": `Componentes del set ${s.item_origen}` },
        h("thead", {}, h("tr", {}, h("th", {}, "Componente"), h("th", {}, "Medida"), h("th", {}, "Calidad"),
          h("th", {}, "Estado"))),
        h("tbody", {}, filas))),
    incs.length ? h("ul", { class: "set-incoherencias" }, incs.map((i) => h("li", {}, i.etiqueta || i.codigo))) : null,
    reconocidas.length ? h("p", { class: "suave", style: "font-size:13px" },
      `Incoherencia reconocida: ${reconocidas.map((i) => (i.etiqueta || i.codigo).replace(/^Incoherencia:\s*/, "")).join("; ")}`) : null,
    pendientes.length ? h("div", { class: "set-acciones" },
      h("p", { class: "suave", style: "font-size:13px" },
        "Acepte el set tal cual o corrija el componente que rompe la coherencia."),
      h("button", { type: "button", class: "btn btn-primario", id: "btn-aceptar-set", onclick: () => validarLinea({ desdeSet: true }) },
        "Aceptar el set tal cual")) : null,
  );
}

// Editar/Corregir desde el set: abre el componente (si no es el abierto) y lleva el foco al campo indicado.
export async function corregirComponente(lid, campo) {
  if (!st.linea || st.linea.linea_id !== lid) await seleccionar(lid);
  st.editarAbierto = true;
  const det = $("#editar-linea");
  if (det) det.open = true;
  const input = $(`#form-linea input[name='${campo}']`);
  if (input) input.focus();
}

// Cargas guardadas antes de nombrar los casos de la validación de equivalencias: su código -> el nombre.
const TIPO_EQUIVALENCIA = { G1: "Atributo no contemplado", G2: "Incompatibilidad", G3: "Diferencia dimensional",
  "G4.1": "Equivalencia errónea", "G4.2": "Equivalencia condicionada" };
// Badge de aviso de norma: color informativo y borde discontinuo; el texto dice que no bloquea. Pulsarlo define el aviso.
// Texto para el comprador: los códigos de incidencia y aviso, con su nombre.
export const sinCodigos = (t) => String(t || "").replace(/\b((?:INC|AV)_[A-Z0-9_]+)\b/g,
  (c) => (reglaDe(c) || {}).etiqueta || "incoherencia");
export function badgeAviso(a) {
  return h("button", { type: "button", class: "chip chip-aviso-linea chip-mini chip-definible", "data-aviso": a.codigo,
    title: `${a.titulo}${a.detalle_legible || a.detalle ? `: ${a.detalle_legible || a.detalle}` : ""} · pulse para ver qué significa`,
    onclick: (e) => { e.stopPropagation(); verRegla(a.codigo); } }, `Aviso · ${a.titulo || a.codigo}`);
}
// Chip de un motivo. Si es una incoherencia, pulsarlo define la incidencia (código en el objeto del motivo).
export function chipMotivo(d, clase = "") {
  const inc = d.categoria === "INCOHERENCIA" ? d.objeto : null;
  const base = `chip chip-mini ${clase} ${claseCategoria(d.categoria)}`;
  if (!inc) return h("span", { class: base, title: sinCodigos(d.detalle) || d.etiqueta }, d.etiqueta);
  return h("button", { type: "button", class: `${base} chip-definible`, "data-incidencia": inc,
    title: `${sinCodigos(d.detalle) || d.etiqueta} · pulse para ver qué significa`,
    onclick: (e) => { e.stopPropagation(); verRegla(inc); } }, d.etiqueta);
}

// Seccion de la traza con la validacion de norma (resultados, avisos y notas).
// Textos del motor con prefijo de referencia interna (D0nn): se muestran sin él.
// Sin referencias a decisiones ni a los grupos de casos del diseño (cargas guardadas con citas antiguas).
export const sinDecision = (t) => t ? String(t).replace(/\bD0\d\d\s*:?\s*/g, "")
  .replace(/\bG3 (entrecaras|altura de tuerca|arandelas)/g, (_, x) => x[0].toUpperCase() + x.slice(1))
  .replace(/\bG(?:4\.[12]|[1-4])\s*[;:]\s*/g, "").replace(/^\p{Ll}/u, (c) => c.toUpperCase()) : t;
export function seccionEquivalencia(l) {
  const d = l.traza.equivalencia || {};
  const resultados = d.resultados || [];
  const avisos = l.avisos_detalle || [];
  return h("section", { class: "equivalencia", "aria-label": "Validación de la equivalencia normativa" },
    h("p", { class: "suave", style: "font-size:13px" },
      `Norma pedida: ${d.norma_original || "sin norma"} · normalizada: ${d.norma_normalizada || "sin norma"}`),
    resultados.length ? h("table", { "aria-label": "Resultados de la validación de norma" },
      h("thead", {}, h("tr", {}, h("th", {}, "Tipo"), h("th", {}, "Regla"), h("th", {}, "Evidencia"),
        h("th", {}, "Bloqueante"), h("th", {}, "Detalle"))),
      h("tbody", {}, resultados.map((r) => h("tr", {},
        h("td", {}, TIPO_EQUIVALENCIA[r.grupo] || r.grupo || celdaVacia()), h("td", {}, r.regla || celdaVacia()),
        h("td", {}, sinDecision(r.evidencia) || celdaVacia()), h("td", {}, r.bloqueante ? "Sí" : "No"),
        h("td", {}, r.detalle || celdaVacia()))))) : h("p", { class: "suave" }, "Sin resultados de norma para esta línea."),
    avisos.length ? h("div", { class: "avisos-equivalencia" }, h("span", { class: "etq" }, "Avisos:"),
      h("div", { class: "avisos-celda" }, avisos.map((a) => badgeAviso(a)))) : null,
    (d.notas || []).length ? h("ul", { class: "notas-equivalencia" }, d.notas.map((n) => h("li", { class: "suave", style: "font-size:13px" }, sinDecision(n)))) : null,
  );
}

export async function seleccionar(lid) {
  const l = st.lineas.find((x) => x.linea_id === lid);
  if (!l) return;
  if (!st.linea || st.linea.linea_id !== lid) st.editarAbierto = false;
  st.linea = l;
  st.set = null;
  renderCuerpo();
  await cargarSet();
  renderCuerpo();
  const panel = $("#panel-linea");
  if (panel) panel.focus?.();
  panel && panel.scrollIntoView?.({ block: "nearest" });
}

export function cerrarPanel() {
  st.linea = null;
  st.set = null;
  renderCuerpo();
}

/* ---------- panel de linea: traza, edicion, validacion ---------- */
// Lo primero del panel: por qué la línea está en revisión (o por qué, estando resuelta, no va a la RFQ).
export const OBJETO_MOTIVO = { segmentacion: "Separación de la fila", fragmento: "Texto no reconocido", set: "Composición del set" };
export const textoObjeto = (d) => ETIQ_CAMPO[d.objeto] || OBJETO_MOTIVO[d.objeto] || d.etiqueta;
// Texto del motor con las reglas que cita convertidas en enlaces a su ficha («N03.01.a: falta…», «HYP04 …», «I01.02.a: …»).
export function textoConReglas(texto) {
  const ids = (st.reglas || []).flatMap((r) => [r.regla, ...(r.casos || []).map((c) => c.regla)])
    .sort((a, b) => b.length - a.length)
    .map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!ids.length || !texto) return [sinCodigos(texto)];
  const re = new RegExp(`(?<![A-Za-z0-9_§·])(${ids.join("|")})(?![A-Za-z0-9_·])`, "g");
  const out = [];
  let ultimo = 0;
  for (const m of String(texto).matchAll(re)) {
    if (m.index > ultimo) out.push(texto.slice(ultimo, m.index));
    out.push(chipEntrada(m[1]));
    ultimo = m.index + m[1].length;
  }
  if (ultimo < texto.length) out.push(texto.slice(ultimo));
  return out;
}
export function bloqueExcepcion(l) {
  const e = (l.traza || {}).excepcion;
  if (!e) return null;
  return h("div", { class: "excepcion-info", id: "excepcion-info" },
    h("span", { class: "chip chip-mini chip-exc" }, "Excepción autorizada"),
    ` ${e.autorizado_por} · ${fecha(e.fecha)}${e.desde ? ` · aceptada desde ${e.desde}` : ""}`,
    h("div", { class: "mini-txt" }, `«${e.justificacion}»`),
    h("div", { class: "mini-txt suave" }, `Incoherencia conservada: ${(e.incoherencias || []).map(etiquetaMotivoCorta).join("; ")}`));
}
// «INCOHERENCIA:INC_SET_MEDIDA (ESPARRAGO 7/8" frente a TUERCA 3/4": diametro distinto)» -> el detalle legible.
export const etiquetaMotivoCorta = (m) => { const d = /\((.*)\)\s*$/.exec(String(m)); return d ? d[1] : String(m); };
// Avisos de la línea, en azul debajo del motivo de revisión: informan, no bloquean. Pulsarlos los define.
export function resumenAvisos(l) {
  const avisos = l.avisos_detalle || [];
  if (!avisos.length) return null;
  return h("section", { class: "resumen-revision resumen-avisos", id: "resumen-avisos", "aria-label": "Avisos" },
    h("div", { class: "titulo" }, "Avisos"),
    h("ul", {}, avisos.map((a) => h("li", {}, badgeAviso(a),
      a.detalle_legible || a.detalle ? h("div", { class: "detalle" }, a.detalle_legible || a.detalle) : null))));
}
export function resumenRevision(l) {
  const motivos = l.motivos_detalle || [];
  if (l.estado !== "RESUELTA" && motivos.length) {
    const objetos = [...new Set(motivos.map(textoObjeto))];
    return h("section", { class: "resumen-revision en-revision", id: "resumen-revision", "aria-label": "Motivo de revisión" },
      h("div", { class: "titulo" }, "En revisión: ", h("strong", {}, objetos.join(", "))),
      h("ul", {}, motivos.map((d) => h("li", {},
        chipMotivo(d, "chip-motivo"),
        d.detalle ? h("div", { class: "detalle" }, ...textoConReglas(d.detalle)) : null))),
      motivos.some((d) => d.categoria === "INCOHERENCIA")
        ? h("p", { class: "nota" }, "Las incoherencias se pueden validar si las confirma explícitamente.") : null);
  }
  const exc = bloqueExcepcion(l);
  const retencion = l.retencion_rfq || [];
  if (l.estado === "RESUELTA" && retencion.length) {
    const s = st.set && String(st.set.item_origen) === String(l.item_origen) ? st.set : null;
    const pendientes = s ? s.lineas.filter((c) => c.estado !== "RESUELTA") : [];
    return h("section", { class: "resumen-revision retenida", id: "resumen-revision", "aria-label": "Motivo de retención" },
      l.validado_por_humano ? h("span", { class: "chip chip-val" }, "Validada por persona") : null, exc,
      h("div", { class: "titulo" }, "Resuelta, pero no va a la RFQ: ", h("strong", {}, retencion.map((c) => c.etiqueta.toLowerCase()).join("; "))),
      pendientes.length ? h("ul", {}, pendientes.map((c) => h("li", {},
        h("strong", {}, c.nombre || c.linea_id), " en revisión: ",
        [...new Set((c.motivos_detalle || []).map(textoObjeto))].join(", ") || "ver su línea"))) : null);
  }
  return h("section", { class: "resumen-revision resuelta", id: "resumen-revision" },
    h("div", { class: "titulo" }, l.validado_por_humano
      ? h("span", { class: "chip chip-val" }, "Validada por persona") : "Resuelta: no hay nada que revisar."), exc);
}
// E04.02: el LLM tradujo un fragmento no interpretado a un valor del catálogo. No se aplica solo: la persona lo
// confirma con un clic (queda como corrección humana y la línea se vuelve a verificar con el set).
export function bloquePropuestasLLM(l) {
  const pendientes = ((l.traza || {}).llm || []).filter((p) => p.resultado === "propuesta" && l.estado !== "RESUELTA");
  const props = pendientes.filter((p) => vacio(l[p.atributo]));
  // La traducción coincide con el valor que ya tiene la línea (Sistema 1): basta con validar la línea.
  const coinciden = pendientes.filter((p) => !vacio(l[p.atributo]) && String(l[p.atributo]) === String(p.valor));
  if (!props.length && !coinciden.length) return null;
  return h("section", { class: "propuesta-llm", id: "propuesta-llm", "aria-label": "Propuesta del LLM" },
    h("div", { class: "titulo" }, "Recomendación del LLM para el texto no interpretado"),
    coinciden.length ? h("ul", {}, coinciden.map((p) => h("li", {},
      h("span", {}, `«${p.texto}» = ${ETIQ_CAMPO[p.atributo] || p.atributo} `, h("strong", {}, p.valor),
        h("span", { class: "suave" }, " · coincide con el valor de la línea")),
      h("button", { type: "button", class: "btn btn-mini", onclick: () => validarLinea() }, "Validar línea")))) : null,
    h("ul", {}, props.map((p) => h("li", {},
      h("span", {}, `${ETIQ_CAMPO[p.atributo] || p.atributo}: `, h("strong", {}, p.valor), ` (de «${p.texto}»)`,
        p.razon ? h("span", { class: p.razon.startsWith("coincide") ? "suave" : "aviso-propuesta" }, ` · ${p.razon}`) : null),
      h("button", { type: "button", class: "btn btn-mini", "data-campo": p.atributo,
        onclick: () => aplicarPropuesta(p) }, "Aplicar")))),
    h("p", { class: "nota" }, "Al aplicarla cuenta como corrección manual y se vuelve a comprobar el set."));
}
export async function aplicarPropuesta(p) {
  try {
    const actualizada = await api(`/api/runs/${st.run.id}/lines/${st.linea.linea_id}`,
      { method: "PATCH", body: { [p.atributo]: p.valor } });
    anunciar("Propuesta aplicada");
    await refrescar(actualizada);
    msgPanel("Propuesta aplicada. La línea queda marcada como editada.", "ok");
  } catch (e) {
    msgPanel(e.message);
  }
}
export const ETIQ_RESULTADO_LLM = { aceptada: "aceptada por el motor", propuesta: "propuesta pendiente",
  propuesta_aplicada: "propuesta aplicada por una persona", rechazada: "rechazada", sin_propuesta: "sin propuesta",
  confirmada: "confirmada: coincide con el motor" };
export function textoLLM(p) {
  if (p.resultado === "sin_propuesta") return `«${p.fragmento}»: el LLM no propuso ninguna interpretación`;
  const destino = p.valor ? ` → ${p.valor}` : "";
  const razon = p.resultado === "confirmada" ? "" : (p.razon ? ` (${p.razon})` : "");
  const res = p.resultado === "confirmada" && p.razon ? `confirmada: ${p.razon}` : (ETIQ_RESULTADO_LLM[p.resultado] || p.resultado);
  return `${ETIQ_CAMPO[p.atributo] || p.atributo} «${p.texto}»${destino}: ${res}${razon}`;
}
export function panelLinea() {
  const l = st.linea;
  const campos = {};
  const formulario = h("form", { class: "campos", id: "form-linea", onsubmit: (e) => { e.preventDefault(); guardarCambios(); } });
  const cambios = () => Object.entries(campos).filter(([k, inp]) => {
    const original = valorOriginal(l, k);
    return inp.value.trim() !== original;
  });
  const actualizarBotones = () => {
    const hay = cambios().length > 0;
    campos && Object.values(campos).forEach((inp) => {
      inp.classList.toggle("cambiado", inp.value.trim() !== valorOriginal(l, inp.name));
    });
    const bg = $("#btn-guardar");
    if (bg) bg.disabled = !hay;
  };
  const campo = (clave, etiqueta, tipo = "text", ancho = false) => {
    const actual = l[clave];
    const sistema = (l.traza.valores_sistema || {})[clave];
    const input = h("input", {
      name: clave, type: tipo, value: actual === null || actual === undefined ? "" : String(actual),
      placeholder: clave === "acabado" && actual === null && l.estado_acabado === "ALCANCE_AMBIGUO" ? SIN_DETERMINAR : null,
      ...(tipo === "number" ? { min: "1", step: "1" } : {}),
      "aria-describedby": `sis-${clave}`,
      oninput: actualizarBotones,
    });
    campos[clave] = input;
    const sistemaTxt = clave === "acabado" ? textoAcabado(sistema, l.estado_acabado)
      : (sistema === null || sistema === undefined || sistema === "" ? "vacío" : sistema);
    return h("label", { class: ancho ? "ancho" : "" }, etiqueta,
      input,
      h("span", { class: "sistema", id: `sis-${clave}` }, `En el sistema: ${sistemaTxt}`));
  };
  ATRIBUTOS.forEach(([k, t]) => formulario.append(campo(k, t)));
  formulario.append(campo("cantidad", "Cantidad", "number"));

  const historial = (l.traza.edicion_humana || []);
  const trazaAtr = l.traza.atributos || {};
  // Cantidad: CANT. del MTO × unidades por set = cantidad final (I03.02.a-08).
  // Cargas anteriores sin traza de cantidad: se reconstruye de la marca «I03.01.b xN» y de la cantidad final.
  const tc = l.traza.cantidad || (() => {
    const m = (l.flags || []).map((f) => /^I03.01.b x(\d+)/.exec(f)).find(Boolean);
    const mult = m ? Number(m[1]) : (l.flags || []).some((f) => f.startsWith("I03.01.d")) ? null : 1;
    return l.cantidad != null && mult ? { mto: l.cantidad / mult, multiplicidad: mult, fragmento: m ? `×${mult}` : null } : null;
  })();
  const decCant = (l.traza.decisiones || []).filter((d) => d.atributo === "cantidad");
  const filaCantidad = tc || decCant.length ? h("tr", {},
    h("td", {}, "Cantidad"),
    h("td", {}, tc && tc.fragmento ? tc.fragmento : tc && tc.mto != null ? `CANT. ${tc.mto}` : celdaVacia()),
    h("td", {}, tc && tc.mto != null
      ? `${tc.mto}${tc.multiplicidad != null && tc.fragmento ? ` × ${tc.multiplicidad} por set` : ""}` : celdaVacia()),
    h("td", {}, l.cantidad != null ? String(l.cantidad) : celdaVacia()),
    h("td", {}, ((tc && tc.fuentes) || decCant).map(enlaceRegla))) : null;
  const filasTraza = Object.keys(trazaAtr).map((attr) => {
    const t = trazaAtr[attr];
    return h("tr", {},
      h("td", {}, ETIQ_CAMPO[attr] || attr),
      h("td", {}, t.fragmento || celdaVacia()),
      h("td", {}, t.original || celdaVacia()),
      h("td", {}, t.normalizado || celdaVacia()),
      h("td", {}, ETIQ_COMPONENTE[t.componente] || t.componente || "", (t.fuentes || []).map(enlaceRegla),
        (t.flags || []).filter((f) => f !== "EDITADO_HUMANO").map((f) =>
          h("div", { class: "suave", style: "font-size:12px" }, f))),
    );
  });

  // Atributos sin valor (no tienen traza propia): fila con las reglas que explican por qué faltan, sacadas de los
  // motivos de ese atributo y de las marcas de la línea (p. ej. E03.03 «sin calidad propia»).
  const MARCA_ATRIBUTO = { "E03.03": "calidad" };
  const idsEn = (texto) => textoConReglas(texto).filter((x) => x instanceof Node).map((x) => x.dataset.regla);
  ATRIBUTOS.map(([attr]) => attr).filter((attr) => !trazaAtr[attr]).forEach((attr) => {
    const ids = [...new Set([
      ...(l.motivos_detalle || []).filter((d) => d.objeto === attr).flatMap((d) => idsEn(d.detalle || "")),
      ...(l.flags || []).map((f) => f.split(" ")[0]).filter((r) => MARCA_ATRIBUTO[r] === attr)])];
    const marcas = (l.flags || []).filter((f) => MARCA_ATRIBUTO[f.split(" ")[0]] === attr);
    filasTraza.push(h("tr", {},
      h("td", {}, ETIQ_CAMPO[attr] || attr), h("td", {}, celdaVacia()), h("td", {}, celdaVacia()), h("td", {}, celdaVacia()),
      h("td", {}, ids.map((r) => enlaceRegla({ regla: r })),
        marcas.map((f) => h("div", { class: "suave", style: "font-size:12px" }, f.split(" ").slice(1).join(" "))))));
  });

  const panel = h("aside", { class: "panel", id: "panel-linea", tabindex: "-1", "aria-label": `Detalle de la línea ${l.linea_id}` },
    h("div", { class: "cab" },
      h("h2", {}, `Item ${l.item_origen} · ${l.nombre || "Componente sin nombre"}`,
        h("span", { class: "suave linea-id" }, ` · Línea ${l.linea_id}`)),
      h("button", { type: "button", class: "cerrar", "aria-label": "Cerrar detalle", onclick: cerrarPanel }, "×"),
    ),
    resumenRevision(l),
    resumenAvisos(l),
    bloquePropuestasLLM(l),
    l.validado_sin_calidad ? h("div", { style: "margin-bottom:8px" },
      h("span", { class: "chip chip-val-sin-cal", id: "marca-sin-calidad" }, MARCA_SIN_CALIDAD)) : null,
    h("details", { class: "editar-linea", id: "editar-linea", open: st.editarAbierto ? true : null,
      ontoggle: (e) => { st.editarAbierto = e.target.open; } },
      h("summary", { class: "btn" }, "Editar línea"),
      h("div", { class: "editar-cuerpo" },
        formulario,
        l.acabado === null ? h("div", { class: "acabado-validar" },
          h("label", {}, "Acabado (sin determinar en el MTO)",
            h("select", { id: "sel-acabado", name: "acabado_validar", "aria-describedby": "ayuda-acabado" },
              h("option", { value: "" }, "Elija un acabado…"),
              (st.run.opciones_acabado || []).map((o) => h("option", { value: o }, o)),
              h("option", { value: VALOR_SIN_ACABADO }, SIN_ACABADO))),
          h("p", { class: "suave", id: "ayuda-acabado", style: "font-size:13px" },
            "La elección queda registrada en la auditoría como decisión de la persona.")) : null,
        h("div", { class: "acciones" },
          h("button", { type: "button", class: "btn", id: "btn-guardar", disabled: true, onclick: guardarCambios }, "Guardar cambios"),
          h("button", { type: "button", class: "btn btn-primario", id: "btn-validar", onclick: validarLinea }, "Validar línea"),
        ))),
    h("div", { id: "panel-msg" }),
    seccionAcabado(l),
    seccionSet(l),
    seccionModalidad(l),

    historial.length ? h("div", {}, h("h3", {}, "Cambios hechos por una persona"),
      h("ul", { class: "historial" }, historial.map((e) => h("li", {},
        `${ETIQ_CAMPO[e.campo] || e.campo}: ${textoValor(e.antes)} → ${textoValor(e.despues)}`,
        ` (en el sistema: ${textoValor(e.sistema)})`)))) : null,

    l.traza.equivalencia ? h("details", { class: "plegable", id: "plegable-norma" },
      h("summary", {}, "Validación de la equivalencia normativa"), seccionEquivalencia(l)) : null,

    h("details", { class: "plegable", id: "plegable-traza" },
      h("summary", {}, "Fila original y traza"),
      h("dl", {},
        h("dt", {}, "Texto de la fila"), h("dd", {}, h("pre", {}, l.traza.fila_texto || "")),
        h("dt", {}, "Segmento"), h("dd", {}, `${(l.traza.segmento || {}).texto || ""} · ${ETIQ_COMPONENTE[(l.traza.segmento || {}).componente] || ""}`),
        (l.traza.descriptores || []).length ? h("dt", {}, "Descriptores de forma") : null,
        (l.traza.descriptores || []).length ? h("dd", {}, h("ul", {}, l.traza.descriptores.map((d) => h("li", {}, textoDescriptor(d))))) : null,
        (l.traza.llm || []).length ? h("dt", {}, "Respaldo LLM") : null,
        (l.traza.llm || []).length ? h("dd", { id: "traza-llm" }, h("ul", {}, l.traza.llm.map((p) => h("li", {}, textoLLM(p))))) : null,
      ),
      filasTraza.length ? h("table", { "aria-label": "Traza por atributo" },
        h("thead", {}, h("tr", {}, h("th", {}, "Atributo"), h("th", {}, "En la fila"), h("th", {}, "Original"), h("th", {}, "Normalizado"), h("th", {}, "Origen"))),
        h("tbody", {}, filasTraza, filaCantidad)) : null),
  );
  // Los campos existen en el DOM despues de construir el formulario; calcular estado inicial.
  setTimeout(actualizarBotones, 0);
  return panel;
}

export function textoValor(v) { return vacio(v) ? "vacío" : String(v); }

export function valorOriginal(l, clave) {
  const v = l[clave];
  return v === null || v === undefined ? "" : String(v);
}

export function leerFormulario() {
  const form = $("#form-linea");
  const datos = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    datos[el.name] = el.value;
  }
  return datos;
}

export function cambiosDelFormulario() {
  const l = st.linea;
  const datos = leerFormulario();
  const cambios = {};
  for (const [k, v] of Object.entries(datos)) {
    const nuevo = v.trim();
    if (nuevo !== valorOriginal(l, k)) cambios[k] = nuevo === "" && k !== "acabado" ? null : nuevo;
  }
  return cambios;
}

export function msgPanel(texto, tipo = "error") {
  const box = $("#panel-msg");
  if (!box) return;
  box.replaceChildren(texto ? h("div", { class: tipo === "ok" ? "panel-ok" : "panel-error", role: tipo === "ok" ? "status" : "alert" }, texto) : null);
}

export async function guardarCambios() {
  const cambios = cambiosDelFormulario();
  if (Object.keys(cambios).length === 0) return true;
  try {
    const actualizada = await api(`/api/runs/${st.run.id}/lines/${st.linea.linea_id}`, { method: "PATCH", body: cambios });
    anunciar("Cambios guardados");
    await refrescar(actualizada);
    msgPanel("Cambios guardados. La línea queda marcada como editada.", "ok");
    return true;
  } catch (e) {
    msgPanel(e.message);
    return false;
  }
}

export async function validarLinea(opciones) {
  const desdeSet = !!(opciones && opciones.desdeSet === true);
  // El guardado re-dibuja el panel (y el selector de acabado): se lee la elección antes.
  const eleccionAcabado = $("#sel-acabado") ? $("#sel-acabado").value : "";
  if (Object.keys(cambiosDelFormulario()).length > 0) {
    const ok = await guardarCambios();
    if (!ok) return;
  }
  const l = st.linea;
  let acabado;
  if (l.acabado === null) {
    const v = eleccionAcabado;
    if (!v) {
      msgPanel("Elija el acabado de la línea (lista o «Sin acabado») antes de validar.");
      return;
    }
    acabado = v === VALOR_SIN_ACABADO ? "" : v;
  }
  // Validar sin calidad exige confirmacion explicita; cancelar deja la linea en revision.
  let sinCalidad = false;
  if (l.calidad === null || l.calidad === undefined) {
    const cuerpoCal = [
      h("p", {}, "Esta línea no tiene calidad en el MTO. Si la valida, se crea sin calidad y queda marcada como validada por una persona sin calidad."),
    ];
    sinCalidad = await confirmar({
      titulo: "Validar sin calidad", cuerpo: cuerpoCal, requiereCheck: true,
      textoOk: "Validar sin calidad", textoCheck: TEXTO_SIN_CALIDAD_CHECK,
    });
    if (!sinCalidad) return;
  }
  const enviar = (reconocer) => api(`/api/runs/${st.run.id}/lines/${l.linea_id}/validate`, {
    method: "POST",
    body: { reconocer_incoherencias: reconocer, confirmar_sin_calidad: sinCalidad,
      ...(reconocer && st.excepcion ? st.excepcion() : {}),
      ...(acabado === undefined ? {} : { acabado }) },
  });
  try {
    let actualizada;
    try {
      actualizada = await enviar(false);
    } catch (e) {
      // S01.02: el servidor rechaza sin confirmar (409) y dice que incoherencias y alcance de set hay.
      if (e.status !== 409 || !e.detalle) throw e;
      if (!await confirmarIncoherencias(desdeSet, e.detalle)) return;
      actualizada = await enviar(true);
    }
    anunciar(`Línea ${l.linea_id} validada por persona`);
    await refrescar(actualizada);
    if ((actualizada.traza || {}).excepcion) {
      msgPanel(actualizada.estado_set === "EN_REVISION"
        ? "Excepción autorizada y registrada. Saldrá en la RFQ, identificada como excepción, cuando su set esté resuelto."
        : "Excepción autorizada y registrada. Sale en la RFQ identificada como excepción.", "ok");
      return;
    }
    msgPanel(actualizada.validado_sin_calidad
      ? "Línea validada por persona sin calidad."
      : "Línea validada por persona.", "ok");
  } catch (e) {
    msgPanel(e.message);
  }
}

// Dialogo de confirmacion de incoherencias. El texto y las listas vienen del servidor (409 detalle):
// alcance_set son los motivos que afectan a todo el set (composicion ambigua, medida de set).
export function confirmarIncoherencias(desdeSet, detalle) {
  const incs = detalle.incoherencias || [];
  const alcance = detalle.alcance_set || [];
  const otras = incs.filter((t) => !alcance.includes(t));
  const cuerpo = [
    h("p", {}, desdeSet
      ? "Aceptar el set tal cual vale para todos sus componentes: los que sólo tenían la incoherencia de set pasan a resueltos, marcados como «aceptado en set»."
      : "Esta línea tiene incoherencias que el sistema ha detectado. Revise los valores antes de validarla:"),
  ];
  if (alcance.length) {
    cuerpo.push(h("p", { class: "suave", style: "font-size:13px" }, "Alcance del set (afecta a todos sus componentes):"),
      h("ul", { class: "alcance-set" }, alcance.map((t) => h("li", {}, t))));
  }
  if (otras.length) cuerpo.push(h("ul", {}, otras.map((t) => h("li", {}, t))));
  // H03.02: aceptar una incoherencia es una excepción autorizada; las especificaciones no se modifican.
  const autor = h("input", { type: "text", id: "exc-autorizador", autocomplete: "name", placeholder: "Nombre y cargo" });
  const just = h("textarea", { id: "exc-justificacion", rows: "2", placeholder: "Por qué se acepta esta especificación" });
  cuerpo.push(h("p", { class: "suave", style: "font-size:13px" },
    "Es una excepción: la especificación se conserva tal cual y queda registrado quién la autoriza, cuándo y por qué. ",
    "Se exporta identificada y no cuenta como automatización. Si la especificación cambia, la excepción caduca."),
    h("div", { class: "campos-exc" }, h("label", {}, "Autorizado por", autor), h("label", {}, "Justificación", just)));
  st.excepcion = () => ({ autorizado_por: autor.value.trim(), justificacion: just.value.trim() });
  return confirmar({ campos: [autor, just],
    titulo: desdeSet ? "Aceptar el set tal cual" : "Validar con incoherencias", cuerpo, requiereCheck: true,
    textoOk: desdeSet ? "Aceptar el set" : "Validar línea",
    textoCheck: desdeSet ? "He revisado la incoherencia del set y la acepto" : undefined,
  });
}
