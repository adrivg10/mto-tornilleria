"""Reconocedores y tablas derivadas de la base de conocimiento (mto/datos/conocimiento/*.json).

Los valores de catalogo (nombres, materiales, acabados, calidades, normas) estan en datos; aqui solo se generan los
reconocedores y las consultas que usa el motor. Cada reconocimiento devuelve los ids de regla aplicados para la traza.
"""
from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple, Optional

from mto import datos as K
from mto.conocimiento import descriptores as _D

MASK = "\x00"


def fold(s: str) -> str:
    """Mayusculas sin acentos, MISMA longitud que la entrada (los spans siguen siendo validos)."""
    out = []
    for ch in s:
        if ch in "“”″":
            out.append('"')
        elif ch in "’′":
            out.append("'")
        elif ch == "×":
            out.append("X")
        else:
            d = unicodedata.normalize("NFD", ch)[0].upper()
            out.append(d if len(d) == 1 else ch)
    return "".join(out)


class Match(NamedTuple):
    start: int
    end: int
    valor: Optional[str]      # normalizado
    original: str             # forma canonica de lo escrito
    reglas: tuple
    extra: dict


_B0 = r"(?<![A-Z0-9])"
_B1 = r"(?![A-Z0-9])"

# ---------------------------------------------------------------- §3 nombre
NOMBRES = [(p, e["valor"]) for e in K.NOMBRES["entradas"] for p in e["patrones"]]
_NOMBRE_RE = re.compile(_B0 + "(?:" + "|".join(f"(?P<n{i}>{p})" for i, (p, _) in enumerate(NOMBRES)) + ")" + _B1)


def es_plural(nombre_raw: str) -> bool:
    """Nombre de elemento escrito en plural ('tuercas', 'NUTS'): ninguna forma singular de N01.01.a acaba en S."""
    return fold(nombre_raw).strip().endswith("S")


def find_nombres(t: str) -> list[Match]:
    out = []
    for m in _NOMBRE_RE.finditer(t):
        norm = NOMBRES[int(m.lastgroup[1:])][1]
        out.append(Match(m.start(), m.end(), norm, m.group(0), ("N01.01.a",), {}))
    return out


# ---------------------------------------------------------------- §8 norma
DIN_ISO = dict(K.NORMAS["equivalencias_din_iso"]["tabla"])
_NORMA_PREF = (r"DIN\s*EN\s*ISO|DIN\s*EN|DIN\s*ISO|EN\s*ISO|UNE\s*EN\s*ISO|UNE\s*EN|UNE|DIN|ISO|EN|"
               r"ASME|ANSI|ASTM|MSS\s*SP|BS")
_NORMA_RE = re.compile(
    _B0 + rf"(?P<pref>{_NORMA_PREF})\s*[-.]?\s*(?P<num>[A-Z]{{0,2}}\d+(?:\.\d+|/\d+|-\d+(?!\.\d))*M?)" + _B1
    + r"(?::\d{4})?(?P<suf>\s*(?:C-H|[ABC])(?![A-Z0-9\-]))?")


def normalizar_norma(pref: str, num: str, suf: str = "") -> tuple[str, str, tuple]:
    """-> (original canonico, normalizado, reglas). DIN sin equivalente se conserva tal cual."""
    pref = " ".join(pref.split())
    pref = re.sub(r"(DIN|EN|UNE)(?=EN|ISO)", r"\1 ", pref)
    pref = re.sub(r"(EN)(?=ISO)", r"\1 ", pref)
    if pref.replace(" ", "") == "MSSSP":
        return f"MSS SP-{num}", f"MSS SP-{num}", ("N02.02.a", "N02.01.a")
    suf = suf.strip()
    if pref != "DIN":
        suf = ""
    original = f"{pref} {num}" + (f" {suf}" if suf else "")
    if original in DIN_ISO:
        return original, DIN_ISO[original], ("N02.02.a", "N02.01.a:DIN->ISO")
    return original, original, ("N02.02.a", "N02.01.a")


