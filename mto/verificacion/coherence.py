"""Matriz extensible de coherencias. Detecta, no corrige."""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Callable, NamedTuple, Optional

from mto.conocimiento import descriptores as D
from mto.conocimiento import tables as T
from mto.model import PRINCIPALES


class Hallazgo(NamedTuple):
    codigo: str
    detalle: str
    evidencia: str


REGISTRO: list[Callable] = []


def regla(fn):
    REGISTRO.append(fn)
    return fn


@regla
def inc_calidad_tipo(el):
    """V02.02.a: la calidad no corresponde al tipo de componente (clase de tornillo en una tuerca, clase de tuerca o
    dureza HV en un tornillo, grado de esparrago en una arandela...). Lo decide la familia de la calidad en la base de
    conocimiento; el codigo de incidencia depende del tipo de componente."""
    inc = T.incompatibilidad_tipo(el.nombre, el.valor("calidad"))
    if inc:
        yield Hallazgo(*inc)


@regla
def inc_material_norma(el):
    """V02.02.b: la norma implica un material (p. ej. ASTM F436 -> AC) distinto del que dan la calidad real o el
    material escrito. No se elige ninguno: se señala, y el material no se deduce (I01.06)."""
    por_norma = T.material_por_norma(el.valor("norma"))
    if not por_norma:
        return
    m = el.attrs.get("material")
    otros = []
    if m is not None and set(m.reglas) & set(T.REGLAS_MATERIAL_EXPLICITO):
        otros.append((f"material escrito {m.normalizado}", m.normalizado))
    por_calidad = T.material_por_calidad(el.nombre, el.valor("calidad"))
    if por_calidad:
        otros.append((f"calidad {el.valor('calidad')} -> {por_calidad[0]}", por_calidad[0]))
    for texto, mat in otros:
        if mat != por_norma[0]:
            yield Hallazgo("INC_MATERIAL_NORMA", f"{el.valor('norma')} -> {por_norma[0]} frente a {texto}",
                           f"{el.valor('norma')}: material {por_norma[0]} (I01.02.c)")
            return


@regla
def inc_material_calidad(el):
    m = el.attrs.get("material")
    if m is None or not set(m.reglas) & set(T.REGLAS_MATERIAL_EXPLICITO):
        return
    cita = T.INCOMPATIBLE_MATERIAL_CALIDAD.get(m.normalizado, {}).get(el.valor("calidad"))  # valor original
    if cita:
        yield Hallazgo("INC_MATERIAL_CALIDAD", f"material explicito {m.normalizado} incompatible con calidad {el.valor('calidad')}", cita)


@regla
def inc_norma_paso(el):
    """V02.04: una norma de paso grueso (ISO 4014/4017/4032) con una medida de paso fino escrita. Si la norma llego por
    la tabla DIN -> ISO, lo señala ya la validacion de la equivalencia (INC_EQUIV_PASO)."""
    from mto.conocimiento import equivalencias as EQ
    norma = el.valor("norma")
    fina = EQ.NORMAS_PASO_GRUESO.get(norma or "")
    med = medida_nominal(el.valor("medida"))
    if fina is None or med is None or med[0] != "M" or med[2] is None or _norma_introducida(el):
        return
    grueso = T.paso_grueso(float(med[1]))
    if grueso is not None and med[2] != Fraction(str(grueso)):
        yield Hallazgo("INC_NORMA_PASO", f"{norma} es de paso grueso y la medida {el.valor('medida')} es de paso fino ({fina})",
                       EQ.CITA_PASO_GRUESO)


def _norma_introducida(el) -> bool:
    n = el.attrs.get("norma")
    return n is not None and n.original is not None and n.original != n.normalizado


@regla
def inc_dureza_iso_7089(el):
    n, c = el.attrs.get("norma"), el.valor("calidad") or ""
    if n and n.normalizado == "ISO 7089" and c.endswith("HV") and c not in T.ISO_7089_DUREZAS:
        origen = "introducida por la normalizacion" if _norma_introducida(el) else "ya presente en el MTO"
        yield Hallazgo("INC_DUREZA_ISO_7089", f"{n.original} con {c} -> ISO 7089 ({origen})",
                       "ISO 7089 solo define 200HV y 300HV")


# Validacion NOMBRE <-> NORMA en dos momentos. Solo bloquea con incompatibilidad demostrada
# (la norma esta en la base de conocimiento y el nombre no esta entre sus tipos).
ORIGINAL, NORMALIZADA = "ORIGINAL", "NORMALIZADA"
_CODIGO_NOM = {ORIGINAL: "INC_NOMBRE_NORMA_ORIGINAL", NORMALIZADA: "INC_NOMBRE_NORMA_NORMALIZADA"}


