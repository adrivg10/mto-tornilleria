"""Registro unico de fuentes de regla. Cada id de regla que aparece en la traza se clasifica por su fuente: regla
escrita en el archivo de reglas de tornilleria del cliente, criterio del cliente, diseño propio, salvaguarda del
sistema o hipotesis. Un id sin registrar es un error de programacion: fuente() lanza KeyError."""
from __future__ import annotations

import re

from mto.reglas import politicas
from mto.reglas import registro as R
from mto.model import FALTA, INCERTIDUMBRE, INCOHERENCIA

REGLA_ESCRITA = "REGLA_ESCRITA"   # regla escrita en el archivo de reglas de tornilleria del cliente
CLIENTE = "CLIENTE"               # criterio del cliente fuera del archivo de reglas
DISENO_PROPIO = "DISENO_PROPIO"   # criterio propio del sistema
SISTEMA = "SISTEMA"               # salvaguarda del sistema
HIPOTESIS = "HIPOTESIS"
ORIGEN_CLIENTE = "Cliente"
ORIGEN_PROPIO = "Diseño propio"

# Apartado del archivo de reglas de tornilleria del cliente del que sale cada regla escrita (referencia documental).
SECCION_DOCUMENTO = R.con("seccion")


def _texto_hipotesis(h: politicas.Hipotesis) -> str:
    nivel = h.nivel + (f", {h.estado}" if h.estado else "")
    regla = f" ({h.regla})" if h.regla else ""
    return f"Hipótesis: {h.interpretacion}{regla}. Nivel {nivel}; se aplica en {politicas.texto_sistemas(h.sistemas)}"


def fuente(regla: str) -> dict:
    """-> {regla, fuente, ref, texto} (+ origen). Un id con detalle ('N03.01.a:G5') es el de su regla escrita.
    KeyError si el id no esta registrado o el motor no lo emite."""
    if regla in politicas.HIPOTESIS:
        return {"regla": regla, "fuente": HIPOTESIS, "ref": "",
                "texto": _texto_hipotesis(politicas.HIPOTESIS[regla]), "origen": ORIGEN_PROPIO}
    e = R.ENTRADAS.get(regla)
    if e is None:
        base = R.ENTRADAS.get(regla.split(":")[0])
        if base is None or base.get("fuente") != REGLA_ESCRITA:
            raise KeyError(regla)
        e = base
    if "fuente" not in e:
        raise KeyError(regla)
    out = {"regla": regla, "fuente": e["fuente"], "ref": f"reglas {e['seccion']}" if "seccion" in e else "",
           "texto": e["texto"]}
    if "origen" in e:
        out["origen"] = e["origen"]
    return out


def fuentes_de(reglas: list) -> list[dict]:
    """traza.atributos[attr].fuentes: una entrada {regla, fuente, ref} por id de .reglas."""
    return [{k: v for k, v in fuente(r).items() if k != "texto"} for r in reglas]


def decisiones(por_atributo: list) -> list[dict]:
    """traza.decisiones. por_atributo: [(atributo|None, [ids de regla])] en orden de aplicacion.
    Sin duplicados (regla, atributo)."""
    out, vistos = [], set()
    for atributo, reglas in por_atributo:
        for r in reglas:
            if (r, atributo) not in vistos:
                vistos.add((r, atributo))
                out.append({**fuente(r), "atributo": atributo})
    return out


# 'CATEGORIA:objeto (detalle)'. El objeto es la primera palabra; el motivo de un fragmento no reconocido se escribe
# 'INCERTIDUMBRE_SISTEMA:fragmento no reconocido (<texto>)': su objeto es 'fragmento'.
_MOTIVO_RE = re.compile(r"(?P<cat>[^:]+):(?P<obj>\S+)(?: (?P<resto>.*))?$", re.S)
_SIN_ATRIBUTO = ("segmentacion", "fragmento", "set")  # set: FALTA_DATO_MTO:set es de alcance de set
_RAZON_POR_CATEGORIA = {
    FALTA: "el dato no consta en el MTO y ninguna regla escrita permite deducirlo",
    INCOHERENCIA: "los datos del MTO se contradicen y las incoherencias no se corrigen automaticamente",
    INCERTIDUMBRE: "el sistema no puede decidirlo con las reglas escritas",
}