def find_normas(t: str) -> list[Match]:
    out = []
    for m in _NORMA_RE.finditer(t):
        suf = m.group("suf") or ""
        end = m.end() if (m.group("pref") == "DIN" and suf) else m.end() - len(suf)
        original, norm, reglas = normalizar_norma(m.group("pref"), m.group("num"), suf)
        out.append(Match(m.start(), end, norm, original, reglas, {}))
    return out


# Base de conocimiento para autocompletar norma. Empieza VACIA; cada entrada
# exige evidencia normativa citada: {"nombre":..., "condiciones": {...}, "norma":..., "evidencia":...}
NORMA_KB: list[dict] = []


def normas_compatibles(nombre: str, attrs: dict) -> list[dict]:
    return [e for e in NORMA_KB if e["nombre"] == nombre
            and all(attrs.get(k) == v for k, v in e.get("condiciones", {}).items())]


# ---------------------------------------------------------------- §5 calidad
# Calidades conocidas (valor ORIGINAL -> entrada) y su familia, que fija material, deduccion y compatibilidades.
CALIDADES = {e["valor"]: e for e in K.CALIDADES["calidades"]}
FAMILIAS = K.CALIDADES["familias"]
# Tabla de equivalencias del cliente (reglas §5, G1-G14): solo las calidades con grupo.
GRUPOS = {v: e["grupo"] for v, e in CALIDADES.items() if e.get("grupo")}
GRUPO_EXTERNO = "GR"  # calidad marcada explicitamente y fuera de la tabla. Solo categoria.
# Calidades externas conocidas (sin grupo del cliente): se leen marcadas o escritas en el campo calidad.
GRADOS_ASTM = tuple(v for v, e in CALIDADES.items() if not e.get("grupo"))
# Clases que solo valen en tuercas: se deducen solo en esos tipos y, sueltas, solo con contexto de calidad.
CLASES_SOLO_TUERCA = tuple(v for v, e in CALIDADES.items()
                           if isinstance(FAMILIAS[e["familia"]].get("deduce_material"), dict)
                           and FAMILIAS[e["familia"]]["deduce_material"].get("tipos"))
_FORMATOS = K.CALIDADES["formatos_sin_marca"]
# Marcadores explicitos de calidad (GR, GRADE, CLASE...). PC (property class) solo ante un valor numerico: "PC" tambien
# es la unidad "piezas".
_MARCAS = "|".join(sorted(K.CALIDADES["marcas"], key=len, reverse=True))
_CAL_MARCADA_RE = re.compile(
    _B0 + rf"(?:(?P<marca>{_MARCAS})|(?P<pc>PC)(?=\s*[.:]?\s*\d))(?:\s*[.:]\s*|\s+|(?=\d))(?P<val>[A-Z0-9][A-Z0-9\-]*(?:\.\d+)?)" + _B1)
# Calidades reconocibles sin marca: las de la tabla con patron «sin_marca» y los formatos (p. ej. durezas HV).
_SIN_MARCA = [(v, e["sin_marca"]) for v, e in CALIDADES.items() if e.get("sin_marca")]
_CAL_CATALOGO_RE = re.compile(
    r"(?<![A-Z0-9.\-])(?:" + "|".join([f"(?P<c{i}>{p})" for i, (_, p) in enumerate(_SIN_MARCA)]
                                     + [f"(?P<f{i}>{f['patron']})" for i, f in enumerate(_FORMATOS)])
    + r")(?![A-Z0-9\-])(?!\.\d)")


def _valor_sin_marca(m: re.Match) -> str:
    grupo = m.lastgroup
    if grupo.startswith("c"):
        return _SIN_MARCA[int(grupo[1:])][0]
    f = _FORMATOS[int(grupo[1:])]
    return f["valor"].format(**{k: v for k, v in m.groupdict().items() if v is not None and not k[0] in "cf"})