def _comprobaciones(norma) -> list[tuple[str, str, Optional[tuple]]]:
    """-> [(momento, clave, entrada KB | None)]. Solo normas escritas en el MTO (con original).
    La normalizada se comprueba solo si difiere de la original."""
    if norma is None or norma.original is None:
        return []
    out = [(ORIGINAL, norma.original, T.NORMA_TIPO.get(norma.original))]
    if norma.normalizado != norma.original:
        out.append((NORMALIZADA, norma.normalizado, T.NORMA_TIPO.get(norma.normalizado)))
    return out


def _incompatibilidad(el, momento: str):
    """-> (clave, entrada KB) si el momento dado demuestra incompatibilidad; None si no."""
    if el.nombre is None:
        return None
    for mom, clave, tipo in _comprobaciones(el.attrs.get("norma")):
        if mom == momento and tipo is not None and el.nombre not in tipo[0]:
            return clave, tipo
    return None


@regla
def inc_nombre_norma_original(el):
    h = _incompatibilidad(el, ORIGINAL)
    if h:
        clave, tipo = h
        yield Hallazgo(_CODIGO_NOM[ORIGINAL], f"{clave} es de {'/'.join(tipo[0])}, descrito como {el.nombre}", tipo[1])


@regla
def inc_nombre_norma_normalizada(el):
    # La incoherencia normalizada es la que introduce la tabla de equivalencias. Si la original ya
    # es incompatible, el motivo ya lo emite INC_NOMBRE_NORMA_ORIGINAL y no se duplica.
    if _incompatibilidad(el, ORIGINAL):
        return
    h = _incompatibilidad(el, NORMALIZADA)
    if h:
        clave, tipo = h
        yield Hallazgo(_CODIGO_NOM[NORMALIZADA], f"{clave} es de {'/'.join(tipo[0])}, descrito como {el.nombre}", tipo[1])


def reglas_nombre_norma(el) -> list[str]:
    """Trazas de la validacion nombre <-> norma (no son motivos ni avisos): V02.03.a compatible, V02.03.b + P01.01.a incompatible
    (valores intactos), V02.03.c norma sin conocimiento suficiente."""
    out: list[str] = []
    for momento, _clave, tipo in _comprobaciones(el.attrs.get("norma")):
        if tipo is None:
            if momento == ORIGINAL and "V02.03.c" not in out:
                out.append("V02.03.c")
            continue
        if el.nombre is None:
            continue
        if el.nombre in tipo[0]:
            out.append("V02.03.a")
        else:
            out += ["V02.03.b", "P01.01.a"]
    return list(dict.fromkeys(out))


class NombreAusente(NamedTuple):
    """Resultado de I01.01.a/04 cuando el elemento no trae nombre."""
    nombre: Optional[str]          # unico tipo que todas las entradas conocidas admiten
    clave: Optional[str]           # norma citada para la inferencia
    cita: Optional[str]
    candidatos: tuple = ()         # tipos admitidos (sin desambiguar)
    conocida: bool = False         # hay alguna entrada KB para la norma


def nombre_ausente(norma) -> NombreAusente:
    comp = [(clave, tipo) for _m, clave, tipo in _comprobaciones(norma) if tipo is not None]
    if not comp:
        return NombreAusente(None, None, None)
    conjuntos = {tuple(t[0]) for _c, t in comp}
    clave, tipo = comp[0]
    if len(conjuntos) == 1 and len(next(iter(conjuntos))) == 1:
        return NombreAusente(tipo[0][0], clave, tipo[1], conocida=True)
    cands = tuple(dict.fromkeys(n for cs in conjuntos for n in cs))
    return NombreAusente(None, clave, tipo[1], candidatos=cands, conocida=True)


@regla
def inc_descripcion_columna(el):
    """E04.01: el.conflictos solo trae comparaciones con el componente al que se asigna la columna."""
    for c in el.conflictos:
        yield Hallazgo("INC_DESCRIPCION_COLUMNA", c,
                       "E04.01: la descripcion y la columna del MTO dan valores distintos para el mismo componente")


def descriptores(el) -> list:
    """E01.04 / V02.04: descriptores del segmento del elemento contrastados con la norma escrita."""
    return D.verificar(T.fold(el.seg.texto), el.attrs.get("norma"))


@regla
def inc_descriptor_norma(el):
    """V02.04.a: la norma define una geometria incompatible con el descriptor. Ningun valor se corrige."""
    for v in D.incompatibles(descriptores(el)):
        yield Hallazgo(D.CODIGO, v.detalle, v.cita)