def no_decidible(motivos: list) -> list[dict]:
    """traza.no_decidible: una entrada por motivo de revision. atributo es None cuando el motivo
    no se refiere a un atributo (codigo de incoherencia, segmentacion)."""
    out = []
    for m in motivos:
        d = _MOTIVO_RE.match(m).groupdict()
        sin_atributo = d["cat"] == INCOHERENCIA or d["obj"] in _SIN_ATRIBUTO
        resto = d["resto"] or ""
        detalle = resto[1:-1] if resto.startswith("(") and resto.endswith(")") else resto
        out.append({"atributo": None if sin_atributo else d["obj"], "motivo": f"{d['cat']}:{d['obj']}",
                    "razon": detalle or _RAZON_POR_CATEGORIA[d["cat"]]})
    return out


def catalogo() -> list[dict]:
    """Las reglas vigentes, una vez cada una, con su fuente (pestaña «Reglas» del front)."""
    from mto.reglas.clasificacion import PRINCIPALES
    out = [_entrada(r) for r in R.ENTRADAS]
    orden = list(PRINCIPALES)   # agrupadas por regla principal, en el orden de lectura de los bloques
    return sorted(out, key=lambda e: orden.index(e["principal"]))


def catalogo_vista() -> list[dict]:
    """Pestañas de referencia: variantes (tipo «regla», con sus casos dentro y en orden de lectura por bloques),
    códigos de incidencia y aviso, e hipótesis. Los casos son los ids que usa el motor (I01.04.b); la interfaz
    muestra la variante (I01.04)."""
    from mto.reglas import estructura as EST
    from mto.reglas.clasificacion import PRINCIPALES, RELACIONADAS, TIPOS_FUENTE
    casos = {e["regla"]: e for e in catalogo()}
    bloque_de = {p: (num, titulo) for num, titulo, _, ps in EST.BLOQUES for p in ps}
    out = []
    for num, titulo_bloque, _, principales in EST.BLOQUES:
        for p in principales:
            for vid, v in ((k, f) for k, f in EST.VARIANTES.items() if EST.principal_de(k) == p):
                cs = [casos[c] for c in v["casos"]]
                unicos = lambda clave: list(dict.fromkeys(x for c in cs for x in ([c[clave]] if isinstance(c[clave], str) else c[clave]) if x))  # noqa: E731
                out.append({"regla": vid, "tipo": "regla", "bloque": num, "bloque_titulo": titulo_bloque,
                            "principal": p, "principal_titulo": PRINCIPALES[p],
                            "relacionadas": [{"id": r, "titulo": PRINCIPALES[r]} for r in RELACIONADAS.get(vid, [])],
                            "titulo": v["titulo"], "definicion": v["definicion"], "condiciones": v["condiciones"],
                            "consecuencia": v["consecuencia"], "naturaleza": "Regla",
                            "fuentes": unicos("tipo_fuente_etiqueta"), "niveles": unicos("nivel"),
                            "hipotesis": unicos("hipotesis"),
                            "verificacion": next((c["verificacion"] for c in cs if c["verificacion"]), ""),
                            "casos": [{**c, "regla": c["regla"]} for c in cs]})
            out += [{**e, "bloque": num, "bloque_titulo": titulo_bloque}
                    for e in casos.values() if e["tipo"] != "regla" and e["principal"] == p]
    return out


def _entrada(r: str) -> dict:
    """Entrada del catalogo para compras: redaccion editorial y clasificacion en las 25 reglas principales."""
    from mto.reglas.clasificacion import EXTRAS, clasificar, naturaleza
    base = {"regla": r, "texto": ""} if r in EXTRAS else fuente(r)
    texto = _EDITORIAL.get(r, {}).get("texto", base["texto"])
    editorial = {k: v for k, v in _EDITORIAL.get(r, {}).items() if k != "texto"}
    editorial["naturaleza"] = naturaleza(r, editorial.get("naturaleza", ""))
    return {"regla": r, "texto": texto, **editorial, **clasificar(base)}


# Redaccion para compras: titulo, naturaleza, definicion, condiciones y consecuencia de cada regla del catalogo.
_EDITORIAL: dict[str, dict] = R.con("editorial")