def familia_calidad(calidad: Optional[str]) -> Optional[dict]:
    """Familia de una calidad: la de su entrada en la tabla o, si no esta, la de un formato (p. ej. una dureza HV)."""
    if not calidad:
        return None
    e = CALIDADES.get(calidad)
    if e is not None:
        return FAMILIAS[e["familia"]]
    for f in _FORMATOS:
        if re.fullmatch(f["patron_familia"], calidad):
            return FAMILIAS[f["familia"]]
    return None


CAL_TABLA, CAL_EXTERNA = "N03.02.a", "E01.02.b"


def grupo_calidad(calidad: Optional[str], externa: bool = False) -> Optional[str]:
    """N03.02.a/N03.02.b: grupo del valor original. `externa`: el valor se extrajo por su marca
    explicita y no por la tabla (E01.02.b) -> GR. Solo clasifica: ninguna validacion lo usa (V02.01.c)."""
    if calidad is None:
        return None
    return GRUPO_EXTERNO if externa else GRUPOS[calidad]


def _calidad(valor: str, marcada: bool, s: int, e: int, original: Optional[str] = None, externa: bool = False) -> Match:
    en_catalogo = not externa and valor in GRUPOS
    reglas = ("N03.01.a:" + GRUPOS[valor], CAL_TABLA) if en_catalogo else ("N03.01.a:marcada-fuera-de-lista", CAL_EXTERNA, "N03.02.b")
    return Match(s, e, valor, original or valor, reglas, {"marcada": marcada, "catalogo": en_catalogo})


CAL_AMBIGUA = "E01.02.d"              # GR / GR. + 2, 5 u 8 (grado SAE o clase): no se extrae
_GR_AMBIGUO = tuple(K.CALIDADES["gr_ambiguos"])


def _clasificar_marcada(marca: str, val: str) -> tuple[str, bool]:
    """-> (calidad original, externa). N03.01.c: el valor no se sustituye por un equivalente.
    'GRADE 5' / 'GRADO 8' son entradas de la tabla con su marca; cualquier otro valor marcado se guarda
    sin la marca ('GR B7' -> B7, 'CLASE 8.8' -> 8.8)."""
    con_marca = f"{marca} {val}"
    if con_marca in GRUPOS:
        return con_marca, False
    return val, val not in GRUPOS


def es_ambigua(m: Match) -> bool:
    """E01.02.d: el texto esta marcado como calidad pero su valor no se puede decidir."""
    return bool(m.extra.get("ambigua"))


def find_calidades(t: str) -> list[Match]:
    """Calidades de catalogo y valores marcados como calidad (GR B7). Nunca numeros sueltos.
    E01.02.d: 'GR' / 'GR.' seguido de 2, 5 u 8 tambien puede ser un grado SAE -> el tramo se reconoce
    (no es un fragmento desconocido) pero sale sin valor y marcado como ambiguo: quien lo consume no lo
    extrae (E01.02.c) y lo manda a revision. 'GR 2H', 'GR B7', 'GR H2', 'GRADE 5' no entran aqui."""
    out, ocupado = [], []
    for m in _CAL_MARCADA_RE.finditer(t):
        marca = m.group("marca") or m.group("pc")
        if marca == "GR" and m.group("val") in _GR_AMBIGUO:
            out.append(Match(m.start(), m.end(), None, m.group(0), (CAL_AMBIGUA,),
                             {"marcada": True, "catalogo": False, "ambigua": True}))
        else:
            val, externa = _clasificar_marcada(marca, m.group("val"))
            out.append(_calidad(val, True, m.start(), m.end(), m.group(0), externa))
        ocupado.append((m.start(), m.end()))
    for m in _CAL_CATALOGO_RE.finditer(t):
        if any(s <= m.start() < e for s, e in ocupado):
            continue
        out.append(_calidad(_valor_sin_marca(m), False, m.start(), m.end(), m.group(0)))
    return sorted(out, key=lambda x: (x.start, x.end))


