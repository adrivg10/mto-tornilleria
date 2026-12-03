/* MTO tornilleria · Pantalla de líneas: cabecera, filtros, pestañas, tabla, reglas y catálogos. */
import { $, CLASE_MODALIDAD, ETIQ_ATRIBUTO_FILTRO, ETIQ_CATEGORIA, ETIQ_MODALIDAD, SISTEMAS_UI, VISTAS, api, badgeFuente, h, mostrarAviso, ocultarAviso, reglaDe, st } from "./nucleo.js";
import { verRegla } from "./dialogos.js";
import { setOcupado } from "./carga.js";
import { irAEvaluacion } from "./kpi.js";
import { contarRevision, filtrarMotivo, limpiarFiltros, recargar, renderCuerpo } from "./tabla.js";

/* ---------- pantalla 2: lineas ---------- */
export async function abrirCarga(id) {
  ocultarAviso();
  st.linea = null;
  st.vista = "todas"; st.pestana = "lineas"; st.reglaFoco = null; st.motivo = ""; st.atributo = ""; st.q = "";
  try {
    st.run = await api(`/api/runs/${id}`);
    if (!st.reglas) st.reglas = (await api("/api/reglas")).reglas;
  } catch (e) {
    pantallaError(e.message);
    return;
  }
  $("#nav-nueva").hidden = false;
  document.title = `${st.run.nombre_fichero} · MTO tornillería`;
  $("#vista").replaceChildren(h("div", { class: "progreso" }, "Cargando líneas…"));
  try {
    await cargarLineas();
  } catch (e) {
    pantallaError(e.message, id);
    return;
  }
  renderPantallaLineas();
}

export function pantallaError(mensaje, idCarga) {
  $("#nav-nueva").hidden = false;
  $("#vista").replaceChildren(h("div", { class: "tarjeta cargar" },
    h("h2", {}, "No se pudo abrir la carga"),
    h("p", { class: "suave" }, mensaje),
    h("div", { class: "acciones" },
      idCarga ? h("button", { type: "button", class: "btn", onclick: () => abrirCarga(idCarga) }, "Reintentar") : null,
      h("a", { class: "btn btn-primario", href: "#/" }, "Cargar otro MTO"),
    ),
  ));
}

export async function cargarLineas() {
  const p = new URLSearchParams({ vista: st.vista });
  if (st.motivo) p.set("motivo", st.motivo);
  if (st.atributo) p.set("atributo", st.atributo);
  if (st.q.trim()) p.set("q", st.q.trim());
  const r = await api(`/api/runs/${st.run.id}/lines?${p.toString()}`);
  st.lineas = r.lineas;
}

export async function refrescar(lineaActualizada) {
  st.run = await api(`/api/runs/${st.run.id}`);
  await cargarLineas();
  if (lineaActualizada) st.linea = lineaActualizada;
  // Una accion (PATCH/validar) puede cambiar hermanas: el set se vuelve a pedir al servidor.
  await cargarSet();
  renderPantallaLineas(true);
}

// Vista del set (misma fila del MTO) desde el servidor. El front no calcula coherencia.
export async function cargarSet() {
  const l = st.linea;
  if (!l || !st.run) { st.set = null; return; }
  try {
    const s = await api(`/api/runs/${st.run.id}/sets/${encodeURIComponent(l.item_origen)}`);
    if (st.linea && String(st.linea.item_origen) === String(l.item_origen)) st.set = s;
  } catch (_) {
    st.set = null;
  }
}

export function renderPantallaLineas(soloContenido) {
  if (!soloContenido) {
    $("#vista").replaceChildren(
      h("div", { id: "cab" }), h("div", { id: "filtros-wrap" }),
      h("div", { id: "cuerpo" }),
    );
    $("#modo").hidden = false;
  }
  renderCab();
  renderFiltros();
  renderCuerpo();
}

// Reprocesar la misma fuente con otro sistema (carga nueva; las ediciones humanas no se arrastran).
export async function reprocesar(n) {
  ocultarAviso();
  setOcupado(true, `Reprocesando con el Sistema ${n}…`);
  try {
    const r = await api(`/api/runs/${st.run.id}/reprocesar?sistema=${n}`, { method: "POST" });
    location.hash = `#/carga/${r.id}`;
  } catch (e) {
    setOcupado(false);
    mostrarAviso(e.message);
  }
}