# Validacion de coherencia de la calidad a la que pertenece cada comprobacion.
CAL_VAL = {"INC_ARANDELA_CALIDAD": "V02.02.a", "INC_MATERIAL_NORMA": "V02.02.b", "INC_TUERCA_CLASE_TORNILLO": "V02.02.a", "INC_TORNILLO_CLASE_TUERCA": "V02.02.a", "INC_MATERIAL_CALIDAD": "V02.02.b", "INC_DUREZA_ISO_7089": "V02.02.c",
           "INC_EQUIV_DUREZA": "V03.01.f"}


def check(el, equivalencia: bool = False) -> list[Hallazgo]:
    """equivalencia=True: la dureza ISO 7089 introducida por normalizacion la emite la validacion de equivalencias (incompatibilidad), no INC_DUREZA_ISO_7089.
    INC_DUREZA_ISO_7089 se mantiene cuando el MTO ya decia ISO 7089."""
    out = [h for fn in REGISTRO for h in (fn(el) or ())]
    if equivalencia:
        out = [h for h in out if not (h.codigo == "INC_DUREZA_ISO_7089" and _norma_introducida(el))]
    return out


# Hallazgos que afectan a la calidad de la que se derivaria el material (I01.02.b / I01.02.c).
CODIGOS_CALIDAD_INCOHERENTE = ("INC_ARANDELA_CALIDAD", "INC_MATERIAL_NORMA", "INC_TUERCA_CLASE_TORNILLO", "INC_TORNILLO_CLASE_TUERCA", "INC_MATERIAL_CALIDAD", "INC_DUREZA_ISO_7089")


def calidad_incoherente(el, equivalencia: bool = False, conflictos=None) -> list[str]:
    """I01.06: codigos de los hallazgos que involucran la calidad de un elemento, mas
    INC_DESCRIPCION_COLUMNA si un conflicto descripcion-columna es sobre la calidad. Vacio -> se puede inferir.
    `conflictos`: textos de conflicto a usar en lugar de el.conflictos (re-verificacion)."""
    codigos = [h.codigo for h in check(el, equivalencia=equivalencia) if h.codigo in CODIGOS_CALIDAD_INCOHERENTE]
    cs = el.conflictos if conflictos is None else conflictos
    if any(c.startswith("calidad:") for c in cs):
        codigos.append("INC_DESCRIPCION_COLUMNA")
    return list(dict.fromkeys(codigos))


def detalle_material_no_inferido(codigos: list[str]) -> str:
    return f"I01.06: no se infiere de una calidad incoherente ({'/'.join(codigos)})"


# V02.05: coherencia de la medida nominal entre los componentes de una misma fila del MTO.
INC_SET_MEDIDA = "INC_SET_MEDIDA"
REGLAS_SET = ("V02.05.a", "V02.05.b")
_METRICA_RE = re.compile(r"^M(?P<d>\d+(?:\.\d+)?)(?:x(?P<p>\d+(?:\.\d+)?))?$")
_PULGADAS_RE = re.compile(r'^(?:(?P<e>\d+)(?:[- ](?P<n>\d+)/(?P<d>\d+))?|(?P<n2>\d+)/(?P<d2>\d+))"$')


def medida_nominal(medida: Optional[str]) -> Optional[tuple]:
    """-> (sistema 'M' | 'IN', diametro, paso escrito o None). None si falta o no se sabe leer
    (no verificado: nunca se adivina). Formas normalizadas: 'M20', 'M20x1.5', '7/8"', '1"', '1-1/8"'."""
    t = (medida or "").strip()
    m = _METRICA_RE.match(t)
    if m:
        return "M", Fraction(m.group("d")), (Fraction(m.group("p")) if m.group("p") else None)
    m = _PULGADAS_RE.match(t)
    if not m:
        return None
    num, den = m.group("n") or m.group("n2"), m.group("d") or m.group("d2")
    if den is not None and int(den) == 0:
        return None
    return "IN", int(m.group("e") or 0) + (Fraction(int(num), int(den)) if num else 0), None


def _paso(m: tuple) -> Optional[Fraction]:
    """Paso de una medida metrica: el escrito o, si no se escribe, el grueso de ISO 261 («M12» es M12x1.75)."""
    if m[2] is not None or m[0] != "M":
        return m[2]
    g = T.paso_grueso(float(m[1]))
    return Fraction(str(g)) if g is not None else None


def _causa_medida(a: tuple, b: tuple) -> Optional[str]:
    if a[0] != b[0]:
        return "sistemas distintos (metrico / pulgadas)"
    if a[1] != b[1]:
        return "diametro distinto"
    pa, pb = _paso(a), _paso(b)
    if pa is not None and pb is not None and pa != pb:
        return "paso distinto"
    return None