def _clave_calidad(texto: str) -> str:
    return re.sub(r"[\s\-]", "", texto)


def calidad_de_campo(texto: str) -> Optional[Match]:
    """Calidad escrita por una persona en el campo calidad (el propio campo hace de marca). Vale el reconocimiento
    normal si cubre todo el texto; si no, una calidad de la tabla escrita sin espacios ni guiones o con otros
    ('A2 70', 'A470' -> A2-70; '2H' -> 2H). Texto libre que no esta en la tabla -> None."""
    ms = [m for m in find_calidades(texto) if m.start == 0 and m.end == len(texto)]
    if len(ms) == 1:
        return ms[0]
    clave = _clave_calidad(texto)
    for valor in CALIDADES:
        if _clave_calidad(valor) == clave:
            return _calidad(valor, True, 0, len(texto), texto, externa=valor not in GRUPOS)
    return None


def calidad_suelta(texto: str) -> Optional[Match]:
    """'8' / '10' solos solo valen como calidad cuando el contexto los marca (columna MATERIAL
    o clausula propia); N03.01.a: si no se sabe si esta marcado, no se extrae."""
    v = texto.strip()
    return _calidad(v, True, 0, len(texto)) if v in CLASES_SOLO_TUERCA else None


# ---------------------------------------------------------------- §6/§7 medida y longitud
_NUM = r"\d+(?:[.,]\d+)?"  # decimal con punto o coma (M20x1,5)
_FRAC = r"\d+\s*-\s*\d+/\d+|\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?"
_UNI = r"MM(?![A-Z])|\"|''|INCH(?:ES)?(?![A-Z])|IN(?![A-Z])|PULG(?:ADAS?)?(?![A-Z])"
_INCH = r"\"|''|INCH(?:ES)?(?![A-Z])|IN(?![A-Z])|PULG(?:ADAS?)?(?![A-Z])"
_METRICA_RE = re.compile(
    _B0 + rf"M\s?(?P<d>\d+(?:\.\d+)?)(?!\d)(?:\s*[X*]\s*(?P<a>{_NUM}))?(?:\s*[X*]\s*(?P<b>{_NUM}))?"
    rf"(?:\s*(?P<u>{_UNI}))?")
_PULGADA_RE = re.compile(
    rf"(?<![A-Z0-9./])(?P<d>{_FRAC})\s*(?:{_INCH})(?:\s*[X*]\s*(?P<l>{_FRAC})(?![/\d])(?:\s*(?P<u>{_UNI}))?)?")
_LONG_RE = re.compile(
    _B0 + rf"(?:LONGITUD|LENGTH|LARGO|LONG|LG|L)\s*[=:.]?\s*(?P<l>{_NUM})(?![/\d])(?:\s*(?P<u>{_UNI}))?")


def _unidad(u: Optional[str]) -> Optional[str]:
    if not u:
        return None
    return "mm" if u.startswith("MM") else '"'


# «1 1/8"»: entero y fraccion separados por espacio. Se lee como «1-1/8"» solo si el sistema autoriza HYP05 (E01.01.b).
FRACCION_ESPACIO_RE = re.compile(r"\d\s+\d+/\d")
FRACCION_ESPACIO_LONG_RE = re.compile(r"[X*]\s*\d+\s+\d+/\d")


def _frac(s: str) -> str:
    s = re.sub(r"\s*-\s*", "-", s.strip())
    return re.sub(r"\s+", "-", s).replace(",", ".")