export function controlReprocesar() {
  const otros = SISTEMAS_UI.filter((s) => s.n !== st.run.sistema);
  const sel = h("select", {
    id: "reprocesar-sistema", "aria-label": "Sistema para reprocesar esta carga",
    onchange: (e) => { btn.textContent = `Reprocesar con Sistema ${e.target.value}`; },
  }, otros.map((s) => h("option", { value: String(s.n) }, `Sistema ${s.n} · ${s.lema}`)));
  const btn = h("button", {
    type: "button", class: "btn", id: "btn-reprocesar", onclick: () => reprocesar(Number(sel.value)),
  }, `Reprocesar con Sistema ${otros[0].n}`);
  return h("div", { class: "reprocesar" }, sel, " ", btn);
}

export function modoTexto() {
  return st.run ? st.run.modo : "";
}

export function renderCab() {
  const r = st.run;
  const res = r.resumen;
  const chipsMotivo = [
    ["FALTA_DATO_MTO", "chip-falta"], ["INCOHERENCIA", "chip-inc"], ["INCERTIDUMBRE_SISTEMA", "chip-incert"],
  ].map(([cat, clase]) => h("button", {
    type: "button", class: `chip ${clase}`, "aria-pressed": st.motivo === cat ? "true" : "false",
    title: `Mostrar solo las líneas con: ${ETIQ_CATEGORIA[cat]}`,
    onclick: () => filtrarMotivo(st.motivo === cat ? "" : cat),
  }, `${ETIQ_CATEGORIA[cat]}: ${res.por_motivo[cat]}`));

  $("#cab").replaceChildren(
    h("div", { class: "cab-carga" },
      h("div", {},
        h("h1", { text: r.nombre_fichero }),
        h("div", { class: "meta" }, `Cargado el ${fecha(r.creado)} · ${r.filas_origen} filas de origen · Modo: ${modoTexto()}`),
        h("div", { class: "sistema-activo" },
          h("span", { class: "chip chip-sistema", id: "chip-sistema" }, `${r.etiqueta} · ${r.lema}`),
          controlReprocesar()),
      ),
      h("div", { class: "acciones-export" },
        h("a", { class: "btn btn-primario", href: `/api/runs/${r.id}/export/rfq.xlsx`, download: "" }, "Exportar RFQ (.xlsx)"),
        h("a", { class: "btn", href: `/api/runs/${r.id}/export/ingenieria.xlsx`, download: "" }, "Exportar cola de ingeniería (.xlsx)"),
      ),
    ),
    h("div", { class: "kpis", role: "list", "aria-label": "Resumen de la carga" },
      kpi(res.lineas, "Líneas"),
      kpi(res.lineas_set_resuelto ?? res.resueltas, "Resueltas (set completo)"),
      kpi(res.lineas_set_en_revision ?? res.en_revision, "En revisión"),
      kpi(res.validadas_por_humano, "Validadas por persona"),
    ),
    h("div", { class: "modalidades", id: "modalidades", "aria-label": "Lineas por modalidad" },
      Object.entries(res.por_modalidad || {}).map(([m, n]) =>
        h("span", { class: `chip ${CLASE_MODALIDAD[m]}`, "data-modalidad": m }, `${ETIQ_MODALIDAD[m]}: ${n}`))),
    h("div", { class: "motivos-resumen" },
      h("span", { class: "etq" }, "En revisión por motivo (pulse para filtrar):"), chipsMotivo),
  );
}

export function kpi(n, etiqueta) {
  return h("div", { class: "kpi", role: "listitem" }, h("div", { class: "num" }, String(n)), h("div", { class: "etq" }, etiqueta));
}

export function fecha(iso) {
  try {
    return new Date(iso).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" });
  } catch (_) { return iso; }
}

