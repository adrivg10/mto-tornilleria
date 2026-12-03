# MTO tornillería

Convierte el MTO (*material take-off*) de tornillería en líneas de compra normalizadas, revisables y
exportables. Cada fila del MTO mezcla en texto libre un set (tornillo, tuerca, arandela) con atributos
repartidos entre la descripción y las columnas; el sistema la separa en piezas, normaliza nombre, norma,
material, calidad, medida, longitud, acabado y cantidad, y marca lo que necesita revisión. El comprador
revisa la cola, corrige o valida cada línea y exporta la solicitud de oferta (RFQ) y la cola de ingeniería.

Una línea solo se resuelve si todos sus atributos salen de una regla, de una tabla del cliente o de una
deducción técnica verificada, sin incoherencias. Todo lo demás va a revisión con su motivo.

## Arranque

Un solo comando (crea `.venv` si falta, instala dependencias solo si `requirements.txt` cambió y
sirve la aplicación):

```bash
./start.sh
```

Abra **http://127.0.0.1:8000**. Para otro puerto: `MTO_PORT=8080 ./start.sh`.

Requisito: Python >= 3.10 con `venv` y `ensurepip`. `start.sh` prueba `python3.10`, `python3`,
`~/.pyenv/versions/3.1*/bin/python` y `/usr/bin/python3` y usa el primero que sirva. Si ninguno
sirve, se detiene con el arreglo sugerido (en Debian/Ubuntu: `sudo apt install python3.10-venv`).
Para forzar un intérprete concreto: `MTO_PYTHON=/ruta/a/python3.10 ./start.sh`.

### Modo determinista y modo con LLM

- `MTO_LLM=off ./start.sh`: solo reglas deterministas. No necesita el CLI `claude` ni servicios externos.
- Sin `MTO_LLM` (o con `auto`): si el CLI `claude` está disponible, el texto que las reglas no
  interpretan (filas que no saben separar, fragmentos no reconocidos) se consulta a un modelo. Su propuesta
  solo se acepta si está literal en la fila o la confirman las tablas del motor. Si no hay `claude`, la
  aplicación funciona igual en modo determinista.

La cabecera de la aplicación muestra el modo activo: «Modo: determinista» o «Modo: determinista + LLM».

## Sistemas

El mismo motor se ejecuta con tres políticas, que se eligen al cargar el MTO (y se puede reprocesar después):

| Sistema | Qué autoriza |
|---|---|
| **1 · Base** | Solo conocimiento verificado: reglas del cliente y deducción técnica. Listo para producción. |
| **2 · Ampliado** | Añade convenciones habituales del sector que el cliente debe validar. |
| **3 · Extendido** | Añade hipótesis que el cliente debe validar. |

Cada convención que las reglas no cubren es una **hipótesis** con nombre (HYP01…). La pestaña *Hipótesis*
muestra su premisa, su riesgo y su estado; una hipótesis aceptada por el cliente pasa a valer en los tres
sistemas, y si se revoca sus líneas vuelven a revisión.

## Qué ve el comprador

1. **Cargar**: elija el sistema y arrastre el `.xlsx` del MTO, o use «Usar MTO de ejemplo».
2. **Líneas**: resumen (líneas, resueltas, en revisión, validadas por persona) y, por causa,
   cuántas líneas hay con «Falta dato en MTO», «Incoherencia» o «Incertidumbre del sistema».
   Pestañas *Todas / Cola de revisión / Resueltas*, filtros por causa y atributo, y búsqueda.
   Los componentes de un set se muestran juntos y el set solo pasa a la RFQ cuando está resuelto entero.
3. **Detalle de la línea**: qué revisar, la fila original, la traza por atributo (en la fila,
   original, normalizado y origen), las reglas aplicadas y el formulario de edición. Cada cambio
   humano queda registrado con el valor anterior y el del sistema. Cada regla aplicada lleva su fuente
   (cliente, norma técnica, mixta, diseño propio o hipótesis) y enlaza con su ficha del catálogo de reglas.
   El acabado puede estar «Sin determinar» (el MTO no lo indica para ese elemento) o ser
   «Sin acabado» (la fila no lo pide).
