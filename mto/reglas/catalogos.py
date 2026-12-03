"""Catalogos del motor en formato legible (pestaña «Catálogos» del front). Se leen de mto.tables,
las mismas tablas que usa el motor: lo que se ve es lo que se aplica."""
from __future__ import annotations

import re
from collections import OrderedDict

from mto.conocimiento import equivalencias as EQ
from mto.reglas import registro as R
from mto.conocimiento import tables as T


def _legible(patron: str) -> str:
    """Patron regex de las tablas -> texto para una persona (STUDS?\\s+BOLTS? -> STUD(S) BOLT(S))."""
    p = patron.replace(T._ADO, "ADO/ADA(S)").replace("GALVANI[ZS]ED", "GALVANIZED/GALVANISED")
    p = re.sub(r"\[CZ\]INC(\S*)", lambda m: f"CINC{m.group(1)}|ZINC{m.group(1)}", p)
    p = p.replace("NEGR[OA]S?", "NEGRO/A(S)")
    p = re.sub(r"\[\\s\\-\]\*", " ", p)
    p = p.replace(r"\s+", " ").replace(r"\s*", "")
    p = re.sub(r"\(\?:([^()]*)\)\?", r"(\1)", p)
    p = re.sub(r"([A-Z])S\?", r"\1(S)", p)
    return p.replace("?", "").replace("\\", "")


def _por_destino(pares) -> list[dict]:
    g: "OrderedDict[str, list[str]]" = OrderedDict()
    for patron, destino in pares:
        g.setdefault(destino, []).extend(x.strip() for x in _legible(patron).split("|"))
    return [{"normalizado": k, "detectado": ", ".join(v)} for k, v in g.items()]


# Secciones de la pestaña «Catálogos»: el tipo de conocimiento de cada tabla.
SECCIONES = [
    ("diccionarios", "01 · Diccionarios de normalización"),
    ("cliente", "02 · Clasificaciones y correspondencias del cliente"),
    ("inferencia", "03 · Conocimiento técnico"),
    ("restricciones", "04 · Restricciones técnicas"),
]


def _restricciones_normas() -> list[dict]:
    """Parejas DIN -> ISO de la tabla del cliente con una condicion o diferencia conocida (mto.equivalencias)."""
    out = [{"original": o, "destino": d, "tipo": "Equivalencia errónea",
            "restriccion": f"Equivalente técnico: {v['correcta']}", "consecuencia": "Revisión manual", "fuente": v["fuente"]}
           for (o, d), v in EQ.G4_1_ERRONEAS.items()]
    out += [{"original": o, "destino": d, "tipo": "Equivalencia condicionada",
             "restriccion": f"Solo con paso grueso; con paso fino corresponde {v['paso_fino']}",
             "consecuencia": "Revisión manual con paso fino; aviso si el paso no se puede comprobar", "fuente": v["fuente"]}
            for (o, d), v in EQ.G4_2_PASO_GRUESO.items()]
    out += [{"original": o, "destino": d, "tipo": "Restricción de dureza",
             "restriccion": f"{d} solo define {' y '.join(T.ISO_7089_DUREZAS)}",
             "consecuencia": "Revisión manual si la dureza es otra",
             "fuente": EQ.G2_ISO_7089["fuente"]}
            for o, d in T.DIN_ISO.items() if d == "ISO 7089"]
    out += [{"original": o, "destino": d, "tipo": "Diferencia de entrecaras",
             "restriccion": "Entrecaras distintas: " + ", ".join(f"M{m:g} {a}→{b} mm" for m, (a, b) in v["tamanos"].items()),
             "consecuencia": "Aviso", "fuente": v["fuente"]}
            for (o, d), v in EQ.G3_ENTRECARAS.items()]
    out += [{"original": o, "destino": d, "tipo": "Diferencia de altura de tuerca",
             "restriccion": "La tuerca ISO es más alta (p. ej. M16: 13 → 14,8 mm)", "consecuencia": "Aviso", "fuente": v["fuente"]}
            for (o, d), v in EQ.G3_ALTURA_TUERCA.items()]
    out += [{"original": o, "destino": d, "tipo": "Diferencia de medidas de arandela",
             "restriccion": f"Iguales hasta M36; desde M{v['desde']:g} cambian el diámetro interior y, a veces, el espesor",
             "consecuencia": "Aviso", "fuente": v["fuente"]}
            for (o, d), v in EQ.G3_DIMENSIONES_ARANDELA.items()]
    return out