# ---------------------------------------------------------------- paso de rosca (ISO 261)
# Paso grueso (serie gruesa, ISO 261 Tabla 1) por diametro nominal en mm, y pasos finos (serie fina,
# ISO 261 Tabla 2) para M8..M64. Usado por la validacion de equivalencias (la equivalencia DIN->ISO depende del paso) y para
# distinguir "M20x1,5" (paso) de "M20x40" (longitud) en find_medidas. Los pasos finos no listados se leen
# como longitud (limitacion conocida); los valores dudosos se omiten, no se suponen.
_M = K.MEDIDAS
PASO_GRUESO_ISO261 = {float(k): v for k, v in _M["paso_grueso"].items()}
PASO_FINO_ISO261 = {float(k): tuple(v) for k, v in _M["paso_fino"].items()}

# Separador de clausulas: ';' o una coma que no sea decimal (entre dos cifras: 'M20x1,5').
SEP_CLAUSULA_RE = re.compile(r";|(?<![0-9]),|,(?![0-9])")
# Unicos cuantificadores explicitos de conjunto ("todos", "all"; variante de genero "todas").
CUANTIFICADOR_CONJUNTO_RE = re.compile(r"(?<![A-Z0-9])(?:TODOS|TODAS|ALL)(?![A-Z0-9])")


def paso_grueso(d: float) -> Optional[float]:
    return PASO_GRUESO_ISO261.get(d)


def es_paso_iso261(d: float, p: float) -> bool:
    """Paso ISO 261 valido para el diametro d (grueso o fino)."""
    return p == PASO_GRUESO_ISO261.get(d) or p in PASO_FINO_ISO261.get(d, ())


def find_medidas(t: str) -> list[Match]:
    """valor = medida ('M20', '7/8\"') o None si solo hay longitud; extra: sistema, long, unidad.
    'M20x1,5' con un solo valor tras la x: si es paso ISO 261 para M20 es la medida 'M20x1.5' (sin
    longitud); si no, es longitud (LON_*)."""
    out = []
    for m in _METRICA_RE.finditer(t):
        d, a, b = m.group("d"), m.group("a"), m.group("b")
        pitch = bool(a) and es_paso_iso261(float(d), float(a.replace(",", ".")))
        if pitch and b:  # M20x1.5x90: paso valido y despues longitud (el espacio antes de la 2a x no importa)
            med = f"M{d}x{a.replace(',', '.')}"
            u = _unidad(m.group("u"))
            end = m.end()
            out.append(Match(m.start(), end, med, med, ("E01.01",),
                             {"sistema": "M", "long": b.replace(",", "."), "unidad": u}))
            continue
        if pitch:  # M20x1,5: paso ISO 261 sin longitud
            med = f"M{d}x{fmt_num(a.replace(',', '.'))}"
            out.append(Match(m.start(), m.end(), med, med, ("E01.01",), {"sistema": "M", "long": None, "unidad": None}))
            continue
        # Sin paso valido: el primer valor es la longitud. Un segundo valor ('M12x40x27', 'M12x40 X27') no
        # es parte de la medida: queda fuera del token y lo resuelve el manejo normal de fragmentos (sin
        # valor silencioso). Sin segundo valor, la unidad es la de la longitud.
        if b:
            med, lon, u, end = f"M{d}", a, None, m.end("a")
        else:
            med, lon = f"M{d}", a
            u = _unidad(m.group("u")) if lon else None
            end = m.end() if (lon and m.group("u")) else (m.end("a") if a else m.end("d"))
        out.append(Match(m.start(), end, med, med, ("E01.01",),
                         {"sistema": "M", "long": lon.replace(",", ".") if lon else None, "unidad": u}))
    for m in _PULGADA_RE.finditer(t):
        med = _frac(m.group("d")) + '"'
        lon = m.group("l")
        reglas = ("E01.01", "E01.01.b") if FRACCION_ESPACIO_RE.search(m.group("d")) else ("E01.01",)
        out.append(Match(m.start(), m.end(), med, med, reglas,
                         {"sistema": "IN", "long": _frac(lon) if lon else None, "unidad": _unidad(m.group("u"))}))
    out.sort()
    libres = "".join(MASK if any(x.start <= i < x.end for x in out) else c for i, c in enumerate(t))
    for m in _LONG_RE.finditer(libres):
        out.append(Match(m.start(), m.end(), None, "", ("V01.01.a",),
                         {"sistema": None, "long": m.group("l").replace(",", "."), "unidad": _unidad(m.group("u"))}))
    return sorted(out)


