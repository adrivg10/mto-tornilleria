"""Clasificacion de cada entrada del catalogo en la arquitectura de 25 reglas principales.

Cada entrada es de un tipo, y cada especificacion va en la estructura que le corresponde:
- regla: como actua el sistema (las 25 reglas principales y sus variantes);
- conocimiento: correspondencias y restricciones tecnicas o del cliente, con su catalogo;
- hipotesis: premisas que una regla usa cuando la informacion explicita no basta (HYP01-HYP06);
- incidencia: codigos de incidencia (INC_*) y de aviso (AV_*) que produce el motor.
Las politicas (que hipotesis autoriza cada sistema) se describen en `politicas_vista()`."""
from __future__ import annotations

from mto.reglas import politicas

from mto.reglas import estructura as EST
from mto.reglas import registro as R

PRINCIPALES = EST.PRINCIPALES

REGLA, CONOCIMIENTO, HIPOTESIS, INCIDENCIA = "regla", "conocimiento", "hipotesis", "incidencia"

CLIENTE, NORMA_TECNICA, DISENO_PROPIO, MIXTA = "CLIENTE", "NORMA_TECNICA", "DISENO_PROPIO", "MIXTA"
CONVENCION = "CONVENCION"   # fuente de una hipotesis: convencion propuesta, pendiente de evidencia
TIPOS_FUENTE = {
    CLIENTE: "Cliente",
    NORMA_TECNICA: "Norma técnica",
    DISENO_PROPIO: "Diseño propio",
    MIXTA: "Mixta",
    CONVENCION: "Convención propuesta",
}

# Estado de verificacion de una fuente tecnica: identificada -> consultada -> aplicabilidad verificada.
FUENTE_IDENTIFICADA = "Fuente identificada · verificación documental pendiente"

# Caso -> variante -> regla principal (mto/reglas/estructura.py). Incidencias e hipótesis, por su propia tabla.
VARIANTE_DE = {c: v for v, f in EST.VARIANTES.items() for c in f["casos"]}
PRINCIPAL = {**{c: EST.principal_de(v) for c, v in VARIANTE_DE.items()},
             **{codigo: p for codigo, p in EST.INCIDENCIAS.values()}, **EST.HIPOTESIS_PRINCIPAL}
CODIGOS_INCIDENCIA = {codigo for codigo, _ in EST.INCIDENCIAS.values()}
# Responsabilidad secundaria de una variante.
RELACIONADAS = R.REGISTRO["relacionadas"]

# Entradas que no se ejecutan como regla propia: conocimiento con su catalogo en la pestaña «Catálogos».
_CONOCIMIENTO = set(R.con("conocimiento"))
# Entradas del catalogo que el motor no emite en la traza, pero que describen comportamiento real.
EXTRAS = tuple(r for r, e in R.ENTRADAS.items() if e.get("emitida") is False)
# Fuente real cuando no se deduce del origen: (tipo, referencia).
_FUENTE = {r: (c["tipo_fuente"], c["referencia"]) for r, c in R.con("clasificacion").items()}
# Nivel del fundamento de la operación (no del dato de entrada: E1 es la evidencia del MTO y va en la traza).
# E2 cálculo exacto · E3 correspondencia o regla del cliente · E4 deducción técnica. E5/E6 son de las hipótesis.
NIVEL = R.con("nivel")

HIPOTESIS_DE_REGLA = {h.regla: h.id for h in politicas.HIPOTESIS.values() if h.regla}

# Catalogo de hipotesis: premisa unica; la regla que la usa solo la referencia.
HIPOTESIS_FICHA = R.con("ficha")


def tipo_entrada(rid: str) -> str:
    if rid in politicas.HIPOTESIS:
        return HIPOTESIS
    if rid in CODIGOS_INCIDENCIA:
        return INCIDENCIA
    return REGLA   # caso de una variante (el conocimiento técnico también: su tabla está en «Catálogos»)


def naturaleza(rid: str, propuesta: str) -> str:
    """Criterio, salvaguarda, conocimiento del cliente / técnico, hipótesis, código de incidencia o de aviso."""
    tipo = tipo_entrada(rid)
    if tipo == HIPOTESIS:
        return "Hipótesis"
    if tipo == INCIDENCIA:
        return "Código de aviso" if rid.startswith("AV_") else "Código de incidencia"
    if rid in _CONOCIMIENTO:
        return "Conocimiento del cliente" if _fuente(rid, {})[0] == CLIENTE else "Conocimiento técnico"
    if propuesta in ("Traza / salvaguarda", "Salvaguarda"):
        return "Salvaguarda"
    return "Criterio"


