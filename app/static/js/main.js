/* MTO tornilleria · Arranque: rutas y teclado. */
import { $, api, mostrarAviso, st } from "./nucleo.js";
import { ruta } from "./carga.js";
import { cerrarPanel } from "./panel.js";

/* ---------- arranque ---------- */
async function iniciar() {
  try {
    const salud = await api("/api/health");
    st.llm = !!salud.llm;
    const chip = $("#modo");
    chip.textContent = `Modo: ${salud.modo}`;
    chip.hidden = false;
  } catch (e) {
    mostrarAviso(e.message);
  }
  ruta();
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && st.linea && !$("#dlg").open && !document.querySelector("dialog[open]")) cerrarPanel();
});
iniciar();
