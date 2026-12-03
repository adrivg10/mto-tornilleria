"""API HTTP del front MTO. Frontera: parsea HTTP y xlsx, persiste runs en JSON y delega
en mto.pipeline (procesar), app.runs (edicion/validacion/resumen) y mto.export (xlsx)."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Body, FastAPI, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from mto.salidas import export
from mto.reglas import fuentes as FUENTES
from mto.reglas import catalogos as CATALOGOS
from mto.salidas import export_referencia as EXPREF
from mto.reglas import clasificacion as CLASIF
from mto.salidas import kpi as KPI
from mto.salidas import export_kpi as EXPKPI
from mto.reglas import politicas as P
from mto.verificacion import sets as SETS
from mto.lectura.ingest import read_xlsx, IngestError
from mto.model import PipelineConfig
from mto.pipeline import run as procesar

from . import runs as R

log = logging.getLogger("mto.server")
RAIZ = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
MUESTRA = RAIZ / "MTO_ejemplo.xlsx"
TAM_MAX_BYTES = 10 * 1024 * 1024
XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_FALSO = {"off", "0", "no", "false"}


def _modo_llm() -> tuple[bool, object | None]:
    """LLM opcional: MTO_LLM=off fuerza el modo determinista; sin claude o sin adaptador, tambien."""
    if os.environ.get("MTO_LLM", "").strip().lower() in _FALSO:
        return False, None
    try:
        from mto.llm.adapter import ClaudeCLIAdapter
        ad = ClaudeCLIAdapter()
        if ad.is_available():
            return True, ad
    except Exception as exc:  # cualquier fallo del LLM degrada al modo determinista
        log.info("LLM no disponible, modo determinista: %s", exc)
    return False, None


class GobiernoCliente:
    """Decisiones del cliente sobre sus hipótesis (aceptar o revocar), en data/cliente/hipotesis.json. Una hipótesis
    solo se acepta a nivel de cliente, nunca desde un MTO; la aceptación vigente se aplica al motor (politicas)."""

    def __init__(self, data_dir: Path):
        self.ruta = data_dir / "cliente" / "hipotesis.json"
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.datos = json.loads(self.ruta.read_text("utf-8")) if self.ruta.exists() else {"vigentes": {}, "historial": []}
        P.establecer_aceptadas(self.datos["vigentes"])

    def _guardar(self) -> None:
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.datos, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.ruta)
        P.establecer_aceptadas(self.datos["vigentes"])

    def decidir(self, hid: str, accion: str, cuerpo: dict) -> dict:
        h = P.HIPOTESIS.get(hid)
        if h is None:
            raise R.ErrorRun(f"No existe la hipótesis {hid}.", 404)
        faltan = [c for c in ("responsable", "justificacion") if not str(cuerpo.get(c) or "").strip()]
        if faltan:
            raise R.ErrorRun("La decisión del cliente necesita responsable y justificación.", 422, detalle={"campos": faltan})
        with self._lock:
            vigente = hid in self.datos["vigentes"]
            if accion == "aceptar":
                if vigente:
                    raise R.ErrorRun(f"{hid} ya está aceptada por el cliente.", 409)
            elif not vigente:
                raise R.ErrorRun(f"{hid} no está aceptada: no hay nada que revocar.", 409)
            registro = {"hipotesis": hid, "accion": accion, "responsable": str(cuerpo["responsable"]).strip(),
                        "justificacion": str(cuerpo["justificacion"]).strip(),
                        "condiciones": str(cuerpo.get("condiciones") or "").strip(),
                        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            if accion == "aceptar":
                self.datos["vigentes"][hid] = registro
            else:
                self.datos["vigentes"].pop(hid)
            self.datos["historial"].append(registro)
            self._guardar()
        return registro

    def vista(self) -> list[dict]:
        out = []
        for h in P.HIPOTESIS.values():
            ficha = CLASIF.HIPOTESIS_FICHA[h.id]
            acept = self.datos["vigentes"].get(h.id)
            out.append({"id": h.id, "titulo": ficha["titulo"], "premisa": ficha["premisa"], "riesgo": ficha["riesgo"],
                        "nivel_original": h.nivel, "sistemas_original": list(h.sistemas),
                        "nivel": P.nivel_efectivo(h), "sistemas": list(P.sistemas_efectivos(h)),
                        "estado_equipo": h.estado or "",
                        "estado": "aceptada" if acept else ("revocada" if any(x["hipotesis"] == h.id for x in self.datos["historial"]) else "pendiente"),
                        "aceptacion": acept,
                        "historial": [x for x in self.datos["historial"] if x["hipotesis"] == h.id]})
        return out


class Almacen:
    """Runs en memoria + JSON bajo data/runs (sin base de datos)."""

    def __init__(self, data_dir: Path):
        self.runs_dir = data_dir / "runs"
        self.uploads_dir = data_dir / "uploads"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self._mem: dict[str, dict] = {}
        self._lock = threading.RLock()

    def _ruta(self, rid: str) -> Path:
        return self.runs_dir / f"{rid}.json"

    def guardar(self, run: dict) -> None:
        with self._lock:
            ruta = self._ruta(run["id"])
            tmp = ruta.with_suffix(".tmp")
            tmp.write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, ruta)
            self._mem[run["id"]] = run

    def obtener(self, rid: str) -> dict:
        with self._lock:
            if not _ID_RE.match(rid):
                raise R.ErrorRun(f"No existe la carga {rid}.", 404)
            if rid in self._mem:
                return self._mem[rid]
            ruta = self._ruta(rid)
            if not ruta.exists():
                raise R.ErrorRun("No existe esa carga. Vuelva a cargar el MTO.", 404)
            run = R.completar_run(json.loads(ruta.read_text(encoding="utf-8")))  # completa ejecuciones guardadas con campos que les faltan
            self._mem[rid] = run
            return run


def crear_app(data_dir: Optional[Path] = None) -> FastAPI:
    data_dir = Path(data_dir or os.environ.get("MTO_DATA_DIR") or RAIZ / "data")
    almacen = Almacen(data_dir)
    gobierno = GobiernoCliente(data_dir)
    usa_llm_global, adapter = _modo_llm()
    etiqueta_modo = "determinista + LLM" if usa_llm_global else "determinista"

    app = FastAPI(title="MTO tornilleria", version="1.0.0")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def _sin_cache_front(request: Request, call_next):
        """El navegador revalida siempre index.html y /static: tras un cambio del front no mezcla versiones."""
        resp = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.exception_handler(R.ErrorRun)
    def _error_negocio(_: Request, exc: R.ErrorRun):
        return JSONResponse({"detail": exc.mensaje, "detalle": exc.detalle}, status_code=exc.status)

    def _procesar(ruta: Path, nombre: str, rid: str, sistema: int, origen: dict) -> dict:
        config = PipelineConfig(use_llm=usa_llm_global, llm_adapter=adapter, sistema=sistema)
        try:
            res = procesar(str(ruta), config)
        except IngestError as exc:
            raise R.ErrorRun(f"No se pudo leer el MTO: {exc}")
        lineas = [R.preparar_baseline(l.to_dict()) for l in res.lines]
        run = {"id": rid, "nombre_fichero": nombre, "creado": datetime.now(timezone.utc).isoformat(),
               "modo": etiqueta_modo, "filas_origen": len(res.rows), "sistema": sistema, "origen": origen,
               "lineas": lineas}
        almacen.guardar(run)
        return run

    def _medir(ruta: Path) -> dict:
        """KPI bloque 1: el mismo MTO en los sistemas 1, 2 y 3; cada hipótesis con y sin ella en cada sistema que la
        autoriza; y un benchmark de 1.000 filas. No se guarda ninguna carga."""
        filas = read_xlsx(str(ruta))

        def ejecutar(sistema: int, sin: tuple = (), fuente=None) -> tuple[dict, object]:
            config = PipelineConfig(use_llm=usa_llm_global, llm_adapter=adapter, sistema=sistema)
            with P.sin_hipotesis(sin):
                res = procesar(fuente if fuente is not None else filas, config)
            lineas = [R.preparar_baseline(l.to_dict()) for l in res.lines]
            m = KPI.medir_lineas(lineas, len(res.rows))
            # llamadas que el motor necesita (con o sin LLM disponible): base del coste estimado del LLM
            m.update(llamadas_segmentacion=res.usage.llamadas_segmentacion, llamadas_fragmento=res.usage.llamadas_fragmento,
                     filas_requieren_llm=res.usage.filas_requieren_llm)
            return m, res
        bench = [filas[i % len(filas)] for i in range(KPI.FILAS_BENCHMARK)] if filas else []
        sistemas, por_sistema = [], {}
        for n in (1, 2, 3):
            m, res = ejecutar(n)
            _, res_b = ejecutar(n, fuente=bench) if bench else (None, None)
            por_sistema[n] = m
            sistemas.append({**m, "sistema": n, "id": f"SYS0{n}", "nombre": P.SISTEMAS[n].nombre,
                             "lema": P.SISTEMAS[n].lema, "latencia_s": res.timings["total_s"],
                             "benchmark_filas": len(bench), "benchmark_s": res_b.timings["total_s"] if res_b else None,
                             "coste_eur": res.usage.cost_eur, "coste_eur_sin_cache": res.usage.cost_eur_sin_cache,
                             "llamadas_llm": res.usage.calls + res.usage.cache_hits})
        hipotesis = []
        for h in P.HIPOTESIS.values():
            perfiles = {}
            for n in P.sistemas_efectivos(h):   # cada sistema que la autoriza
                base = por_sistema[n]
                sin, _ = ejecutar(n, (h.id,))
                perfiles[f"S{n}"] = {"sistema": n, "aplicaciones": base["aplicaciones"][h.id],
                                     "delta": KPI.marginal(base, sin)}
            hipotesis.append({"id": h.id, "titulo": h.etiqueta, "nivel": h.nivel, "sistemas": list(h.sistemas),
                              "introduccion": f"S{min(h.sistemas)}", "perfiles": perfiles})
        return {"version": KPI.VERSION_MEDICION, "aceptadas_cliente": sorted(gobierno.datos["vigentes"]), "modo": etiqueta_modo, "sistemas": sistemas, "hipotesis": hipotesis,
                "medido": datetime.now(timezone.utc).isoformat()}

    def _cabecera(run: dict) -> dict:
        sistema = P.SISTEMAS[run["sistema"]]
        return {"id": run["id"], "nombre_fichero": run["nombre_fichero"], "creado": run["creado"],
                "modo": run["modo"], "filas_origen": run["filas_origen"],
                "sistema": sistema.numero, "etiqueta": sistema.nombre, "lema": sistema.lema,
                "resumen": R.resumen(run["lineas"]), "opciones_acabado": R.opciones_acabado()}

    def _sistema(valor: str) -> int:
        try:
            return P.validar_sistema(valor)
        except P.SistemaInvalido as exc:
            raise R.ErrorRun(str(exc), 422, detalle={"campos": ["sistema"]})

    def _origen_de(run: dict) -> dict:
        """Fuente del run para reprocesarlo: la muestra o el fichero subido (data/uploads/<rid>.xlsx).
        Si la ejecución guardada no tiene origen, se deduce de su nombre o de la carpeta de subidas."""
        if run.get("origen"):
            return run["origen"]
        if (almacen.uploads_dir / f"{run['id']}.xlsx").exists():
            return {"tipo": "subida", "archivo": f"{run['id']}.xlsx"}
        if run["nombre_fichero"].endswith("(muestra)"):
            return {"tipo": "muestra"}
        raise R.ErrorRun("No se puede reprocesar esta carga: no se conserva su fichero de origen.", 422)

    def _ruta_origen(origen: dict) -> Path:
        if origen["tipo"] == "muestra":
            if not MUESTRA.exists():
                raise R.ErrorRun("No se encuentra el MTO de muestra en el proyecto.", 500)
            return MUESTRA
        return almacen.uploads_dir / origen["archivo"]

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health():
        return {"ok": True, "modo": etiqueta_modo, "llm": usa_llm_global}

    @app.get("/api/reglas")
    def reglas():
        """Catalogo comun de reglas (todas las registradas en mto.fuentes), para la pestaña «Reglas»."""
        reglas = FUENTES.catalogo_vista()
        for r in reglas:   # incidencias y avisos: nombre para el comprador en lugar del código interno
            if r.get("tipo") == "incidencia":
                r["etiqueta"] = export.etiqueta_codigo(r["regla"], r.get("titulo") or "")
        return {"reglas": reglas}

    @app.get("/api/cliente/hipotesis")
    def hipotesis_cliente():
        """Administración del cliente: estado de cada hipótesis y su historial de decisiones."""
        return {"hipotesis": gobierno.vista()}

    @app.post("/api/cliente/hipotesis/{hid}/{accion}")
    def decidir_hipotesis(hid: str, accion: str, cuerpo: dict = Body(default={})):
        """Aceptar o revocar una hipótesis para todo el cliente (no afecta a cargas ya procesadas hasta reprocesarlas)."""
        if accion not in ("aceptar", "revocar"):
            raise R.ErrorRun("Acción no válida: aceptar o revocar.", 404)
        return {"decision": gobierno.decidir(hid, accion, cuerpo), "hipotesis": gobierno.vista()}

    @app.get("/api/politicas")
    def politicas_vista():
        """Pestaña «Políticas»: qué hipótesis y niveles de evidencia consolida cada sistema."""
        return {"politicas": CLASIF.politicas_vista()}

    @app.get("/api/catalogos")
    def catalogos():
        """Catalogos del motor (nombres, materiales, calidades, normas, acabados...), para la pestaña «Catálogos»."""
        return {"catalogos": CATALOGOS.catalogos(),
                "secciones": [{"id": i, "titulo": t} for i, t in CATALOGOS.SECCIONES]}

    @app.post("/api/runs")
    def crear_run(sample: bool = Query(False), file: Optional[UploadFile] = File(None),
                  sistema: str = Query(str(P.SISTEMA_POR_DEFECTO))):
        n = _sistema(sistema)  # 422 con mensaje en español antes de tocar el fichero
        rid = uuid.uuid4().hex
        if sample:
            if not MUESTRA.exists():
                raise R.ErrorRun("No se encuentra el MTO de muestra en el proyecto.", 500)
            run = _procesar(MUESTRA, "MTO_ejemplo.xlsx (muestra)", rid, n, {"tipo": "muestra"})
        else:
            if file is None or not (file.filename or "").lower().endswith(".xlsx"):
                raise R.ErrorRun("Suba un fichero Excel .xlsx.")
            contenido = file.file.read(TAM_MAX_BYTES + 1)
            if not contenido:
                raise R.ErrorRun("El fichero está vacío.")
            if len(contenido) > TAM_MAX_BYTES:
                raise R.ErrorRun("El fichero es demasiado grande (máximo 10 MB).", 413)
            destino = almacen.uploads_dir / f"{rid}.xlsx"
            destino.write_bytes(contenido)
            run = _procesar(destino, file.filename, rid, n, {"tipo": "subida", "archivo": f"{rid}.xlsx"})
        return JSONResponse(_cabecera(run), status_code=201)

    @app.post("/api/runs/{rid}/reprocesar")
    def reprocesar_run(rid: str, sistema: str = Query(str(P.SISTEMA_POR_DEFECTO))):
        """Una carga nueva con otro sistema, desde la misma fuente. Las ediciones humanas no se arrastran."""
        n = _sistema(sistema)
        previo = almacen.obtener(rid)
        origen = _origen_de(previo)
        run = _procesar(_ruta_origen(origen), previo["nombre_fichero"], uuid.uuid4().hex, n, origen)
        return JSONResponse(_cabecera(run), status_code=201)

    @app.get("/api/runs/{rid}")
    def cabecera_run(rid: str):
        return _cabecera(almacen.obtener(rid))

    @app.get("/api/runs/{rid}/lines")
    def lineas_run(rid: str, vista: str = Query("todas"), motivo: Optional[str] = Query(None),
                   atributo: Optional[str] = Query(None), q: Optional[str] = Query(None)):
        if vista not in ("todas", "revision", "resueltas"):
            raise R.ErrorRun("Vista no válida.")
        run = almacen.obtener(rid)
        filtradas = R.filtrar(run["lineas"], vista, motivo, atributo, q)
        estados = SETS.estados_sets(run["lineas"])
        retencion = SETS.retencion_rfq(run["lineas"])
        return {"total": len(run["lineas"]),
                "lineas": [R.serializar(l, estados, retencion) for l in filtradas]}

    @app.get("/api/runs/{rid}/kpi")
    def kpi_run(rid: str, request: Request, recalcular: bool = Query(False)):
        """KPI bloque 1 (potencial de automatización) del MTO de esta carga, con los supuestos de la consulta."""
        try:
            sup = KPI.Supuestos.desde(dict(request.query_params))
        except (ValueError, TypeError) as exc:
            raise R.ErrorRun(f"Supuestos no válidos: {exc}", 422)
        with almacen._lock:
            run = almacen.obtener(rid)
            medicion = run.get("kpi_medicion")
            vigentes = ({h["id"] for h in (medicion or {}).get("hipotesis", [])} == set(P.HIPOTESIS)
                        and (medicion or {}).get("version") == KPI.VERSION_MEDICION
                        and (medicion or {}).get("aceptadas_cliente") == sorted(gobierno.datos["vigentes"]))
            if recalcular or not medicion or not vigentes:
                medicion = _medir(_ruta_origen(_origen_de(run)))
                run["kpi_medicion"] = medicion
                almacen.guardar(run)
        return {"medicion": {k: v for k, v in medicion.items() if k not in ("sistemas", "hipotesis")},
                **KPI.economia(medicion, sup)}

    @app.get("/api/runs/{rid}/kpi.xlsx")
    def kpi_xlsx(rid: str, request: Request):
        """Descarga de la evaluación con los mismos supuestos que la pestaña (parámetros de la consulta)."""
        datos = kpi_run(rid, request, False)
        nombre = almacen.obtener(rid)["nombre_fichero"]
        return _xlsx(EXPKPI.kpi_workbook(datos, nombre), f"kpi_{rid[:8]}.xlsx")

    @app.get("/api/runs/{rid}/sets/{item_origen}")
    def set_run(rid: str, item_origen: str):
        """H01.02: el set (todas las lineas de un item_origen) con la coherencia y el componente que la rompe."""
        return R.vista_set(almacen.obtener(rid)["lineas"], item_origen)

    @app.patch("/api/runs/{rid}/lines/{lid}")
    def editar_linea(rid: str, lid: str, cambios: dict = Body(...)):
        with almacen._lock:
            run = almacen.obtener(rid)
            nueva = R.editar_en_run(run, lid, cambios)  # el set completo se re-verifica
            almacen.guardar(run)
        return R.serializar(nueva, SETS.estados_sets(run["lineas"]), SETS.retencion_rfq(run["lineas"]))

    @app.post("/api/runs/{rid}/lines/{lid}/validate")
    def validar_linea(rid: str, lid: str, cuerpo: dict = Body(default={})):
        with almacen._lock:
            run = almacen.obtener(rid)
            acabado = cuerpo.get("acabado")
            if acabado is not None and not isinstance(acabado, str):
                raise R.ErrorRun("El acabado debe ser un texto.", detalle={"campos": ["acabado"]})
            sin_calidad = cuerpo.get(R.CONFIRMACION_SIN_CALIDAD, False)
            if not isinstance(sin_calidad, bool):
                raise R.ErrorRun(f"{R.CONFIRMACION_SIN_CALIDAD} debe ser true o false.",
                                 detalle={"campos": [R.CONFIRMACION_SIN_CALIDAD]})
            reconocer = cuerpo.get("reconocer_incoherencias", False)
            if not isinstance(reconocer, bool):
                raise R.ErrorRun("reconocer_incoherencias debe ser true o false.",
                                 detalle={"campos": ["reconocer_incoherencias"]})
            nueva = R.validar_en_run(run, lid, reconocer, acabado,
                                     confirmar_sin_calidad=sin_calidad,
                                     excepcion={c: cuerpo.get(c) for c in R.CAMPOS_EXCEPCION})  # aceptacion a nivel de set
            almacen.guardar(run)
        return R.serializar(nueva, SETS.estados_sets(run["lineas"]), SETS.retencion_rfq(run["lineas"]))

    def _xlsx(wb, nombre: str) -> Response:
        return Response(content=export.to_bytes(wb), media_type=XLSX_MEDIA,
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})

    @app.get("/api/reglas.xlsx")
    def exportar_reglas():
        return _xlsx(EXPREF.reglas_workbook(), "reglas.xlsx")

    @app.get("/api/catalogos.xlsx")
    def exportar_catalogos():
        return _xlsx(EXPREF.catalogos_workbook(), "catalogos.xlsx")

    @app.get("/api/runs/{rid}/export/rfq.xlsx")
    def exportar_rfq(rid: str):
        run = almacen.obtener(rid)
        return _xlsx(export.rfq_workbook(run["lineas"]), f"rfq_{rid[:8]}.xlsx")

    @app.get("/api/runs/{rid}/export/ingenieria.xlsx")
    def exportar_ingenieria(rid: str):
        run = almacen.obtener(rid)
        return _xlsx(export.ingenieria_workbook(run["lineas"]), f"cola_ingenieria_{rid[:8]}.xlsx")

    return app


app = crear_app()