export function renderFiltros() {
  const res = st.run.resumen;
  const conteo = { todas: res.lineas, revision: contarRevision(res), resueltas: res.lineas_set_resuelto ?? res.resueltas };
  const tabs = h("div", { class: "pestanas", role: "tablist", "aria-label": "Vistas de líneas" },
    VISTAS.map(([v, txt]) => h("button", {
      type: "button", role: "tab", class: "pestana",
      "aria-selected": st.pestana === "lineas" && st.vista === v ? "true" : "false",
      onclick: () => cambiarVista(v),
    }, txt, h("span", { class: "n" }, `(${conteo[v]})`))),
    ...PESTANAS_REFERENCIA.map(([id, txt, tipo]) => h("button", {
      type: "button", role: "tab", class: "pestana", id: `pestana-${id}`,
      "aria-selected": st.pestana === id ? "true" : "false", onclick: () => irAPestana(id),
    }, txt, tipo && st.reglas ? h("span", { class: "n" }, `(${st.reglas.filter((r) => r.tipo === tipo).length})`) : null)));
  const descargarReglas = h("a", { class: "btn", id: "descargar-reglas", href: "/api/reglas.xlsx", download: "" },
    "Descargar reglas, hipótesis e incidencias (.xlsx)");
  if (st.pestana === "evaluacion") {
    const descargarKpi = h("a", { class: "btn", id: "descargar-kpi", download: "",
      href: `/api/runs/${st.run.id}/kpi.xlsx?${new URLSearchParams(st.supuestos || {})}`,
      onclick: (e) => { e.currentTarget.href = `/api/runs/${st.run.id}/kpi.xlsx?${new URLSearchParams(st.supuestos || {})}`; } },
      "Exportar KPI (.xlsx)");
    $("#filtros-wrap").replaceChildren(tabs, h("div", { class: "filtros" }, descargarKpi),
      h("div", { class: "pestanas sub-pestanas", role: "tablist", "aria-label": "Evaluación" },
      [["negocio", "Negocio"], ["hipotesis", "Hipótesis"], ["rendimiento", "Rendimiento"], ["supuestos", "Supuestos"]].map(([id, txt]) => h("button", {
        type: "button", role: "tab", class: "pestana", id: `kpi-${id}`, "aria-selected": st.subEval === id ? "true" : "false",
        onclick: () => { st.subEval = id; renderFiltros(); renderCuerpo(); } }, txt))));
    return;
  }
  if (["hipotesis", "politicas"].includes(st.pestana)) {
    $("#filtros-wrap").replaceChildren(tabs, h("div", { class: "filtros" }, descargarReglas));
    return;
  }
  if (st.pestana === "catalogos") {
    const buscarCat = h("input", {
      type: "search", id: "f-buscar-catalogo", placeholder: "Valor, norma, calidad…", value: st.qCat,
      "aria-label": "Buscar en los catálogos",
      oninput: (e) => { st.qCat = e.target.value; renderCuerpo(); },
    });
    $("#filtros-wrap").replaceChildren(tabs, h("div", { class: "filtros" }, h("label", {}, "Buscar", buscarCat),
      h("a", { class: "btn", id: "descargar-catalogos", href: "/api/catalogos.xlsx", download: "" }, "Descargar catálogos (.xlsx)")));
    return;
  }
  if (st.pestana === "reglas") {
    const buscarRegla = h("input", {
      type: "search", id: "f-buscar-regla", placeholder: "Id, título, regla principal, fuente…", value: st.qRegla,
      "aria-label": "Buscar en las reglas",
      oninput: (e) => { st.qRegla = e.target.value; renderCuerpo(); },
    });
    $("#filtros-wrap").replaceChildren(tabs, h("div", { class: "filtros" }, h("label", {}, "Buscar", buscarRegla),
      descargarReglas));
    return;
  }

  const selMotivo = h("select", {
    id: "f-motivo", "aria-label": "Filtrar por causa",
    onchange: (e) => { st.motivo = e.target.value; recargar(); },
  }, h("option", { value: "" }, "Todas las causas"),
    Object.entries(ETIQ_CATEGORIA).map(([cat, txt]) =>
      h("option", { value: cat, selected: st.motivo === cat ? true : null }, txt)));

  const atributos = Object.keys(res.por_atributo || {});
  if (st.atributo && !atributos.includes(st.atributo)) atributos.push(st.atributo);
  const selAtributo = h("select", {
    id: "f-atributo", "aria-label": "Filtrar por atributo",
    onchange: (e) => { st.atributo = e.target.value; recargar(); },
  }, h("option", { value: "" }, "Cualquier atributo"),
    atributos.sort((a, b) => (ETIQ_ATRIBUTO_FILTRO[a] || a).localeCompare(ETIQ_ATRIBUTO_FILTRO[b] || b, "es"))
      .map((a) => h("option", { value: a, selected: st.atributo === a ? true : null },
        `${ETIQ_ATRIBUTO_FILTRO[a] || a} (${res.por_atributo[a] || 0})`)));

  let temporizador = null;
  const buscar = h("input", {
    type: "search", id: "f-buscar", placeholder: "Item, nombre o texto de la fila", value: st.q,
    "aria-label": "Buscar en las líneas",
    oninput: (e) => {
      st.q = e.target.value;
      clearTimeout(temporizador);
      temporizador = setTimeout(() => recargar({ conFiltros: false }), 250);
    },
  });

  $("#filtros-wrap").replaceChildren(
    tabs,
    h("div", { class: "filtros" },
      h("label", {}, "Causa", selMotivo),
      h("label", {}, "Atributo", selAtributo),
      h("label", {}, "Buscar", buscar),
      (st.motivo || st.atributo || st.q) ? h("button", { type: "button", class: "btn", onclick: limpiarFiltros }, "Quitar filtros") : null,
    ),
  );
}