UMBRAL_PULGADAS_MM = float(_M["umbral_pulgadas_mm"])  # sin unidad y mayor que esto en pulgadas: mm (I01.04.b)


def fmt_num(x: str) -> str:
    try:
        f = float(x)
    except ValueError:
        return x
    return str(int(f)) if f == int(f) else str(f)


# ---------------------------------------------------------------- §9 acabado
_ADO = r"AD[OA]S?"   # terminacion de genero y numero de los participios (presentacion en el catalogo)
ACABADOS = [(p, e["valor"]) for e in K.ACABADOS["entradas"] for p in e["patrones"]]
_ACABADO_RE = re.compile(_B0 + "(?:" + "|".join(f"(?P<a{i}>{p})" for i, (p, _) in enumerate(ACABADOS)) + ")" + _B1)


def find_acabados(t: str) -> list[Match]:
    return [Match(m.start(), m.end(), ACABADOS[int(m.lastgroup[1:])][1], m.group(0), ("N01.03",), {})
            for m in _ACABADO_RE.finditer(t)]


# ---------------------------------------------------------------- §4 material + inferencia de material
REGLA_MATERIAL_ESCRITO = "N01.02.a"
MATERIALES = [(p, e["valor"], REGLA_MATERIAL_ESCRITO) for e in K.MATERIALES["entradas"] for p in e["patrones"]]
_MATERIAL_RE = re.compile(_B0 + "(?:" + "|".join(f"(?P<m{i}>{p})" for i, (p, _, _) in enumerate(MATERIALES)) + ")" + _B1)
REGLAS_MATERIAL_EXPLICITO = (REGLA_MATERIAL_ESCRITO,)


def find_materiales(t: str) -> list[Match]:
    out = []
    for m in _MATERIAL_RE.finditer(t):
        _, norm, regla = MATERIALES[int(m.lastgroup[1:])]
        out.append(Match(m.start(), m.end(), norm, m.group(0), (regla,), {}))
    return out


# ---------------------------------------------------------------- deduccion del material
# La deduccion usa la calidad ORIGINAL, nunca el grupo. I01.02.b: por la calidad (segun su familia, a veces solo en
# un tipo de componente o con una norma concreta); I01.02.c: por la norma, que fija el material por si sola.
REGLA_MATERIAL_POR_CALIDAD, REGLA_MATERIAL_POR_NORMA = "I01.02.b", "I01.02.c"
NORMAS = K.NORMAS["normas"]
_MATERIAL_POR_NORMA = {n: (e["material"], REGLA_MATERIAL_POR_NORMA) for n, e in NORMAS.items() if e.get("material")}


def _deduccion(calidad: Optional[str]) -> tuple[Optional[str], object]:
    """-> (material, condicion de deduccion) de una calidad de la tabla. La condicion de la entrada manda sobre la de
    su familia: 'siempre', {'tipos': [...]}, {'norma': ...} o None (no se deduce)."""
    e = CALIDADES.get(calidad or "")
    if e is None:
        return None, None
    fam = FAMILIAS[e["familia"]]
    return fam.get("material"), (e["deduce_material"] if "deduce_material" in e else fam.get("deduce_material"))


def material_por_calidad(nombre: Optional[str], calidad: Optional[str]) -> Optional[tuple[str, str]]:
    """Material que implica la calidad real por si sola (sin mirar la norma)."""
    material, cond = _deduccion(calidad)
    if material is None or cond is None:
        return None
    if cond == "siempre" or (isinstance(cond, dict) and nombre in cond.get("tipos", ())):
        return material, REGLA_MATERIAL_POR_CALIDAD
    return None