4. **Validar línea**: pasa la línea a *Resuelta* marcada como «Validada por persona». Requiere
   los datos obligatorios. Si el acabado está «Sin determinar», hay que elegirlo de la lista de acabados o
   «Sin acabado» antes de validar; la elección queda en la auditoría. Si hay incoherencias, un diálogo pide
   confirmar que se han revisado.
5. **Exportar**:
   - *Exportar RFQ (.xlsx)*: solo líneas resueltas, agrupadas por Nombre, Norma, Material y Acabado,
     con filas de detalle por Calidad, Medida y Longitud y la cantidad sumada.
   - *Exportar cola de ingeniería (.xlsx)*: hoja «Cola ingeniería» (faltan datos o incoherencias)
     y hoja «Incertidumbre sistema». Incluye el texto original de la fila, los motivos en español,
     la fuente de cada decisión y lo que no se pudo decidir.
6. **Referencia**: pestañas *Reglas*, *Catálogos*, *Hipótesis*, *Políticas* y *Evaluación (KPI)*. La última
   calcula, con supuestos editables, la automatización, el ahorro, el coste, el error y el beneficio de la
   carga por sistema y extrapolado a una obra.

## Línea de comandos

```bash
.venv/bin/python -m mto.cli MTO_ejemplo.xlsx --sistema 3 --no-llm -o lineas.json
```

## Datos

Las cargas se guardan en `data/runs/` (JSON), los ficheros subidos en `data/uploads/` y las decisiones
del cliente sobre las hipótesis en `data/cliente/`. No hay base de datos. `MTO_DATA_DIR` cambia ese directorio.

## Docker

Dos servicios aislados (`docker-compose.yml`):

| Servicio | Imagen | Función |
|---|---|---|
| `web` | nginx (`docker/web.Dockerfile`) | Sirve la interfaz y reenvía `/api` al motor. Único servicio publicado. |
| `api` | Python 3.10 (`docker/api.Dockerfile`) | Motor + API FastAPI. Solo en la red interna, usuario sin privilegios, sistema de ficheros de solo lectura. |

Los datos van en el volumen `mto-datos`, montado en `/data`.

```bash
docker compose up -d --build                        # interfaz en http://localhost:8080
MTO_PUERTO=9000 docker compose up -d                # otro puerto
docker compose logs -f api                          # registro del motor
docker compose down                                 # parar (los datos se conservan)
docker compose down -v                              # parar y borrar los datos
```

En los contenedores el motor funciona en modo determinista (`MTO_LLM=off`): el respaldo LLM usa el CLI
`claude`, que no va en la imagen.

## Estructura

```
mto/                      motor (Python, sin dependencias de la web)
├── datos/                lo editable, sin código
│   ├── reglas.json       registro único de reglas: estructura y una ficha por caso
│   └── conocimiento/     nombres, materiales, acabados, calidades, normas, equivalencias, descriptores, medidas
├── lectura/              ingesta del Excel, separación de cada fila y extracción (extraccion/: un paso por módulo)
├── conocimiento/         reconocedores y consultas generados desde datos/conocimiento
├── reglas/               registro de reglas y sus vistas: fuentes, clasificación, catálogos, políticas
├── verificacion/         coherencias, estado de cada línea y de cada set
├── salidas/              RFQ, cola de ingeniería, referencia de reglas y catálogos, KPI
├── llm/                  respaldo opcional (Claude) para texto no interpretado
└── pipeline.py, model.py, cli.py
app/                      server.py (API FastAPI), runs.py (edición y validación), static/ (interfaz)
MTO_ejemplo.xlsx          MTO de ejemplo que carga «Usar MTO de ejemplo»
MTO_tornilleria.xlsx      MTO de tornillería del cliente
stress_test.xlsx          26 filas en formatos no vistos, con las mismas columnas que el MTO
ONE_PAGER.html            resumen del problema, la solución, los resultados y la puesta en producción
start.sh                  arranque en frío (sin Docker)
docker/, docker-compose.yml  despliegue en contenedores
```

Añadir un material, una calidad, una norma o una regla es editar `mto/datos/`: el motor, la interfaz y las
descargas se generan desde ahí.