export function cambiarVista(v) {
  st.vista = v;
  st.pestana = "lineas";
  recargar();
}

// Pestaña «Reglas»: tabla común con todas las reglas. id = regla a la que saltar (null: solo abrir la pestaña).
// Pestañas de referencia: [id, texto, tipo de entrada que cuenta].
export const PESTANAS_REFERENCIA = [["reglas", "Reglas", "regla"], ["catalogos", "Catálogos", null],
  ["hipotesis", "Hipótesis", "hipotesis"], ["politicas", "Políticas", null], ["evaluacion", "Evaluación (KPI)", null]];
export async function irAPestana(id) {
  if (id === "reglas") return irARegla(null);
  if (id === "catalogos") return irACatalogo(null);
  if (id === "evaluacion") return irAEvaluacion();
  try {
    if (!st.reglas) st.reglas = (await api("/api/reglas")).reglas;
    if (id === "politicas" && !st.politicas) st.politicas = (await api("/api/politicas")).politicas;
  } catch (e) { mostrarAviso(e.message); return; }
  st.pestana = id;
  renderFiltros();
  renderCuerpo();
}
// «Ver en su pestaña»: cada entrada en la estructura que le corresponde.
export async function irAEntrada(id) {
  const r = reglaDe(id);
  if (!r || r.tipo === "regla") return irARegla(id);
  if (r.tipo === "conocimiento") {
    const c = (st.catalogos || []).find((x) => (x.entradas || []).includes(r.regla));
    return irACatalogo(c ? c.id : null);
  }
  if (r.tipo !== "hipotesis") return;   // las incidencias no tienen pestaña: se definen desde su motivo
  await irAPestana("hipotesis");
  const el = document.getElementById(`entrada-${r.regla}`);
  if (el) { el.classList.add("regla-foco"); el.scrollIntoView({ block: "center", behavior: "smooth" }); }
}
export async function irARegla(id) {
  try {
    if (!st.reglas) st.reglas = (await api("/api/reglas")).reglas;
  } catch (e) { mostrarAviso(e.message); return; }
  st.pestana = "reglas";
  st.reglaFoco = id ? resolverRegla(id) : null;
  if (st.reglaFoco) st.qRegla = "";
  renderFiltros();
  renderCuerpo();
  if (st.reglaFoco) {
    const fila = document.getElementById(`regla-${st.reglaFoco}`);
    if (fila) { fila.scrollIntoView({ block: "center", behavior: "smooth" }); fila.focus({ preventScroll: true }); }
  }
}
// Id que muestra la interfaz: la variante (I01.04) para un caso del motor (I01.04.b, «N03.01.a:G5»); los
// códigos de incidencia y las hipótesis se muestran tal cual.
export function resolverRegla(id) {
  const ids = new Set((st.reglas || []).map((r) => r.regla));
  const base = String(id).split(":")[0];
  if (ids.has(base)) return base;
  const m = /^([A-Z]\d\d\.\d\d)\.[a-z]$/.exec(base);
  return m && ids.has(m[1]) ? m[1] : base;
}
// Caso concreto (con su fuente y fundamento) dentro de la variante; null si el id no es un caso.
export function casoDe(id) {
  const base = String(id).split(":")[0];
  const v = reglaDe(base);
  return v && v.casos ? v.casos.find((c) => c.regla === base) || null : null;
}