def material_por_norma(norma: Optional[str]) -> Optional[tuple[str, str]]:
    """Material que implica la norma por sí sola, sin calidad (I01.02.c)."""
    return _MATERIAL_POR_NORMA.get(norma or "")


def material_sin_calidad(bloqueos, norma: Optional[str]) -> Optional[tuple[str, str]]:
    """I01.06: con la calidad incoherente no se deduce nada de ella, pero el material que fija la propia norma
    (ASTM F436 -> AC) no depende de la calidad y se mantiene, salvo que sea la norma la que choca con el material."""
    return None if "INC_MATERIAL_NORMA" in bloqueos else material_por_norma(norma)


def derivar_material(nombre: Optional[str], calidad: Optional[str], norma: Optional[str]) -> Optional[tuple[str, str]]:
    """I01.02.b / I01.02.c: solo deducciones univocas; en otro caso None (-> FALTA_DATO_MTO:material)."""
    por_calidad = material_por_calidad(nombre, calidad)
    if por_calidad:
        return por_calidad
    material, cond = _deduccion(calidad)
    if material and isinstance(cond, dict) and cond.get("norma") == norma:
        return material, REGLA_MATERIAL_POR_CALIDAD
    return material_por_norma(norma)


# ---------------------------------------------------------------- coherencias (derivadas de las familias)
ISO_7089_DUREZAS = tuple(NORMAS["ISO 7089"]["calidades_admitidas"])
_INCIDENCIA_POR_TIPO = K.CALIDADES["incidencia_por_tipo"]


def incompatibilidad_tipo(nombre: Optional[str], calidad: Optional[str]) -> Optional[tuple[str, str, str]]:
    """V02.02.a: (codigo, detalle, evidencia) si la calidad no corresponde a ese tipo de componente."""
    fam = familia_calidad(calidad)
    inc = (fam or {}).get("incompatible_con", {}).get(nombre or "")
    if inc is None:
        return None
    plantilla = _INCIDENCIA_POR_TIPO[nombre]
    return plantilla["codigo"], plantilla["detalle"].format(nombre=nombre, calidad=calidad, motivo=inc["motivo"]), inc["evidencia"]


# Tablas derivadas para los catalogos: calidades incompatibles por tipo de componente, y por material escrito.
CLASES_TORNILLO = tuple(v for v, e in CALIDADES.items() if "TUERCA" in FAMILIAS[e["familia"]].get("incompatible_con", {}))
CALIDADES_NO_ARANDELA = {v: FAMILIAS[e["familia"]]["incompatible_con"]["ARANDELA"]["motivo"] for v, e in CALIDADES.items()
                         if "ARANDELA" in FAMILIAS[e["familia"]].get("incompatible_con", {})}
_MATERIALES_DE_FAMILIA = list(dict.fromkeys(f["material"] for f in FAMILIAS.values() if f.get("material")))
# Material escrito -> {calidad incompatible: fuente}: una calidad cuya familia fija otro material.
INCOMPATIBLE_MATERIAL_CALIDAD = {
    m: {v: FAMILIAS[e["familia"]]["cita_material"] for v, e in CALIDADES.items()
        if FAMILIAS[e["familia"]].get("material") not in (None, m)}
    for m in _MATERIALES_DE_FAMILIA}
NORMA_TIPO = {n: (tuple(e["tipos"]), e["cita"]) for n, e in NORMAS.items()}  # norma -> (tipos compatibles, cita)