def _pares_discrepantes(componentes: list) -> list[tuple[int, int, Hallazgo]]:
    """V02.05.b: todos los pares de componentes de UNA fila cuyas medidas son legibles y
    difieren -> [(i, j, hallazgo)]. Orden y detalle canonicos por contenido (principal primero, luego nombre y
    medida), para que cada linea del set lleve el mismo texto de motivo. Detecta, no corrige."""
    leidas = [medida_nominal(m) if nombre is not None else None for nombre, m in componentes]

    def clave(i: int) -> tuple:   # orden canonico por contenido, no por posicion: el texto del motivo no depende de
        nombre, medida = componentes[i]   # quien llama (quien llama pone primero la linea editada, y el texto se reconoce)
        return (0 if nombre in PRINCIPALES else 1, nombre, str(medida))

    out: list[tuple[int, int, Hallazgo]] = []
    for i in range(len(componentes)):
        for j in range(i + 1, len(componentes)):
            if leidas[i] is None or leidas[j] is None:
                continue   # sin medida o ilegible en alguno: ese par no se verifica
            a, b = sorted((i, j), key=clave)
            causa = _causa_medida(leidas[a], leidas[b])
            if causa:
                (na, ma), (nb, mb) = componentes[a], componentes[b]
                out.append((a, b, Hallazgo(INC_SET_MEDIDA, f"{na} {ma} frente a {nb} {mb}: {causa}",
                                           "V02.05.b: los componentes del set llevan la misma medida nominal")))
    out.sort(key=lambda p: (clave(p[0]), clave(p[1])))
    return out


def _rompen(componentes: list, pares: list) -> list[int]:
    """Indices de los componentes que rompen la coherencia (solo para el marcador de la UI, H01.02).
    Con un unico principal legible: los que difieren de el. Si no: los que difieren de la medida
    nominal mas frecuente del set; si hay empate, todos los que intervienen en algun par discrepante."""
    leidas = [medida_nominal(m) if nombre is not None else None for nombre, m in componentes]
    principales = [i for i, (nombre, _m) in enumerate(componentes) if nombre in PRINCIPALES]
    if len(principales) == 1 and leidas[principales[0]] is not None:
        ref = leidas[principales[0]]
        return [i for i, k in enumerate(leidas) if i != principales[0] and k is not None and _causa_medida(ref, k)]
    if not pares:
        return []
    frecuencia: dict = {}
    for k in leidas:
        if k is not None:
            frecuencia[k] = frecuencia.get(k, 0) + 1
    mas = max(frecuencia.values())
    tops = [k for k, v in frecuencia.items() if v == mas]
    if len(tops) == 1:
        return [i for i, k in enumerate(leidas) if k is not None and _causa_medida(tops[0], k)]
    return sorted({i for a, b, _h in pares for i in (a, b)})


def discrepancias_set(componentes: list) -> list[tuple[int, Hallazgo]]:
    """V02.05.b sobre los componentes de UNA fila: [(nombre, medida)] -> [(indice, hallazgo)] para cada
    componente que rompe la coherencia (`indice` = su posicion en `componentes`; el hallazgo es el primer par
    discrepante en que interviene). Ver _rompen. Detecta, no corrige."""
    pares = _pares_discrepantes(componentes)
    out: list[tuple[int, Hallazgo]] = []
    for i in _rompen(componentes, pares):
        h = next((h for a, b, h in pares if i in (a, b)), None)
        if h is not None:
            out.append((i, h))
    return out


def check_set(componentes: list) -> list[Hallazgo]:
    """Hallazgos de alcance SET (V02.05.a) de una fila, sin repetidos: quien llama los aplica a todos
    los componentes de la fila. Que componentes los causan: discrepancias_set."""
    return list(dict.fromkeys(h for _a, _b, h in _pares_discrepantes(componentes)))


# S01.02: la fila con dos o mas principales se divide en subsets (extract.composicion); solo si
# la composicion es ambigua van todos sus componentes a revision con FALTA_DATO_MTO:set (alcance SET).
FALTA_SET = "set"
DETALLE_COMPOSICION_AMBIGUA = "varios principales: composición ambigua"


def varios_principales(nombres: list) -> bool:
    """S01.02: True si dos o mas componentes de UNA fila son principales (tornillo, esparrago o varilla)."""
    return sum(1 for nombre in nombres if nombre in PRINCIPALES) >= 2


def check_subsets(componentes: list) -> list[list[Hallazgo]]:
    """V02.05.b dentro de cada subset (S01.02): [(nombre, medida, subset)] de UNA fila -> por componente,
    los hallazgos de alcance SET de SU subset (check_set sobre sus componentes). Nunca se compara entre subsets."""
    por_subset: dict = {}
    for nombre, medida, k in componentes:
        por_subset.setdefault(k, []).append((nombre, medida))
    hallazgos = {k: check_set(comps) for k, comps in por_subset.items()}
    return [hallazgos[k] for _n, _m, k in componentes]