// Catalogos que usa una regla (o sus casos): la relacion viene del registro de reglas, en las «entradas» de cada catalogo.
export function catalogosDeRegla(rid) {
  const v = reglaDe(rid);
  const claves = [rid, ...((v && v.casos) || []).map((c) => c.regla)];
  return (st.catalogos || []).filter((c) => (c.entradas || []).some((e) => claves.includes(e)));
}
export async function irACatalogo(id) {
  try {
    if (!st.catalogos) cargarCatalogos(await api("/api/catalogos"));
    if (!st.reglas) st.reglas = (await api("/api/reglas")).reglas;
  } catch (e) { mostrarAviso(e.message); return; }
  st.pestana = "catalogos";
  renderFiltros();
  renderCuerpo();
  if (id) { const sec = document.getElementById(`catalogo-${id}`); if (sec) sec.scrollIntoView({ block: "start" }); }
}
export function tablaCatalogo(c, filas) {
  return h("table", { class: "lineas tabla-catalogo", "aria-label": `Catálogo: ${c.titulo}` },
    h("thead", {}, h("tr", {}, c.columnas.map(([, t]) => h("th", { scope: "col" }, t)))),
    h("tbody", {}, filas.map((f) => h("tr", {}, c.columnas.map(([k]) => h("td", {}, f[k] || ""))))));
}
export function cargarCatalogos(datos) {
  st.catalogos = datos.catalogos;
  st.seccionesCat = datos.secciones || [];
}
export function fichaCatalogo(c) {
  const fila = (etq, txt) => txt ? h("div", {}, h("dt", {}, etq), h("dd", {}, txt)) : null;
  return h("dl", { class: "ficha-catalogo" },
    fila("Definición", c.definicion || c.descripcion), fila("Condiciones de aplicación", c.condiciones),
    fila("Consecuencia", c.consecuencia));
}
export function vistaCatalogos() {
  const q = st.qCat.trim().toLowerCase();
  const cats = st.catalogos || [];
  const seccionCatalogo = (c) => {
    const filas = c.filas.filter((f) => !q || Object.values(f).some((v) => String(v).toLowerCase().includes(q)));
    if (q && !filas.length) return null;
    return h("section", { class: "catalogo", id: `catalogo-${c.id}` },
      h("h3", {}, c.titulo, " ",
        c.naturaleza ? h("span", { class: "chip chip-neutro chip-mini" }, c.naturaleza) : null, " ",
        h("button", {
          type: "button", class: "chip chip-neutro chip-mini badge-fuente enlace-regla", "data-regla": c.regla,
          title: "Pulse para ver la regla", onclick: () => verRegla(c.regla),
        }, c.regla)),
      fichaCatalogo(c),
      (c.entradas || []).length ? h("p", { class: "entradas-catalogo" }, h("span", { class: "suave" }, "Entradas que usan esta tabla: "),
        ...c.entradas.map((x) => chipEntrada(x))) : null,
      h("div", { class: "tabla-wrap" }, tablaCatalogo(c, filas)));
  };
  const secciones = (st.seccionesCat && st.seccionesCat.length ? st.seccionesCat : [{ id: null, titulo: "" }]).map((s) => {
    const hijos = cats.filter((c) => !s.id || c.seccion === s.id).map(seccionCatalogo).filter(Boolean);
    return hijos.length ? h("div", { class: "grupo-catalogos" }, s.titulo ? h("h2", {}, s.titulo) : null, ...hijos) : null;
  }).filter(Boolean);
  const indice = h("nav", { class: "catalogo-indice", "aria-label": "Catálogos" },
    (st.seccionesCat || []).map((s) => h("div", { class: "indice-grupo" }, h("span", { class: "etq" }, s.titulo),
      cats.filter((c) => c.seccion === s.id).map((c) =>
        h("button", { type: "button", class: "chip chip-neutro", onclick: () => irACatalogo(c.id) }, c.titulo)))));
  return h("div", {}, indice, secciones.length ? secciones
    : h("div", { class: "vacio-tabla" }, "Ningún valor de los catálogos coincide con la búsqueda."));
}