# ---------------------------------------------------------------- vocabulario sin atributo
# §3: el catalogo no distingue subtipos -> descriptores de forma se ignoran.
DESCRIPTORES = {
    "HEX", "HEXAGONAL", "HEXAGON", "HEAD", "CABEZA", "ALLEN", "CILINDRICO", "CILINDRICA", "CYLINDRICAL",
    "SOCKET", "CAP", "PLANA", "PLANO", "FLAT", "PLAIN", "AUTOBLOCANTE", "SELF-LOCKING", "LOCK", "LOCKING",
    "HEAVY", "CONJUNTO", "SET", "KIT", "ASSEMBLY", "LG", "LONG", "LENGTH", "LARGO", "LONGITUD", "DE",
    "AVELLANADO", "AVELLANADA", "COUNTERSUNK", "ROSCA", "THREAD", "TOTAL", "PARCIAL", "FULL", "COMPLETA",
    "MM", *_D.PALABRAS_SUELTAS,
}
CONECTOR = (r"(?:(?<![A-Z0-9])(?:C/W|WITH|CON|AND|Y|E|INCL(?:UDING)?|PLUS)(?![A-Z0-9])"
            r"|(?<![A-Z0-9])[WC]/|[,;+&])")
_CONECTORES = {"C/W", "WITH", "CON", "AND", "Y", "E", "INCL", "INCLUDING", "PLUS", "W/", "C/", "W", "C"}
# Las frases de descriptor (HEXAGONO INTERIOR, PARTIAL THREAD...) preceden al nombre como cualquier descriptor.
_DESC_ALT = "|".join(_D.FRASES_PREFIJO + tuple(sorted(DESCRIPTORES, key=len, reverse=True)))
PREFIJO_ELEMENTO_RE = re.compile(
    rf"(?P<conn>(?:{CONECTOR}\s*)+)?(?P<mult>\d{{1,2}}(?![A-Z0-9./\"]))?\s*(?:(?:{_DESC_ALT})\.?\s+)*$")


class Scan(NamedTuple):
    norma: list
    medida: list
    calidad: list
    acabado: list
    material: list
    resto: list  # [(start, end, token)] fragmentos no reconocidos


def scan(texto: str, enmascarar: tuple = ()) -> Scan:
    """Reconoce todos los atributos de un texto (ya en fold). Los spans son relativos al texto."""
    buf = list(texto)

    def tapa(s, e):
        for i in range(s, e):
            buf[i] = MASK

    for s, e in enmascarar:
        tapa(s, e)
    grupos = []
    for finder in (find_normas, find_medidas, find_calidades, find_acabados, find_materiales):
        ms = finder("".join(buf))
        for m in ms:
            tapa(m.start, m.end)
        grupos.append(ms)
    # Una frase de descriptor reconocida es evidencia, no un fragmento sin reconocer. Sus
    # palabras (INTERIOR, SELF, PARTIAL) solo se ignoran dentro de la frase.
    libre = "".join(buf)
    for d in _D.reconocer(libre):
        tapa(d.start, d.end)
    resto = []
    for m in re.finditer(r"[A-Z0-9][A-Z0-9./\"'\-=]*", "".join(buf)):
        tok = m.group(0).rstrip(".,")
        if tok and tok not in DESCRIPTORES and tok not in _CONECTORES:
            resto.append((m.start(), m.start() + len(tok), tok))
    return Scan(*grupos, resto)


def clausula_modificadora(clausula: str, elemento_tiene_norma: bool) -> bool:
    """True si la clausula (entre comas, en fold) solo contiene calidad/acabado/material: es
    candidata a modificador de final de frase. Un grado marcado (GR 2H) tras la
    norma de su elemento forma designacion norma+grado y NO es modificador de set."""
    if calidad_suelta(clausula):
        return True
    if find_nombres(clausula):
        return False
    sc = scan(clausula)
    if sc.norma or sc.medida or sc.resto:
        return False
    if elemento_tiene_norma and any(c.extra["marcada"] and not c.extra["catalogo"] for c in sc.calidad):
        return False
    return bool(sc.calidad or sc.acabado or sc.material)