# Entradas del catalogo de reglas que usan cada tabla (se ven en la ficha del catalogo y de la regla), del registro.
ENTRADAS: dict[str, list[str]] = {}
for _r, _cs in R.con("catalogos").items():
    for _c in _cs:
        ENTRADAS.setdefault(_c, []).append(_r)


def _cat(id_, seccion, titulo, regla, naturaleza, definicion, condiciones, consecuencia, columnas, filas) -> dict:
    return {"id": id_, "seccion": seccion, "titulo": titulo, "regla": regla, "naturaleza": naturaleza,
            "entradas": ENTRADAS.get(id_, []),
            "descripcion": definicion, "definicion": definicion, "condiciones": condiciones, "consecuencia": consecuencia,
            "columnas": [list(c) for c in columnas], "filas": filas}


def catalogos() -> list[dict]:
    grupos: "OrderedDict[str, list[str]]" = OrderedDict()
    for cal, g in T.GRUPOS.items():
        grupos.setdefault(g, []).append(cal)
    grupos_calidad = [{"grupo": g, "valores": ", ".join(v),
                       "nota": "Solo en tuercas (ISO 898-2)" if set(v) <= set(T.CLASES_SOLO_TUERCA) else ""}
                      for g, v in grupos.items()]
    grupos_calidad.append({"grupo": T.GRUPO_EXTERNO, "valores": "Calidad marcada (GR, GRADE, CLASE…) que no está en la tabla",
                           "nota": "Solo categoría: no implica equivalencia"})
    mat_calidad, mat_norma = [], []
    for c, e in T.CALIDADES.items():
        fam = T.FAMILIAS[e["familia"]]
        cond = e["deduce_material"] if "deduce_material" in e else fam.get("deduce_material")
        if not fam.get("material") or cond is None:
            continue
        if isinstance(cond, dict) and cond.get("norma"):
            mat_norma.append({"norma": cond["norma"], "calidad": c, "material": fam["material"],
                              "fuente": _fuente(fam["fuente"])})
            continue
        condicion = f"Solo si el componente es {', '.join(t.lower() for t in cond['tipos'])}" if isinstance(cond, dict) else ""
        mat_calidad.append({"calidad": c, "material": fam["material"], "familia": fam["descripcion"],
                            "condicion": condicion, "fuente": _fuente(fam["fuente"])})
    mat_norma += [{"norma": n, "calidad": "No exigida", "material": e["material"], "fuente": _fuente(e["fuente"])}
                  for n, e in T.NORMAS.items() if e.get("material")]
    normas_tipo = [{"norma": n, "elementos": ", ".join(e["tipos"]), "cita": e["cita"], "fuente": _fuente(e["fuente"])}
                   for n, e in T.NORMAS.items()]
    incompat = [{"material": mat, "calidades": ", ".join(cals), "fuente": fuente}
                for mat, tabla in T.INCOMPATIBLE_MATERIAL_CALIDAD.items()
                for fuente, cals in _agrupar_valores(tabla).items()]
    compat_tipo = []
    for fam in T.FAMILIAS.values():
        cals = [c for c, e in T.CALIDADES.items() if T.FAMILIAS[e["familia"]] is fam]
        if fam is T.familia_calidad("100HV"):
            cals = ["Durezas HV (" + ", ".join(cals) + "…)"]
        por_inc: "OrderedDict[tuple, list[str]]" = OrderedDict()
        for tipo, inc in fam.get("incompatible_con", {}).items():
            por_inc.setdefault((inc["motivo"], inc["evidencia"]), []).append(tipo)
        compat_tipo += [{"tipo": ", ".join(tipos), "calidades": ", ".join(cals), "motivo": motivo[:1].upper() + motivo[1:],
                         "fuente": evidencia} for (motivo, evidencia), tipos in por_inc.items()]
    restr = _restricciones_normas()
    obs: dict[str, list[str]] = {}
    for r in restr:
        obs.setdefault(r["original"], []).append(r["tipo"])
    normalizacion = [{"din": d, "iso": i, "observacion": "; ".join(obs.get(d, []))} for d, i in T.DIN_ISO.items()]
    detectado = (("detectado", "Término detectado"), ("normalizado", "Normalizado"))
    return [
        _cat("CAT_NOMBRES", "diccionarios", "Nombres", "N01.01.a", "Diccionario de normalización",
             "Denominaciones que identifican cada tipo de componente de tornillería.",
             "Cuando el nombre de la pieza está identificado sin ambigüedad.",
             "Asignar el nombre común del catálogo; conservar el texto original.",
             detectado, _por_destino(T.NOMBRES)),
        _cat("CAT_MATERIALES", "diccionarios", "Materiales", "N01.02.a", "Diccionario de normalización",
             "Denominaciones y abreviaturas de materiales reconocidas por el sistema.",
             "Cuando el material aparece expresamente en el MTO y su significado es inequívoco.",
             "Asignar el material normalizado. Este catálogo no sirve para deducir un material que no está escrito.",
             detectado, _por_destino((p, n) for p, n, _ in T.MATERIALES)),
        _cat("CAT_ACABADOS", "diccionarios", "Acabados", "N01.03", "Diccionario de normalización",
             "Denominaciones y abreviaturas que identifican los tratamientos superficiales reconocidos.",
             "Cuando el acabado está mencionado y su significado y alcance son inequívocos.",
             "Asignar el acabado normalizado. Si no se menciona, el campo queda en blanco; si su alcance es ambiguo, "
             "la línea va a revisión.",
             detectado, _por_destino(T.ACABADOS)),
        _cat("CAT_GRUPOS_CALIDAD", "cliente", "Grupos de calidad", "N03.01.a", "Clasificación del cliente",
             "Clasificación de las calidades en los grupos definidos por el cliente, y categoría GR para calidades "
             "externas. Pertenecer al mismo grupo no implica que las calidades sean intercambiables.",
             "Cuando se identifica la calidad real del componente.",
             "Asignar el grupo sin sustituir la calidad escrita.",
             (("grupo", "Grupo"), ("valores", "Calidades del grupo"), ("nota", "Nota")), grupos_calidad),
        _cat("CAT_NORMAS_CLIENTE", "cliente", "Correspondencias de normas", "N02.01.a", "Correspondencias del cliente",
             "Correspondencias DIN a ISO/EN recogidas en la tabla del cliente. Son correspondencias del cliente, "
             "no una certificación de equivalencia técnica.",
             "Cuando la norma original coincide con una entrada de la tabla.",
             "Asignar la norma destino, conservar la original y comprobar la equivalencia "
             "(ver «Restricciones de equivalencias normativas»).",
             (("din", "Norma original"), ("iso", "Norma destino (tabla del cliente)"), ("observacion", "Observación")),
             normalizacion),
        _cat("TEC_MATERIAL_POR_CALIDAD", "inferencia", "Material por calidad", "I01.02.b", "Conocimiento técnico",
             "Material asociado a cada calidad concreta según la norma que la define. Se usa la calidad escrita, "
             "nunca su grupo.",
             "Cuando falta el material y la calidad real del componente está identificada.",
             "Completar el material (I01.02.b).",
             (("calidad", "Calidad"), ("material", "Material asociado"), ("familia", "Familia"), ("condicion", "Condición"),
              ("fuente", "Fuente")),
             mat_calidad),
        _cat("TEC_MATERIAL_POR_NORMA", "inferencia", "Material por norma", "I01.02.c", "Conocimiento técnico",
             "Correspondencias entre una norma, su calidad cuando se exige y el material asociado.",
             "Cuando falta el material y el componente cumple la norma y, si se exige, la calidad indicada.",
             "Completar el material (I01.02.b con la calidad exigida; I01.02.c si la norma lo fija por sí sola). La norma "
             "no permite completar la calidad.",
             (("norma", "Norma"), ("calidad", "Calidad requerida"), ("material", "Material asociado"), ("fuente", "Fuente")),
             mat_norma),
        _cat("TEC_TIPO_POR_NORMA", "inferencia", "Tipos de componente por norma", "V02.03.a", "Conocimiento técnico",
             "Tipos de componente contemplados por cada norma según la base de conocimiento.",
             "Cuando la norma está identificada y figura en esta tabla.",
             "Comprobar el tipo indicado, o deducirlo si la norma contempla uno solo; una incompatibilidad demostrada "
             "envía la línea a revisión.",
             (("norma", "Norma"), ("elementos", "Tipos de componente"), ("cita", "Cita"), ("fuente", "Fuente")), normas_tipo),
        _cat("TEC_COMPAT_MATERIAL_CALIDAD", "restricciones", "Compatibilidad material–calidad", "INC_MATERIAL_CALIDAD", "Restricción técnica",
             "Combinaciones de material y calidad técnicamente incompatibles según la base de conocimiento.",
             "Cuando el material y la calidad están determinados.",
             "Registrar una incoherencia y conservar los valores originales; la línea va a revisión.",
             (("material", "Material"), ("calidades", "Calidades incompatibles"), ("fuente", "Fuente")), incompat),
        _cat("TEC_COMPAT_CALIDAD_TIPO", "restricciones", "Compatibilidad calidad–tipo de componente", "INC_TUERCA_CLASE_TORNILLO", "Restricción técnica",
             "Clases y durezas que no corresponden a un tipo de componente.",
             "Cuando el tipo de componente y la calidad están determinados.",
             "Registrar una incoherencia y conservar los valores originales; la línea va a revisión.",
             (("tipo", "Tipo de componente"), ("calidades", "Calidades incompatibles"), ("motivo", "Motivo"),
              ("fuente", "Fuente")),
             compat_tipo),
        _cat("TEC_RESTRICCIONES_NORMAS", "restricciones", "Restricciones de equivalencias normativas", "V03.01.a",
             "Restricción técnica",
             "Correspondencias de la tabla del cliente que solo valen bajo una condición o que presentan una "
             "diferencia conocida con la norma original.",
             "Cuando la norma se ha normalizado y la pareja original → destino figura en esta tabla.",
             "Revisión manual o aviso, según la columna «Consecuencia». La norma destino no se sustituye.",
             (("original", "Norma original"), ("destino", "Norma destino"), ("tipo", "Tipo"), ("restriccion", "Restricción"),
              ("consecuencia", "Consecuencia"), ("fuente", "Fuente")), restr),
    ]


def _fuente(f: dict) -> str:
    """Fuente de una fila de la base de conocimiento: tipo y referencia."""
    from mto.reglas.clasificacion import TIPOS_FUENTE
    return f"{TIPOS_FUENTE[f['tipo']]} · {f['referencia']}" if f.get("referencia") else TIPOS_FUENTE[f["tipo"]]


def _agrupar_valores(tabla: dict) -> "OrderedDict[str, list[str]]":
    out: "OrderedDict[str, list[str]]" = OrderedDict()
    for valor, fuente in tabla.items():
        out.setdefault(fuente, []).append(valor)
    return out
