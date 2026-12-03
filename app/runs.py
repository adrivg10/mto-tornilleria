"""Reglas de un run sobre sus lineas (edicion humana, validacion, resumen).

Funciones puras sobre dicts con la forma de Line.to_dict(). El front no normaliza nada: la
edicion humana guarda el valor escrito tal cual y deja rastro (traza.edicion_humana) junto con
los valores del sistema (traza.valores_sistema) y sus motivos (traza.motivos_sistema).
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import re
from typing import Optional

from mto.verificacion import coherence
from mto.conocimiento import descriptores
from mto.conocimiento import equivalencias
from mto.verificacion import componente as V
from mto.conocimiento import tables as T
from mto.verificacion import sets as SETS
from mto.reglas import politicas as P
from mto.lectura.extract import Elem
from mto.model import ATRIBUTOS, FALTA, INCERTIDUMBRE, INCOHERENCIA, OBLIGATORIOS, PRINCIPALES, RESUELTA, REVISION_MANUAL, AttrTrace, Segment, motivo
from mto.salidas.export import ETIQUETA_AVISO, etiqueta_aviso, etiqueta_aviso_rfq, etiqueta_motivo, parse_aviso, parse_motivo

CAMPOS_EDITABLES = ATRIBUTOS + ("cantidad",)
SET_ACK_KEY = "set_incoherencias_reconocidas"  # motivos de set aceptados en el set (en cada linea de la fila)
FALTA_SET_MOTIVO = motivo(FALTA, coherence.FALTA_SET, coherence.DETALLE_COMPOSICION_AMBIGUA)  # FALTA_DATO_MTO:set por composicion ambigua (S01.02)
ACEPTADO_EN_SET = "ACEPTADO_EN_SET"            # linea resuelta por aceptacion de otra del set
_EXTRAPOLADA = "I02.01.b"
VALIDACION_REQUERIDA = OBLIGATORIOS + ("cantidad",)
CODIGO_DESCRIPCION_COLUMNA = "INC_DESCRIPCION_COLUMNA"


class ErrorRun(Exception):
    """Error de negocio con mensaje en espanol y codigo HTTP sugerido."""

    def __init__(self, mensaje: str, status: int = 422, detalle=None):
        super().__init__(mensaje)
        self.mensaje, self.status, self.detalle = mensaje, status, detalle


def _vacio(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def preparar_baseline(linea: dict) -> dict:
    """Guarda los valores y motivos del sistema para la auditoria (solo se llama al crear el run)."""
    linea["traza"]["valores_sistema"] = {c: linea[c] for c in CAMPOS_EDITABLES}
    linea["traza"]["motivos_sistema"] = list(linea["motivos"])
    linea["traza"].setdefault("edicion_humana", [])
    linea.setdefault("validado_sin_calidad", False)
    return linea


def _valor_nuevo(campo: str, raw):
    if campo == "cantidad":
        if _vacio(raw):
            return None
        try:
            if isinstance(raw, bool) or (isinstance(raw, float) and not raw.is_integer()):
                raise ValueError(raw)   # 2.7 no se trunca a 2, True no es 1
            n = int(raw.strip()) if isinstance(raw, str) else int(raw)
        except (TypeError, ValueError, OverflowError):
            raise ErrorRun("La cantidad debe ser un número entero.", detalle={"campo": campo})
        if n < 1:
            raise ErrorRun("La cantidad debe ser mayor que cero.", detalle={"campo": campo})
        return n
    if raw is None:
        return None
    texto = " ".join(str(raw).split())
    if texto == "" and campo == "acabado":
        return ""  # acabado vacio es valido (conveniencia de MTO)
    return texto or None


# El valor humano se normaliza con las tablas del motor. Solo cuenta una
# entrada que cubra TODO el valor escrito; si no, el valor queda tal cual (y, para nombre, calidad y
# acabado, material, norma y medida, marcado fuera de catalogo).
_CAMPOS_TABLA = ("nombre", "calidad", "norma", "acabado", "material", "medida")
_CAMPOS_CATALOGO = ("nombre", "calidad", "acabado", "medida", "material", "norma")
FUERA_CATALOGO = "FUERA_DE_CATALOGO"
MOTIVO_FUERA_CATALOGO = "valor editado fuera de catálogo"
MOTIVO_MEDIDA_NO_RECONOCIDA = "medida editada no reconocida"
MOTIVO_ACABADO_SIN_DETERMINAR = "acabado editado sin determinar"
_FINDERS_HUMANO = {"nombre": T.find_nombres, "norma": T.find_normas, "acabado": T.find_acabados,
                   "material": T.find_materiales}
_MATERIALES_CANONICOS = {v for _, v, _ in T.MATERIALES}
_REGLA_INFERIDA_RE = re.compile(r"^I01\.02\.[bc] material inferido")


def _cubre(m, texto: str) -> bool:
    return m.start == 0 and m.end == len(texto)


def _reconocer(campo: str, plano: str):
    """-> Match de la tabla que cubre todo el valor, o None (ninguna o varias / ambigua)."""
    if campo == "calidad":
        m = T.calidad_de_campo(plano.strip())
        ms = [m] if m is not None else []
    elif campo == "medida":
        # Solo una medida completa y sin longitud (M60, 7/8", M20x1.5). '60mm' o 'M12x60' no se reinterpretan.
        ms = [m for m in T.find_medidas(plano) if _cubre(m, plano) and m.extra.get("long") is None]
    else:
        ms = [m for m in _FINDERS_HUMANO[campo](plano) if _cubre(m, plano)]
        if not ms and campo == "material" and plano.strip() in _MATERIALES_CANONICOS:   # el valor ya normalizado ('AC')
            ms = [T.Match(0, len(plano), plano.strip(), plano.strip(), (T.REGLA_MATERIAL_ESCRITO,), {})]
    if len(ms) != 1 or ms[0].valor is None:
        return None
    return ms[0]


def _traza_humana(original, normalizado, reglas, flags_extra=(), escrito=None) -> dict:
    traza = {"fragmento": None, "original": original, "normalizado": normalizado, "reglas": list(reglas),
             "flags": ["EDITADO_HUMANO", *flags_extra], "componente": "HUMANO"}
    if escrito is not None:
        traza["escrito"] = escrito  # lo que escribio la persona (tras colapsar espacios)
    return traza


def _valor_atributo_humano(campo: str, texto):
    """-> (valor guardado, traza del atributo). `texto` ya viene sin espacios sobrantes (_valor_nuevo)."""
    if campo not in _CAMPOS_TABLA or texto is None or (campo == "acabado" and texto == ""):
        return texto, _traza_humana(texto, texto, [])
    m = _reconocer(campo, T.fold(texto))
    if m is None:
        extra = [FUERA_CATALOGO] if campo in _CAMPOS_CATALOGO else []
        reglas = ["N01.02.a"] if campo == "material" else []  # material escrito a mano = explicito
        return texto, _traza_humana(texto, texto, reglas, extra, escrito=texto)
    original = m.original if campo == "norma" else m.valor  # norma: la norma original canonica (DIN 933)
    return m.valor, _traza_humana(original, m.valor, m.reglas, escrito=texto)


def _elem_desde_linea(linea: dict) -> Elem:
    """Elem de mto/ reconstruido desde la linea: el valor actual es la verdad; la traza por atributo
    (norma original, reglas explicitas, derivacion) se toma de traza.atributos."""
    trazas = linea["traza"].get("atributos", {})
    attrs = {}
    for a in ATRIBUTOS:
        v = linea.get(a)
        if v is None:
            continue
        tr = trazas.get(a)
        if tr is None:
            attrs[a] = AttrTrace(None, v, v, [], [], "HUMANO")
        else:
            attrs[a] = AttrTrace(tr.get("fragmento"), tr.get("original"), v, list(tr.get("reglas") or []),
                                 list(tr.get("flags") or []), tr.get("componente"))
    nombre = linea.get("nombre")
    seg = Segment(nombre=nombre, nombre_raw=nombre or "", texto=linea["traza"].get("segmento", {})
                  .get("texto", ""), span=(0, 0))
    return Elem(seg=seg, nombre=nombre, attrs=attrs, cantidad=linea.get("cantidad"))


def _retirar_material_derivado(linea: dict, atributos: dict) -> None:
    linea["material"] = None
    linea["flags"] = [f for f in linea["flags"] if not _REGLA_INFERIDA_RE.match(f)]
    atributos.pop("material", None)


def _conflictos_calidad(linea: dict) -> list:
    """Conflictos descripcion-columna de la linea (en la re-verificacion no hay Elem con conflictos)."""
    out = []
    for m in linea["motivos"]:
        cat, obj, detalle = parse_motivo(m)
        if cat == INCOHERENCIA and obj == CODIGO_DESCRIPCION_COLUMNA:
            out.append(detalle)
    return out


def _inferir_material(linea: dict, editados: set) -> None:
    """H01.01.f: el material del motor (I01.02.b / I01.02.c) solo se rellena o se vuelve a derivar si la persona no
    lo ha tocado; nunca sustituye un valor humano. Sin regla univoca -> None (FALTA_DATO_MTO:material)."""
    if "material" in editados:
        return
    atributos = linea["traza"].setdefault("atributos", {})
    previo = atributos.get("material")
    derivado = previo is not None and "derivado" in (previo.get("flags") or [])
    if linea.get("material") is not None and not derivado:
        return
    d, bloqueos = V.deducir_material(_elem_desde_linea(linea), equivalencia=True, conflictos=_conflictos_calidad(linea))
    if bloqueos and d is None:   # no se infiere de una calidad incoherente; la incoherencia sigue emitida
        if derivado:
            _retirar_material_derivado(linea, atributos)
        linea["motivos"] = [m for m in linea["motivos"] if parse_motivo(m)[:2] != (FALTA, "material")]
        linea["motivos"].append(motivo(FALTA, "material", coherence.detalle_material_no_inferido(bloqueos)))
        return
    if d is None:
        if derivado:
            _retirar_material_derivado(linea, atributos)
        return
    valor, regla = d
    if valor != linea.get("material"):
        linea["flags"] = [f for f in linea["flags"] if not _REGLA_INFERIDA_RE.match(f)]
        linea["flags"].append(f"{regla} material inferido")
    linea["material"] = valor
    atributos["material"] = {k: v for k, v in vars(V.traza_material(d)).items()}
    atributos["material"]["componente"] = None


def _motivos_vigentes(linea: dict, previos: list, editados: set) -> list:
    """Motivos de la extraccion que siguen valiendo con los valores actuales (los de equivalencias y coherencias se
    recalculan siempre en la verificacion). Un dato obligatorio vacio sin motivo propio es una falta de dato; la
    cantidad sin motivo la cubre la verificacion. «No se pudo separar la fila» vale hasta que una persona edita la linea."""
    out: list = []
    for m in previos:
        cat, obj, _ = parse_motivo(m)
        if _es_falta_set(m):
            continue  # de alcance SET; reverificar lo recalcula con el contexto de la fila
        if cat == FALTA and linea.get(obj) is None:
            out.append(m)
        elif cat == INCERTIDUMBRE and obj == "segmentacion":
            if not editados:
                out.append(m)
        elif cat == INCERTIDUMBRE and obj not in editados:
            out.append(m)
        elif cat == INCOHERENCIA and obj == CODIGO_DESCRIPCION_COLUMNA:
            out.append(m)
    sin_fila = any(parse_motivo(x)[1] == "segmentacion" for x in out)
    for attr in OBLIGATORIOS:
        if linea.get(attr) is None and not sin_fila and not any(parse_motivo(x)[1] == attr for x in out):
            out.append(motivo(FALTA, attr))
    for attr in editados & set(ATRIBUTOS):
        tr = linea["traza"].get("atributos", {}).get(attr) or {}
        if FUERA_CATALOGO in (tr.get("flags") or []):
            out.append(motivo(INCERTIDUMBRE, attr, MOTIVO_MEDIDA_NO_RECONOCIDA if attr == "medida" else MOTIVO_FUERA_CATALOGO))
    if linea["traza"].get("cantidad_sin_recalcular") and linea.get("cantidad") is None and "cantidad" not in editados:
        out.append(motivo(INCERTIDUMBRE, "cantidad", "la cantidad editada del principal no se puede repartir con la "
                                                     "multiplicidad de este componente"))
    if "acabado" in editados and linea.get("acabado") is None:   # '' = sin acabado (valido); None = sin determinar
        out.append(motivo(INCERTIDUMBRE, "acabado", MOTIVO_ACABADO_SIN_DETERMINAR))
    return out


def reverificar(linea: dict, hermanas=None) -> None:
    """H01.01.a/H01.01.d/H01.01.e: recalcula la linea entera sobre sus valores actuales, con las mismas
    comprobaciones que el procesamiento (mto/verificacion/componente.py). Modifica `linea` (copia del
    caller). Las incoherencias se señalan, no se corrigen (H02.01). `hermanas`: las otras lineas del
    mismo item_origen (V02.05.a: el set se verifica junto; sin ellas no hay INC_SET). None = sin
    contexto de set (edicion de una linea suelta): el FALTA_DATO_MTO:set que tenia se conserva (S01.02)."""
    t = linea["traza"]
    editados = {e["campo"] for e in t["edicion_humana"]}
    if not editados and any(parse_motivo(m)[1] == "segmentacion" for m in linea["motivos"]):
        return  # fila sin separar y sin editar: no hay componente que verificar (como en el procesamiento)
    _inferir_material(linea, editados)
    el = _elem_desde_linea(linea)
    # Mismas comprobaciones que el procesamiento del MTO (mto/verificacion/componente.py), sobre los motivos de la extraccion que
    # siguen valiendo con los valores actuales.
    ver = V.verificar(el, _motivos_vigentes(linea, linea["motivos"], editados), _hallazgos_set(linea, hermanas or ()),
                      _falta_set_linea(linea, hermanas, linea["motivos"]))
    linea["motivos"] = list(dict.fromkeys(ver.motivos))
    linea["estado"] = ver.estado
    linea["avisos"] = ver.avisos
    linea["norma_original"] = equivalencias.norma_original(el)
    t["equivalencia"] = ver.equivalencia.to_traza()
    t["coherencias"] = [h._asdict() for h in ver.hallazgos]
    seg = t.get("segmento") or {}  # los descriptores se vuelven a contrastar con la norma actual
    t["descriptores"] = descriptores.traza(ver.descriptores, seg.get("texto", ""), (seg.get("span") or [0])[0])
    linea["grupo_calidad"] = V.grupo_calidad(el)
    cubiertos = _atributos_cubiertos(editados)
    # Una hipotesis cuyos atributos son todos de la persona deja de aplicar (o de bloquearse).
    linea["hipotesis_aplicadas"] = _sin_cubiertos(linea.get("hipotesis_aplicadas"), cubiertos)
    linea["hipotesis_no_autorizadas"] = _sin_cubiertos(linea.get("hipotesis_no_autorizadas"), cubiertos)


def _atributos_cubiertos(editados: set) -> set:
    """Atributos que ya no dependen de una hipotesis: los escritos por la persona. El material derivado de una
    calidad editada tambien (H01.01.f: se vuelve a derivar de un valor humano, no de la calidad del sistema)."""
    cubiertos = set(editados)
    if "calidad" in editados:
        cubiertos.add("material")
    return cubiertos


def _sin_cubiertos(hipotesis, cubiertos: set) -> list:
    """Quita de cada hipotesis los atributos cubiertos; descarta las que se quedan sin atributos."""
    out = []
    for h in hipotesis or []:
        restantes = [a for a in h["atributos"] if a not in cubiertos]
        if restantes:
            out.append({**h, "atributos": restantes})
    return out


def _reverificada(linea: dict, hermanas=None) -> dict:
    nueva = copy.deepcopy(linea)
    reverificar(nueva, hermanas)
    return nueva


def editar(linea: dict, cambios: dict, hermanas=None) -> dict:
    """Aplica cambios humanos a una linea (copia), normalizados y re-verificados. Devuelve la linea nueva."""
    if not isinstance(cambios, dict) or not cambios:
        raise ErrorRun("No hay cambios que aplicar.")
    desconocidos = [c for c in cambios if c not in CAMPOS_EDITABLES]
    if desconocidos:
        raise ErrorRun(f"Campo no editable: {', '.join(desconocidos)}.", detalle={"campos": desconocidos})
    nueva = copy.deepcopy(linea)
    t = nueva["traza"]
    cambiados = []
    for campo, raw in cambios.items():
        texto = _valor_nuevo(campo, raw)
        valor, traza = (_valor_atributo_humano(campo, texto) if campo in ATRIBUTOS else (texto, None))
        antes = nueva.get(campo)
        traza_antes = (t.get("atributos") or {}).get(campo) or {}
        # norma: el valor ISO puede ser igual y cambiar la norma original (DIN 934 -> ISO 4032): es un cambio
        cambia_original = campo == "norma" and traza["original"] != traza_antes.get("original")
        flags_antes = traza_antes.get("flags") or []
        # H02: si la persona escribe el mismo valor que el sistema había deducido (o extrapolado), lo confirma: pasa a
        # ser suyo y deja de recalcularse aunque cambie su evidencia. Un valor ya escrito en el MTO o por ella no cambia.
        confirma = (antes == valor and campo in ATRIBUTOS and "EDITADO_HUMANO" not in flags_antes
                    and ("derivado" in flags_antes or "extrapolada" in flags_antes
                         or any(str(r).startswith(("I01", "I02")) for r in traza_antes.get("reglas") or [])))
        if antes == valor and not cambia_original and not confirma:
            continue
        nueva[campo] = valor
        cambiados.append(campo)
        entrada = {"campo": campo, "antes": antes, "despues": valor, "sistema": t["valores_sistema"].get(campo)}
        if confirma:
            entrada["confirmado"] = True
        for p in t.get("llm") or []:   # la persona aplica la propuesta del LLM: queda registrada como aceptada
            if p.get("resultado") == "propuesta" and p.get("atributo") == campo and p.get("valor") == valor:
                p["resultado"] = "propuesta_aplicada"
                entrada["propuesta_llm"] = True
        if campo in ATRIBUTOS:
            if campo in _CAMPOS_TABLA:
                entrada["escrito"] = texto
            t.setdefault("atributos", {})[campo] = traza
        t["edicion_humana"].append(entrada)
    if not cambiados:
        return nueva
    t["incoherencias_reconocidas"] = []
    nueva["validado_por_humano"] = False
    nueva["validado_sin_calidad"] = False  # editar reabre la linea: la confirmacion sin calidad caduca
    if "EDITADO_HUMANO" not in nueva["flags"]:
        nueva["flags"].append("EDITADO_HUMANO")
    reverificar(nueva, hermanas)
    return nueva


SIN_ACABADO = ""  # valor elegido por la persona para "la fila no indica acabado"


def opciones_acabado() -> list[str]:
    """Catalogo de acabados de reglas §9 (los valores canonicos que escribe el sistema)."""
    return sorted({valor for _, valor in T.ACABADOS})


def _elegir_acabado(nueva: dict, elegido: str) -> None:
    """Acabado null (sin determinar): la persona elige un acabado del catalogo o 'Sin acabado'.
    Queda en la auditoria como decision humana (origen VALIDACION)."""
    if elegido != SIN_ACABADO and elegido not in opciones_acabado():
        raise ErrorRun("Acabado no reconocido. Elija un acabado de la lista o «Sin acabado».",
                       detalle={"campos": ["acabado"]})
    t = nueva["traza"]
    t["edicion_humana"].append({"campo": "acabado", "antes": None, "despues": elegido,
                                "sistema": t.get("valores_sistema", {}).get("acabado"),
                                "origen": "VALIDACION"})
    t.setdefault("atributos", {})["acabado"] = {
        "fragmento": None, "original": elegido, "normalizado": elegido, "reglas": [],
        "flags": ["EDITADO_HUMANO"], "componente": "HUMANO"}
    nueva["acabado"] = elegido
    if "EDITADO_HUMANO" not in nueva["flags"]:
        nueva["flags"].append("EDITADO_HUMANO")


CONFIRMACION_SIN_CALIDAD = "confirmar_sin_calidad"


CAMPOS_EXCEPCION = ("autorizado_por", "justificacion")


def _registro_excepcion(linea: dict, incoherencias: list, excepcion: Optional[dict]) -> dict:
    """Excepción técnica autorizada (H03.02): quién, cuándo, por qué y qué especificación exacta se aceptó. Exige
    autorizado_por y justificacion. El diagnóstico se conserva; la excepción caduca si cambia la especificación."""
    excepcion = excepcion or {}
    faltan = [c for c in CAMPOS_EXCEPCION if not str(excepcion.get(c) or "").strip()]
    if faltan:
        raise ErrorRun("Aceptar una incoherencia es una excepción: indique quién la autoriza y la justificación.",
                       status=422, detalle={"campos": faltan, "incoherencias": [etiqueta_motivo(m) for m in incoherencias]})
    return {"autorizado_por": str(excepcion["autorizado_por"]).strip(),
            "justificacion": str(excepcion["justificacion"]).strip(),
            "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "alcance": "set" if any(_es_set_motivo(m) for m in incoherencias) else "componente",
            "incoherencias": list(incoherencias),
            "especificacion": {c: linea.get(c) for c in ("nombre", "material", "calidad", "medida", "longitud", "norma",
                                                         "acabado", "cantidad")}}


def validar(linea: dict, reconocer_incoherencias: bool, acabado: Optional[str] = None,
            confirmar_sin_calidad: bool = False, hermanas=None, excepcion: Optional[dict] = None) -> dict:
    """Confirma la linea como RESUELTA 'validado por humano'. Requiere datos completos; si el
    acabado esta sin determinar (null), la persona debe elegirlo; si hay incoherencias, que la
    persona las reconozca explicitamente. Sin calidad (H03.01) solo se valida con
    `confirmar_sin_calidad`, que queda persistido como validado_sin_calidad."""
    linea = _reverificada(linea, hermanas)  # validar re-verifica antes de cualquier comprobacion
    faltan = [c for c in VALIDACION_REQUERIDA if _vacio(linea.get(c))]
    sin_calidad = "calidad" in faltan
    if sin_calidad and not confirmar_sin_calidad:
        raise ErrorRun("La línea no tiene calidad. Para validarla sin calidad, confirme que se crea "
                       f"sin calidad ({CONFIRMACION_SIN_CALIDAD}: true).",
                       detalle={"campos": ["calidad"], "confirmacion": CONFIRMACION_SIN_CALIDAD})
    if sin_calidad:
        faltan.remove("calidad")
    if faltan:
        raise ErrorRun("Faltan datos para validar la línea: " + ", ".join(
            etiqueta_motivo(motivo(FALTA, c)).split(": ", 1)[1] for c in faltan),
            detalle={"campos": faltan})
    if linea.get("acabado") is None and acabado is None:
        raise ErrorRun("Elija el acabado de la línea (lista N01.03 o «Sin acabado») antes de validar.",
                       detalle={"campos": ["acabado"], "opciones": opciones_acabado()})
    incoherencias = [m for m in linea["motivos"] if parse_motivo(m)[0] == INCOHERENCIA or _es_falta_set(m)]
    if incoherencias and not reconocer_incoherencias:
        hay_inc = any(parse_motivo(m)[0] == INCOHERENCIA for m in incoherencias)
        raise ErrorRun("La línea tiene incoherencias. Revíselas y confírmelas para validar." if hay_inc else
                       "El set tiene varios principales y su composición es ambigua. Revíselo y confírmelo para validar.",
                       status=409, detalle={"incoherencias": [etiqueta_motivo(m) for m in incoherencias],
                                            "alcance_set": [etiqueta_motivo(m) for m in incoherencias
                                                            if _es_set_motivo(m)]})
    registro = _registro_excepcion(linea, incoherencias, excepcion) if incoherencias else None
    nueva = copy.deepcopy(linea)
    if linea.get("acabado") is None:
        _elegir_acabado(nueva, acabado)
    if registro:
        nueva["traza"]["excepcion"] = registro
    t = nueva["traza"]
    if "no_decidible" in t:
        t["no_decidible_al_validar"] = t.pop("no_decidible")
    nueva["traza"]["motivos_al_validar"] = list(linea["motivos"])
    for p in t.get("llm") or []:   # la persona valida con la recomendacion del LLM ya reflejada en la linea
        if p.get("resultado") == "propuesta" and p.get("atributo") and nueva.get(p["atributo"]) == p.get("valor"):
            p["resultado"] = "confirmada_por_persona"
    nueva["traza"]["incoherencias_reconocidas"] = incoherencias
    nueva["motivos"] = []
    nueva["estado"] = RESUELTA
    nueva["validado_por_humano"] = True
    nueva["validado_sin_calidad"] = sin_calidad
    if "VALIDADO_HUMANO" not in nueva["flags"]:
        nueva["flags"].append("VALIDADO_HUMANO")
    return nueva


# ---------------------------------------------------------------- el set = item_origen
def _segmentada(linea: dict) -> bool:
    return linea.get("nombre") is not None  # las lineas sin segmentar no entran en ningun set


def _es_set_inc(m: str) -> bool:
    return parse_motivo(m)[1] == coherence.INC_SET_MEDIDA


def _es_falta_set(m: str) -> bool:
    return parse_motivo(m)[:2] == (FALTA, coherence.FALTA_SET)


def _es_set_motivo(m: str) -> bool:
    """H03.02/S01.02: motivo de alcance SET (INC_SET_MEDIDA o FALTA_DATO_MTO:set): lo acepta el set."""
    return _es_set_inc(m) or _es_falta_set(m)


def _subset(linea: dict) -> int:
    """S01.02: subset de la fila al que pertenece la linea (pipeline: traza.subset). Ejecuciones guardadas sin subset: 0."""
    return linea["traza"].get("subset") or 0


def _composicion_ambigua(fila: list) -> bool:
    """S01.02: la fila se leyo con composicion ambigua y sigue teniendo dos o mas principales."""
    segm = [l for l in fila if _segmentada(l)]
    return (any(l["traza"].get("composicion_ambigua") for l in segm)
            and coherence.varios_principales([l["nombre"] for l in segm]))


def _falta_set_linea(linea: dict, hermanas, previos: list) -> list:
    """S01.02: FALTA_DATO_MTO:set de la fila (composicion ambigua), sin el que la persona ya acepto
    en el set. `hermanas` None (sin contexto de set): se conserva el que la linea tenia."""
    if not _segmentada(linea):
        return []
    if hermanas is None:
        return [m for m in previos if _es_falta_set(m)]
    aceptados = set(linea["traza"].get(SET_ACK_KEY) or [])
    return [FALTA_SET_MOTIVO] if _composicion_ambigua([linea, *hermanas]) and FALTA_SET_MOTIVO not in aceptados else []


def _hallazgos_set(linea: dict, hermanas) -> list:
    """V02.05.a: hallazgos de alcance SET del subset de la linea (ella y sus hermanas del mismo subset,
    S01.02; via coherence.check_set), sin los motivos que la persona ya acepto en el set (clave: el texto
    exacto del motivo)."""
    if not _segmentada(linea):
        return []
    comps = [(l["nombre"], l.get("medida")) for l in [linea, *hermanas]
             if _segmentada(l) and _subset(l) == _subset(linea)]
    aceptados = set(linea["traza"].get(SET_ACK_KEY) or [])
    return [h for h in coherence.check_set(comps) if motivo(INCOHERENCIA, h.codigo, h.detalle) not in aceptados]


def _motivos_set(fila: list, subset: Optional[int] = None) -> list:
    """Motivos de alcance SET de una fila ahora mismo, sin tener en cuenta aceptaciones: las incoherencias de
    medida de cada subset (V02.05.a; solo las de `subset` si se indica) y el FALTA_DATO_MTO:set de la
    fila si su composicion es ambigua (S01.02)."""
    segm = [l for l in fila if _segmentada(l)]
    por_linea = coherence.check_subsets([(l["nombre"], l.get("medida"), _subset(l)) for l in segm])
    out = list(dict.fromkeys(motivo(INCOHERENCIA, h.codigo, h.detalle) for l, hs in zip(segm, por_linea)
                             if subset is None or _subset(l) == subset for h in hs))
    if _composicion_ambigua(segm):
        out.append(FALTA_SET_MOTIVO)
    return out


def _otras(linea: dict, fila: list) -> list:
    return [l for l in fila if l["linea_id"] != linea["linea_id"] and _segmentada(l)]


def _extrapolada(linea: dict) -> bool:
    return _EXTRAPOLADA in ((linea["traza"].get("atributos", {}).get("medida") or {}).get("reglas") or [])


def _indice(lineas: list, lid: str) -> int:
    for i, l in enumerate(lineas):
        if l["linea_id"] == lid:
            return i
    raise ErrorRun(f"No existe la línea {lid} en esta carga.", 404)


def _reabrir(linea: dict) -> None:
    """Como editar: la linea vuelve a revision y su aceptacion humana caduca."""
    linea["validado_por_humano"] = False
    linea["validado_sin_calidad"] = False
    linea["traza"]["incoherencias_reconocidas"] = []
    linea["traza"].pop(SET_ACK_KEY, None)  # la aceptacion en set de ESTA linea caduca tambien
    linea["traza"].pop("aceptado_en_set_desde", None)
    linea["traza"].pop("excepcion", None)          # la excepción autorizada caduca con la especificación aceptada
    linea["flags"] = [f for f in linea["flags"] if f != ACEPTADO_EN_SET]


def _propagar_medida(fila: list, origen: dict, antes, despues) -> None:
    """H01.01.h: la medida extrapolada de las hermanas de su subset sigue a la medida de su fuente (la linea editada,
    que antes no era extrapolada). Solo cambian las que aun tienen el valor de la fuente: las escritas en el
    MTO o editadas por una persona no se tocan. Una hermana ya validada se reabre (como editar)."""
    for sib in fila:
        if sib["linea_id"] == origen["linea_id"] or not _segmentada(sib) or not _extrapolada(sib):
            continue
        if _subset(sib) != _subset(origen):
            continue  # la medida solo se extrapola dentro del subset
        if sib.get("medida") != antes:
            continue
        sib["medida"] = despues
        tr = sib["traza"]["atributos"]["medida"]
        tr["original"] = despues
        tr["normalizado"] = despues
        sib["traza"].setdefault("extrapolacion_set", []).append(
            {"desde": antes, "hasta": despues, "origen": origen["linea_id"]})
        if sib["validado_por_humano"]:
            _reabrir(sib)


def _multiplicidad(linea: dict) -> int:
    return (linea["traza"].get("cantidad") or {}).get("multiplicidad") or 1


def _propagar_cantidad(fila: list, origen: dict, antes: int, despues: int) -> None:
    """La cantidad de los componentes del set sale de la del principal (I03.01): si una persona cambia la del
    principal, las hermanas de su subset que aun tienen la cantidad derivada de la anterior se recalculan con su
    multiplicidad. Las editadas por una persona no se tocan; si la nueva cantidad no casa con la multiplicidad
    del principal, la hermana no se recalcula y va a revision. Una hermana ya validada se reabre."""
    m_origen = _multiplicidad(origen)
    for sib in fila:
        if sib["linea_id"] == origen["linea_id"] or not _segmentada(sib) or _subset(sib) != _subset(origen):
            continue
        if any(e["campo"] == "cantidad" for e in sib["traza"]["edicion_humana"]) or sib.get("cantidad") is None:
            continue
        m = _multiplicidad(sib)
        if antes % m_origen or sib["cantidad"] != antes // m_origen * m:
            continue   # su cantidad no sale de la del principal
        nueva = despues // m_origen * m if despues % m_origen == 0 else None
        sib["cantidad"] = nueva
        sib["traza"].setdefault("cantidad_set", []).append(
            {"desde": antes, "hasta": despues, "origen": origen["linea_id"], "resultado": nueva})
        if nueva is None:
            sib["traza"]["cantidad_sin_recalcular"] = True
        if sib["validado_por_humano"]:
            _reabrir(sib)


def editar_en_run(run: dict, lid: str, cambios: dict) -> dict:
    """PATCH de una linea dentro de su set (H01.01.h): edita la linea, recalcula las medidas extrapoladas de
    sus hermanas y re-verifica el set completo. Reabre las aceptaciones en set que ya no casan con la
    incoherencia actual. Modifica run["lineas"]; devuelve la linea editada."""
    lineas = run["lineas"]
    actual = lineas[_indice(lineas, lid)]
    actual["sistema"] = run.get("sistema", P.SISTEMA_POR_DEFECTO)  # la re-verificacion usa el sistema del run
    nueva = editar(actual, cambios)
    if nueva["traza"]["edicion_humana"] == actual["traza"]["edicion_humana"]:
        return nueva  # nada cambio: el run queda como estaba
    _reabrir(nueva)  # la linea editada pierde su validacion o aceptacion en set previa
    fila = [nueva if l["linea_id"] == lid else copy.deepcopy(l) for l in lineas if l["item_origen"] == actual["item_origen"]]
    if actual.get("medida") is not None and actual.get("medida") != nueva.get("medida") and not _extrapolada(actual):
        _propagar_medida(fila, nueva, actual["medida"], nueva.get("medida"))
    if (nueva.get("nombre") in PRINCIPALES and actual.get("cantidad") is not None and nueva.get("cantidad") is not None
            and actual["cantidad"] != nueva["cantidad"]):
        _propagar_cantidad(fila, nueva, actual["cantidad"], nueva["cantidad"])
    for sib in fila:  # aceptacion en set que caduca: el set ya no es el que se acepto (o ya es coherente)
        if sib["linea_id"] == lid or not sib["validado_por_humano"] or not _segmentada(sib):
            continue
        actuales = set(_motivos_set(fila, _subset(sib)))
        acks = {m for m in sib["traza"].get("incoherencias_reconocidas") or [] if _es_set_motivo(m)}
        if acks and ((actuales and acks != actuales) or (not actuales and ACEPTADO_EN_SET in sib["flags"])):
            _reabrir(sib)
    for sib in fila:  # re-verificacion con el contexto del set (lo no validado y la linea editada)
        if sib["linea_id"] == lid or (not sib["validado_por_humano"] and _segmentada(sib)):
            reverificar(sib, _otras(sib, fila))
    for l in fila:
        lineas[_indice(lineas, l["linea_id"])] = l
    return nueva


def validar_en_run(run: dict, lid: str, reconocer: bool, acabado: Optional[str] = None,
                   confirmar_sin_calidad: bool = False, excepcion: Optional[dict] = None) -> dict:
    """Validar una linea con el contexto de su set (H03.02). Si la persona reconoce incoherencias de set,
    la aceptacion vale para el set: el resto de lineas cuyo unico bloqueo era esa incoherencia pasan a RESUELTA
    «aceptado en set» (validado por humano, flag ACEPTADO_EN_SET); las que tienen bloqueos propios siguen en
    revision. Modifica run["lineas"]; devuelve la linea validada."""
    lineas = run["lineas"]
    actual = lineas[_indice(lineas, lid)]
    actual["sistema"] = run.get("sistema", P.SISTEMA_POR_DEFECTO)  # la re-verificacion usa el sistema del run
    fila_orig = [l for l in lineas if l["item_origen"] == actual["item_origen"]]
    nueva = validar(actual, reconocer, acabado, confirmar_sin_calidad, hermanas=_otras(actual, fila_orig),
                    excepcion=excepcion)
    fila = [nueva if l["linea_id"] == lid else copy.deepcopy(l) for l in fila_orig]
    inc_set = [m for m in nueva["traza"]["incoherencias_reconocidas"] if _es_set_motivo(m)]
    if inc_set:
        for l in fila:  # la incoherencia de medida es de su subset; la composicion ambigua, de toda la fila
            suyos = [m for m in inc_set if _es_falta_set(m) or _subset(l) == _subset(nueva)]
            l["traza"][SET_ACK_KEY] = list(dict.fromkeys([*(l["traza"].get(SET_ACK_KEY) or []), *suyos]))
        for sib in fila:
            if sib is nueva or sib["validado_por_humano"] or not _segmentada(sib):
                continue
            previos = [m for m in sib["motivos"] if _es_set_motivo(m)]
            reverificar(sib, _otras(sib, fila))
            # tras re-verificar con lo reconocido: lo que queda son bloqueos propios (o de set sin reconocer)
            if previos and not sib["motivos"]:
                sib["estado"] = RESUELTA
                sib["validado_por_humano"] = True
                sib["motivos"] = []
                sib["traza"]["incoherencias_reconocidas"] = previos
                sib["traza"]["aceptado_en_set_desde"] = lid
                if nueva["traza"].get("excepcion"):   # la misma autorización, extendida al set
                    sib["traza"]["excepcion"] = {**nueva["traza"]["excepcion"], "desde": lid,
                                                 "especificacion": {c: sib.get(c) for c in nueva["traza"]["excepcion"]["especificacion"]}}
                if ACEPTADO_EN_SET not in sib["flags"]:
                    sib["flags"].append(ACEPTADO_EN_SET)
    for l in fila:
        lineas[_indice(lineas, l["linea_id"])] = l
    return nueva


def vista_set(lineas: list, item_origen) -> dict:
    """GET de un set (H01.02): todas las lineas de la fila, cada una con su `subset` (S01.02);
    `rompe_coherencia` solo en el componente que rompe la medida dentro de su subset (coherence.discrepancias_set)."""
    fila = [l for l in lineas if str(l["item_origen"]) == str(item_origen)]
    if not fila:
        raise ErrorRun(f"No existe el conjunto {item_origen} en esta carga.", 404)
    segm = [l for l in fila if _segmentada(l)]
    rompen = set()
    for k in sorted({_subset(l) for l in segm}):
        sub = [l for l in segm if _subset(l) == k]
        rompen |= {sub[i]["linea_id"] for i, _h in coherence.discrepancias_set([(l["nombre"], l.get("medida")) for l in sub])}
    hallazgos = _motivos_set(fila)
    reconocidas = list(dict.fromkeys(m for l in fila for m in (l["traza"].get(SET_ACK_KEY) or [])))
    return {
        "item_origen": fila[0]["item_origen"],
        "coherente": not any(_es_set_inc(m) for m in hallazgos),  # la composicion ambigua tiene su propio campo
        "subsets": len({_subset(l) for l in segm}),  # 1 salvo fila con varios principales
        "composicion_ambigua": _composicion_ambigua(fila),
        "incoherencias": [{"codigo": m, "etiqueta": etiqueta_motivo(m)} for m in hallazgos],
        "incoherencias_reconocidas": [{"codigo": m, "etiqueta": etiqueta_motivo(m)} for m in reconocidas],
        "estado_set": SETS.estados_sets(lineas).get(str(fila[0]["item_origen"])),
        "lineas": [{**serializar(l, SETS.estados_sets(lineas)), "rompe_coherencia": l["linea_id"] in rompen}
                   for l in fila],
    }


def completar_legado(linea: dict) -> dict:
    """Completa campos que faltan en ejecuciones guardadas. Sin avisos ni norma original: se cargan con avisos=[]
    y norma_original=None (sin recalcular nada). Modifica y devuelve la linea."""
    linea.setdefault("avisos", [])
    linea.setdefault("norma_original", None)
    # sin estado_acabado: None se muestra como "—" (no decidible / no leido).
    linea.setdefault("estado_acabado", None)
    # sin grupo de calidad (null) ni confirmacion de validacion sin calidad.
    linea.setdefault("grupo_calidad", None)
    linea.setdefault("validado_sin_calidad", False)
    # sin sistema (se cargan con el sistema por defecto) ni hipotesis.
    linea.setdefault("sistema", P.SISTEMA_POR_DEFECTO)
    linea.setdefault("hipotesis_aplicadas", [])
    linea.setdefault("hipotesis_no_autorizadas", [])
    return linea


def completar_run(run: dict) -> dict:
    """Un run guardado sin sistema se carga con el sistema por defecto (3). Modifica y devuelve el run."""
    run.setdefault("sistema", P.SISTEMA_POR_DEFECTO)
    for linea in run["lineas"]:
        completar_legado(linea)
        linea.setdefault("sistema", run["sistema"])
    return run


CAUSAS_RFQ_ETIQUETA = {
    SETS.SET_EN_REVISION: "Su set está en revisión",
}


def _hipotesis_vista(h: dict) -> dict:
    reg = P.HIPOTESIS.get(h["id"])
    out = {**h, "etiqueta": reg.etiqueta if reg else h["id"],
           "interpretacion": reg.interpretacion if reg else ""}
    if "sistemas" in h:  # no autorizada: en que sistema se resuelve (min) y como se nombra
        out["resolveria_en"] = min(h["sistemas"])
        out["sistemas_texto"] = P.texto_sistemas(h["sistemas"])
    return out


def serializar(linea: dict, estados_set: Optional[dict] = None, retencion: Optional[dict] = None) -> dict:
    """Vista para el front: anade etiquetas en espanol de cada motivo y de cada aviso.
    Los avisos son informativos: no aparecen en motivos_detalle ni cambian el estado.
    `estados_set` (item_origen -> RESUELTO/EN_REVISION, de mto.sets.estados_sets sobre la carga completa)
    rellena `estado_set` (D01.03); sin el, estado_set es None."""
    out = dict(linea)
    out["estado_set"] = None if estados_set is None else estados_set.get(str(linea["item_origen"]))
    out["subset"] = _subset(linea)  # subset de la fila (0 salvo fila con varios principales)
    out["motivos_detalle"] = []
    for m in linea["motivos"]:
        cat, obj, det = parse_motivo(m)
        out["motivos_detalle"].append({"codigo": m, "categoria": cat, "objeto": obj,
                                       "detalle": det, "etiqueta": etiqueta_motivo(m)})
    out["avisos_detalle"] = []
    for a in linea.get("avisos") or []:
        codigo, det = parse_aviso(a)
        out["avisos_detalle"].append({"codigo": codigo, "titulo": ETIQUETA_AVISO.get(codigo, codigo),
                                      "detalle": det, "etiqueta": etiqueta_aviso(a),
                                      # el mismo texto que ve el proveedor en la RFQ, sin el título del aviso
                                      "detalle_legible": etiqueta_aviso_rfq(a).partition(": ")[2] or det})
    out["editada"] = bool(linea["traza"].get("edicion_humana"))
    # Modalidad (funcion pura), hipotesis con etiqueta en espanol y causas de retencion en la RFQ.
    out["modalidad"] = P.modalidad(linea)
    out["hipotesis_aplicadas"] = [_hipotesis_vista(h) for h in linea.get("hipotesis_aplicadas") or []]
    out["hipotesis_no_autorizadas"] = [_hipotesis_vista(h) for h in linea.get("hipotesis_no_autorizadas") or []]
    causas = (retencion or {}).get(linea["linea_id"], [])
    out["retencion_rfq"] = [{"codigo": c, "etiqueta": CAUSAS_RFQ_ETIQUETA[c]} for c in causas]
    return out


def filtrar(lineas: list[dict], vista: str = "todas", motivo_cat: Optional[str] = None,
            atributo: Optional[str] = None, texto: Optional[str] = None) -> list[dict]:
    res = []
    q = (texto or "").strip().lower()
    # La vista de revision muestra el set entero si esta EN_REVISION (incluye componentes RESUELTA).
    sets_rev = SETS.en_revision(lineas)
    for l in lineas:
        if vista == "revision" and str(l["item_origen"]) not in sets_rev:
            continue
        # Un componente no aparece en resueltas hasta que todo su set este resuelto.
        if vista == "resueltas" and (l["estado"] != RESUELTA or str(l["item_origen"]) in sets_rev):
            continue
        if motivo_cat and not any(parse_motivo(m)[0] == motivo_cat for m in l["motivos"]):
            continue
        if atributo and not any(parse_motivo(m)[1] == atributo for m in l["motivos"]):
            continue
        if q:
            campos = [str(l.get("item_origen", "")), str(l.get("nombre") or ""),
                      str(l["traza"].get("fila_texto", ""))]
            if not any(q in c.lower() for c in campos):
                continue
        res.append(l)
    return res


def resumen(lineas: list[dict]) -> dict:
    por_motivo = {FALTA: 0, INCOHERENCIA: 0, INCERTIDUMBRE: 0}
    por_atributo: dict[str, int] = {}
    sets_rev = SETS.en_revision(lineas)
    for l in lineas:
        cats = set()
        for m in l["motivos"]:
            cat, obj, _ = parse_motivo(m)
            cats.add(cat)
            if cat in (FALTA, INCERTIDUMBRE):
                por_atributo[obj] = por_atributo.get(obj, 0) + 1
        for c in cats:
            por_motivo[c] += 1
    return {
        "lineas": len(lineas),
        "resueltas": sum(1 for l in lineas if l["estado"] == RESUELTA),
        "en_revision": sum(1 for l in lineas if l["estado"] == REVISION_MANUAL),
        "validadas_por_humano": sum(1 for l in lineas if l["validado_por_humano"]),
        # Conteos de sets; las lineas por estado de arriba no cambian.
        "sets_total": len(SETS.estados_sets(lineas)),
        "sets_en_revision": len(sets_rev),
        "lineas_retenidas_rfq": len(SETS.retencion_rfq(lineas)),
        # Vistas de la interfaz: lineas de sets resueltos / de sets en revision (cada linea en una sola).
        "lineas_set_resuelto": sum(1 for l in lineas if str(l["item_origen"]) not in sets_rev),
        "lineas_set_en_revision": sum(1 for l in lineas if str(l["item_origen"]) in sets_rev),
        "con_avisos": sum(1 for l in lineas if l.get("avisos")),
        "editadas": sum(1 for l in lineas if l["traza"].get("edicion_humana")),
        "por_motivo": por_motivo,
        "por_atributo": por_atributo,
        "por_modalidad": {m: sum(1 for l in lineas if P.modalidad(l) == m)
                          for m in P.MODALIDADES},
        "por_hipotesis": {hid: sum(1 for l in lineas if any(h["id"] == hid for h in l.get("hipotesis_aplicadas") or []))
                          for hid in P.HIPOTESIS},
    }