def _fuente(rid: str, base: dict) -> tuple[str, str]:
    if rid in politicas.HIPOTESIS:
        return CONVENCION, ""
    if rid in _FUENTE:
        return _FUENTE[rid]
    if base.get("fuente") == "REGLA_ESCRITA":
        from mto.reglas.fuentes import SECCION_DOCUMENTO
        return CLIENTE, f"Reglas de tornillería {SECCION_DOCUMENTO[rid]}"
    if base.get("origen") == "Cliente":
        return CLIENTE, "Reglas de tornillería del cliente"
    return DISENO_PROPIO, ""


def clasificar(base: dict) -> dict:
    """Campos de la arquitectura de 25 reglas para una entrada (base = fuentes.fuente(id) o {regla})."""
    rid = base["regla"].split(":")[0]   # «N03.01.a:G5» -> N03.01.a
    tipo = tipo_entrada(rid)
    tipo_fuente, ref = _fuente(rid, base)
    hip = politicas.HIPOTESIS.get(rid)
    hyp_id = HIPOTESIS_DE_REGLA.get(rid)
    p = PRINCIPAL.get(rid, "")
    out = {"tipo": tipo, "principal": p, "principal_titulo": PRINCIPALES.get(p, ""),
           "variante": VARIANTE_DE.get(rid, ""),
           "tipo_fuente": tipo_fuente, "tipo_fuente_etiqueta": TIPOS_FUENTE[tipo_fuente], "referencia": ref,
           "nivel": politicas.nivel_efectivo(hip) if hip else NIVEL.get(rid, ""),
           "sistemas": list(politicas.sistemas_efectivos(hip)) if hip else [1, 2, 3],
           "hipotesis": [hyp_id] if hyp_id else [],
           "verificacion": FUENTE_IDENTIFICADA if tipo_fuente in (NORMA_TECNICA, MIXTA) else ""}
    if hyp_id:  # la regla se ejecuta en los tres sistemas; su resultado depende de la hipótesis
        out["sistemas_resultado"] = list(politicas.sistemas_efectivos(politicas.HIPOTESIS[hyp_id]))
    if hip:
        out.update(HIPOTESIS_FICHA[rid], regla_especifica=hip.regla,
                   estado=hip.estado or "")
        acept = politicas.aceptada_cliente(rid)
        if acept:   # convención autorizada por el cliente: E3 en los tres sistemas
            out.update(tipo_fuente=CLIENTE, tipo_fuente_etiqueta=TIPOS_FUENTE[CLIENTE],
                       confirmacion=f"Aceptada por el cliente ({acept['responsable']}, {acept['fecha'][:10]})",
                       aceptacion_cliente=acept)
    return out


def politicas_vista() -> list[dict]:
    """Pestaña «Políticas»: qué conocimiento e hipótesis puede consolidar cada sistema (las reglas son comunes)."""
    niveles = {1: "E1–E4 (y HYP01, aceptada)", 2: "E1–E5", 3: "E1–E6"}
    rfq = {1: "Las líneas resueltas de sets completos.", 2: "Las líneas resueltas de sets completos.",
           3: "Las líneas resueltas de sets completos."}
    from mto.reglas.estructura import POLITICAS
    return [{"id": POLITICAS[n], "numero": n, "nombre": s.nombre, "lema": s.lema, "alcance": s.alcance,
             "niveles": niveles[n],
             "hipotesis": [{"id": h.id, "titulo": HIPOTESIS_FICHA[h.id]["titulo"], "nivel": politicas.nivel_efectivo(h),
                            "aceptada_cliente": bool(politicas.aceptada_cliente(h.id))}
                           for h in politicas.HIPOTESIS.values() if n in politicas.sistemas_efectivos(h)],
             "rfq": rfq[n],
             "llm": ("Si su traducción del texto no interpretado coincide con el valor del motor, el texto queda "
                     "explicado; si no, revisión con la recomendación."
                     if n in politicas.SISTEMAS_CONFIRMACION_LLM else
                     "Todo texto no interpretado va a revisión; la traducción del LLM queda como recomendación.")}
            for n, s in politicas.SISTEMAS.items()]