export function tablaReglas() {
  const q = st.qRegla.trim().toLowerCase();
  const reglas = (st.reglas || []).filter((r) => r.tipo === "regla").filter((r) => !q ||
    [r.regla, r.titulo, r.definicion, r.condiciones, r.consecuencia, r.principal, r.principal_titulo,
      r.bloque_titulo, ...(r.fuentes || []), ...(r.casos || []).flatMap((c) => [c.regla, c.titulo, c.definicion, c.texto])]
      .some((x) => x && String(x).toLowerCase().includes(q)));
  const fila = (r) => h("tr", {
    id: `regla-${r.regla}`, tabindex: "0", "data-regla": r.regla,
    class: st.reglaFoco === r.regla ? "regla-foco" : null,
    title: "Pulse para ver la explicación de la regla",
    onclick: () => verRegla(r.regla),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); verRegla(r.regla); } },
  },
    h("td", {}, h("code", {}, r.regla), h("div", { class: "mini-txt suave" }, `${(r.casos || []).length} ${(r.casos || []).length === 1 ? "caso" : "casos"}`)),
    h("td", {}, h("strong", {}, r.titulo || r.texto || ""), r.definicion ? h("div", { class: "mini-txt" }, r.definicion) : null),
    h("td", {}, r.consecuencia || "",
      r.hipotesis && r.hipotesis.length ? h("div", { class: "mini-txt" }, "Usa ", ...r.hipotesis.map((x) => chipEntrada(x))) : null),
    h("td", {}, badgeFuente(r), (r.niveles || []).length ? h("div", { class: "mini-txt" }, r.niveles.join(", ")) : null));
  // Agrupadas por regla principal (P01 … H04): una fila de cabecera por cada una.
  const filas = [];
  let actual = null, bloque = null;
  for (const r of reglas) {
    if (r.bloque !== bloque) {
      bloque = r.bloque;
      filas.push(h("tr", { class: "grupo-bloque", id: `bloque-${bloque}` },
        h("td", { colspan: "4" }, h("strong", {}, `${bloque} · ${r.bloque_titulo}`))));
    }
    if (r.principal !== actual) {
      actual = r.principal;
      filas.push(h("tr", { class: "grupo-principal", id: `principal-${actual}` },
        h("td", { colspan: "4" }, h("strong", {}, actual), ` · ${r.principal_titulo}`)));
    }
    filas.push(fila(r));
  }
  return h("div", { class: "tabla-wrap" },
    h("table", { class: "lineas tabla-reglas", "aria-label": "Reglas del sistema" },
      h("thead", {}, h("tr", {}, ["Variante", "Título y definición", "Consecuencia", "Fuentes"].map((c) => h("th", { scope: "col" }, c)))),
      h("tbody", {}, filas.length ? filas
        : h("tr", {}, h("td", { colspan: "4" }, h("div", { class: "vacio-tabla" }, "Ninguna regla coincide con la búsqueda."))))));
}
// Chip que abre la ficha de cualquier entrada (regla, hipótesis, conocimiento o incidencia).
export function chipEntrada(id) {
  const r = reglaDe(id);
  if (r && r.tipo === "incidencia") {   // incidencia o aviso: su nombre, nunca el código interno
    const aviso = id.startsWith("AV_");
    return h("button", { type: "button", "data-incidencia": id, title: `${r.titulo} · pulse para ver qué significa`,
      class: `chip chip-mini chip-definible ${aviso ? "chip-aviso-linea" : "chip-inc"}`,
      onclick: (e) => { e.stopPropagation(); verRegla(id); } }, r.etiqueta || r.titulo);
  }
  return h("button", { type: "button", class: "chip chip-neutro chip-mini enlace-regla", "data-regla": id,
    title: ((casoDe(id) || reglaDe(id)) || {}).titulo || id, onclick: (e) => { e.stopPropagation(); verRegla(id); } },
  resolverRegla(id));
}
