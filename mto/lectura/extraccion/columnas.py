"""Columnas MATERIAL y MEDIDA del MTO (E02/E03/E04): a que componente se aplican, comparacion con la descripcion y
calidad del final de la frase de un set."""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from mto.reglas import politicas as P
from mto.conocimiento import tables as T
from mto.model import (ACABADO_ALCANCE_AMBIGUO, ACABADO_EXPLICITO, AttrTrace, FALTA, INCERTIDUMBRE, PRINCIPALES,
                       SegmentationResult, SourceRow, motivo)
from mto.lectura.extraccion.alcance import E03_02_A_FLAG, E03_03_FLAG, E05_02, E05_02_FLAG
from mto.lectura.extraccion.elemento import Elem, _distintos, _traza, _validas, _valor_ambiguo
from mto.lectura.extraccion.lectura import _scan_modificadores


class _Grupo(NamedTuple):
    """Un grupo de atributos de una columna (E03.02.c: los grupos se separan con '/')."""
    texto: str        # literal del grupo en la columna
    sc: T.Scan
    calidades: list   # incluye las de valor ambiguo (E01.02.d)

    def tiene_atributos(self) -> bool:
        return bool(self.sc.norma or self.calidades or self.sc.material)


def _leer_columna(col: str) -> tuple[list, list]:
    """E02.01.a: lo que trae una columna se identifica por su contenido, no por su nombre.
    -> (medidas, grupos): las medidas/longitudes de todo el texto y, del resto, un _Grupo por tramo
    separado con '/' (la barra de una fraccion de pulgada no separa: la medida se retira antes)."""
    t = T.fold(col)
    medidas = T.scan(t).medida
    buf = list(t)
    for m in medidas:
        buf[m.start:m.end] = " " * (m.end - m.start)
    grupos, astm, ini = [], False, 0
    for parte in "".join(buf).split("/"):
        literal = col[ini:ini + len(parte)].strip()
        ini += len(parte) + 1
        if not parte.strip():
            continue
        if astm and re.match(r"\s*[AF]\d{3,4}M?(?![A-Z0-9])", parte) and "ASTM" not in parte:
            parte = "ASTM " + parte.strip()   # 'ASTM A193 GR B7/A194 GR 2H': el prefijo se arrastra
        astm = astm or "ASTM" in parte
        grupos.append(_Grupo(literal, *_scan_modificadores(parte)))
    return medidas, grupos


def _calidad_final_en_set(els: list, principal: Optional[int], row: SourceRow, sr: SegmentationResult) -> None:
    """E05.02. En una fila de varios componentes, una calidad escrita al final de la frase
    ('..., 8.8, zinc plated') tiene alcance ambiguo: no se extrae en ningun componente que no traiga la
    suya, y esos componentes van a revision con FALTA_DATO_MTO:calidad (alcance ambiguo en set). Al no
    extraerse, tampoco infiere material (V02.01.c). El componente que trae su propia calidad pegada
    la conserva (no es la ambigua), pero tambien va a revision.
    El principal cuya calidad viene de la columna (E03.02.a) no depende del final
    de la frase. Si el final dice lo mismo, coincide y no hay motivo. Si dice otra cosa, las reglas no fijan el
    resultado: no se elige (I01.05.d) -> sin calidad e INCERTIDUMBRE_SISTEMA:calidad.
    Un final de valor ambiguo (E01.02.d, ', GR 5') no llega a ser una calidad: INCERTIDUMBRE_SISTEMA:calidad.
    En una fila de un solo componente no hay ambiguedad de alcance: no se llama aqui."""
    if len(els) < 2 or not sr.span_final:
        return
    texto = row.descripcion[slice(*sr.span_final)]
    finales = _scan_modificadores(T.fold(texto))[1]
    if not finales:
        return
    frag = texto.strip(" ,;")
    valores = [c.valor for c in _validas(finales)]
    solo_ambiguas = not valores
    for i, el in enumerate(els):
        tr = el.attrs.get("calidad")
        if i == principal and el.calidad_columna is not None and el.valor("calidad") == el.calidad_columna:
            if valores == [el.calidad_columna] and len(finales) == 1:
                tr.flags.append("coincide con el final de la frase")
                continue
            if E03_02_A in tr.reglas:   # la calidad solo venia de la columna y el final la contradice
                el.attrs["calidad"] = AttrTrace(frag, finales[0].original, None, [E05_02, E03_02_A], ["sin determinar"])
                el.calidad_columna = None
                el.flags = [f for f in el.flags if f != E03_02_A_FLAG]
                el.add_motivo(motivo(INCERTIDUMBRE, "calidad", "calidad final ambigua distinta de la columna: "
                                     f"'{frag}' vs columna '{tr.fragmento}'"))
                continue
        if tr is None:
            el.attrs["calidad"] = AttrTrace(frag, finales[0].original, None,
                                            [T.CAL_AMBIGUA if solo_ambiguas else E05_02], ["sin determinar"])
        elif E05_02 not in tr.reglas and not solo_ambiguas:
            tr.reglas.append(E05_02)
        if solo_ambiguas:
            el.add_motivo(motivo(INCERTIDUMBRE, "calidad", f"valor ambiguo: {frag}"))
        else:
            el.add_motivo(motivo(FALTA, "calidad", "alcance ambiguo en set"))
            el.add_flag(E05_02_FLAG)


E03_01, E03_02_A, E03_02_B, E04_01, E03_02_C, E03_03 = "E03.01", "E03.02.a", "E03.02.b", "E04.01", "E03.02.c", "E03.03"


def _confirmar(el: Elem, attr: str, origen: str) -> None:
    """E04.01: la descripcion y la columna coinciden para este componente; la traza guarda las dos fuentes."""
    tr = el.attrs[attr]
    if E04_01 not in tr.reglas:
        tr.reglas.append(E04_01)
    if f"confirmado por {origen}" not in tr.flags:
        tr.flags.append(f"confirmado por {origen}")


def _aplicar_grupo(el: Elem, g: _Grupo, col: str, origen: str, regla: str, sistema: int = P.SISTEMA_POR_DEFECTO) -> None:
    """Un grupo de la columna sobre el componente al que se asigna (E03.01 / E03.02.a / E03.02.c). El
    atributo que el componente no trae se toma de la columna. El que ya trae se compara (E04.01):
    igual -> confirmado; distinto -> conflicto, que coherence emite como INCOHERENCIA:INC_DESCRIPCION_COLUMNA
    (no se corrige: el componente conserva lo que dice su descripcion).
    Si `regla` es una hipotesis que el sistema no autoriza (E03.02.a = HYP06 en los sistemas 1 y 2), lo
    que la columna asignaria no se asigna (ni se deduce nada de ello); las comparaciones de E04.01 siguen igual."""
    flag = (origen,)
    hyp = P.bloqueada(regla, sistema)
    que = f"{origen} '{col}' sin asignar al principal del set"
    validas = _distintos(_validas(g.calidades))
    propia = el.valor("calidad")
    if len(validas) < len(_distintos(g.calidades)):   # valor ambiguo (E01.02.d) en la columna: no se extrae
        if propia is None and not el.incierto("calidad"):
            _valor_ambiguo(el, g.texto, g.texto)
        else:
            el.add_motivo(motivo(INCERTIDUMBRE, "calidad", f"valor ambiguo: {g.texto}"))
    elif len(validas) > 1:
        el.add_motivo(motivo(INCERTIDUMBRE, "calidad", f"{origen} con varias calidades: '{g.texto}'"))
    elif validas and propia is None:
        if el.incierto("calidad"):
            pass
        elif hyp is not None:
            el.bloquear(hyp, "calidad", sistema, que)
        else:
            el.attrs["calidad"] = _traza(validas[0], col, (regla,), flag)
            el.calidad_columna = validas[0].valor
            if regla == E03_02_A:
                el.add_flag(E03_02_A_FLAG)
    elif validas and propia == validas[0].valor:
        _confirmar(el, "calidad", origen)
        el.calidad_columna = propia
    elif validas:
        el.conflictos.append(f"calidad: descripcion '{propia}' vs {origen} '{col}'")
    for attr, matches in (("norma", _distintos(g.sc.norma)), ("material", _distintos(g.sc.material))):
        propio = el.valor(attr)
        if propio is None and len(matches) == 1 and not el.incierto(attr):
            if hyp is not None:
                el.bloquear(hyp, attr, sistema, que)
            else:
                el.attrs[attr] = _traza(matches[0], col, (regla,), flag)
        elif matches and propio and propio in [m.valor for m in matches]:
            _confirmar(el, attr, origen)
        elif matches and propio:
            el.conflictos.append(f"{attr}: descripcion '{propio}' vs {origen} '{col}'")
    for _, _, tok in g.sc.resto:
        el.add_motivo(motivo(INCERTIDUMBRE, "calidad", f"{origen} con valor no reconocido: '{tok}'"))


def _aplicar_medida_de_columna(p: Elem, medidas: list, col: str, origen: str, regla: str, reconocida: bool,
                               sistema: int = P.SISTEMA_POR_DEFECTO) -> None:
    """E03.02.b: la medida de la columna es del principal (despues se extrapola segun I02.01.a). E04.01 para
    la medida y la longitud que la descripcion ya trae. `reconocida`: la columna trae algun atributo.
    Si el sistema no autoriza la hipotesis de `regla` (E03.02.b = HYP03 en el sistema 1), la medida y la
    longitud de la columna no se asignan al principal, y por tanto no se extrapolan."""
    hyp = P.bloqueada(regla, sistema)
    que = f"{origen} '{col}' sin asignar al principal del set"
    med = next((m for m in medidas if m.valor), None)
    lon = next((m for m in medidas if m.extra["long"]), None)
    flag = (origen,)
    if med is None and p.valor("medida") is None:
        if not reconocida:
            p.add_motivo(motivo(INCERTIDUMBRE, "medida", f"{origen} no reconocida: '{col}'"))
    elif med is not None and p.valor("medida") is None and not p.incierto("medida"):
        if hyp is not None:
            p.bloquear(hyp, "medida", sistema, que)
        else:
            p.attrs["medida"] = _traza(med, col, (regla,), flag)
    elif med is not None and p.valor("medida") == med.valor:
        _confirmar(p, "medida", origen)
    elif med is not None and p.valor("medida"):
        p.conflictos.append(f"medida: descripcion '{p.valor('medida')}' vs {origen} '{col}'")
    if lon is not None and p.long_raw is None and not p.incierto("longitud"):
        if hyp is not None:
            p.bloquear(hyp, "longitud", sistema, que)
        else:
            p.long_raw = (lon.extra["long"], lon.extra["unidad"], col)
    elif lon is not None and p.long_raw is not None and p.long_raw[0] != lon.extra["long"]:
        p.conflictos.append(f"longitud: descripcion '{p.long_raw[0]}' vs {origen} '{col}'")


_LONGITUD_SUELTA_RE = re.compile(r"\s*(\d+(?:[.,]\d+)?)\s*(MM)?\s*", re.I)


def _longitud_suelta(p: Elem, col: str, origen: str) -> None:
    """La columna MEDIDA trae solo un numero ('60MM', '50'): no es una medida reconocible, pero tampoco se
    puede ignorar. Si la descripcion ya trae otra longitud, es un conflicto (INC_DESCRIPCION_COLUMNA); si no
    trae ninguna, la columna no se interpreta (no se fija la unidad) y la longitud va a revision citandola."""
    m = _LONGITUD_SUELTA_RE.fullmatch(col)
    if m is None:
        return
    num = m.group(1).replace(",", ".")
    if p.long_raw is None:
        if p.nombre in PRINCIPALES and not p.incierto("longitud"):
            p.add_motivo(motivo(INCERTIDUMBRE, "longitud", f"{origen} con un numero suelto sin interpretar: '{col}'"))
        return
    try:
        igual = float(p.long_raw[0]) == float(num)
    except (TypeError, ValueError):
        igual = False
    if not igual:
        p.conflictos.append(f"longitud: descripcion '{p.long_raw[0]}' vs {origen} '{col}'")


def _acabado_de_columna(els: list, grupos: list, col: str, origen: str, regla: str) -> None:
    """Acabado escrito en una columna. Fila de un elemento (E03.01): si la descripcion no trae acabado se toma
    de la columna; si trae el mismo se confirma (E04.01); si trae otro, conflicto (INC_DESCRIPCION_COLUMNA).
    Fila de set: las reglas no dicen a que componente va el acabado de la columna; el que ya escribe el suyo se
    compara con ella y el que no lo escribe queda sin determinar, a revision (nunca en blanco)."""
    acabados = _distintos([m for g in grupos for m in g.sc.acabado])
    if not acabados:
        return
    if len(acabados) > 1:
        for el in els:
            el.add_motivo(motivo(INCERTIDUMBRE, "acabado", f"{origen} con varios acabados: '{col}'"))
        return
    a = acabados[0]
    for el in els:
        propio = el.valor("acabado")
        if propio:
            if propio == a.valor:
                _confirmar(el, "acabado", origen)
            else:
                el.conflictos.append(f"acabado: descripcion '{propio}' vs {origen} '{col}'")
        elif el.incierto("acabado"):
            continue
        elif len(els) == 1:
            el.attrs["acabado"] = _traza(a, col, (regla,), (origen,))
            el.estado_acabado = ACABADO_EXPLICITO
        else:
            el.attrs["acabado"] = AttrTrace(col, a.original, None, ["E05.01.c"], ["sin determinar"])
            el.estado_acabado = ACABADO_ALCANCE_AMBIGUO
            el.add_motivo(motivo(INCERTIDUMBRE, "acabado", f"{origen} con acabado de alcance ambiguo en set: '{col}'"))


def _atributo_del_grupo(g: _Grupo) -> str:
    return "calidad" if g.calidades else "norma" if g.sc.norma else "material" if g.sc.material else "calidad"


E03_02_D = "E03.02.d"


def _comparar_con_grupo(el: Elem, g: _Grupo, col: str, origen: str) -> None:
    """E04.01 sin asignar nada: compara con la columna solo los atributos del grupo que el componente ya
    escribe. Igual -> confirmado; distinto -> conflicto (INCOHERENCIA:INC_DESCRIPCION_COLUMNA, sin corregir)."""
    validas = _distintos(_validas(g.calidades))
    propia = el.valor("calidad")
    if propia is not None and len(validas) == 1:
        if propia == validas[0].valor:
            _confirmar(el, "calidad", origen)
        else:
            el.conflictos.append(f"calidad: descripcion '{propia}' vs {origen} '{col}'")
    for attr, matches in (("norma", _distintos(g.sc.norma)), ("material", _distintos(g.sc.material))):
        propio = el.valor(attr)
        if matches and propio:
            if propio in [m.valor for m in matches]:
                _confirmar(el, attr, origen)
            else:
                el.conflictos.append(f"{attr}: descripcion '{propio}' vs {origen} '{col}'")


def _alcance_de_columna_ambiguo(candidatos: list, g: _Grupo, origen: str, col: str) -> None:
    """E03.02.d: un grupo de la columna que encaja con mas de un componente no se asigna a
    ninguno. Un candidato que ya escribe el atributo del grupo se compara con la columna como en E04.01; el
    que no lo escribe va a revision con FALTA_DATO_MTO (alcance de columna ambiguo). Nada sale de la columna."""
    attr = _atributo_del_grupo(g)
    for el in candidatos:
        if el.valor(attr) is None:
            el.add_motivo(motivo(FALTA, attr, f"E03.02.d: alcance de columna ambiguo, {origen} '{g.texto}' "
                                              f"encaja con {len(candidatos)} componentes"))
        _comparar_con_grupo(el, g, col, origen)
        if E03_02_D not in el.set_reglas:
            el.set_reglas.append(E03_02_D)


def _aplicar_columna(els: list, principal: Optional[int], col: str, nombre: str,
                     sistema: int = P.SISTEMA_POR_DEFECTO) -> None:
    """Aplica una columna (MATERIAL o MEDIDA; el nombre solo se usa para la traza y los motivos).
    E02.01.a el contenido decide el atributo. E03.01 fila de un elemento: se aplica a ese elemento.
    E03.02.a fila de set: calidad, norma y material solo al principal, nunca a los demas (I02.02.c).
    E03.02.b la medida, al principal. E04.01 lo que descripcion y columna dan para el mismo componente se
    compara solo con ese componente. E03.02.c con varios grupos ('ASTM A193 GR B7/A194 GR 2H') cada uno es
    del componente cuya descripcion trae esa misma norma; el grupo que no encuentra componente no se
    reparte: las reglas no dicen a quien va, asi que todos los componentes de la fila van a revision.
    Un set sin principal (tuerca + arandela) no tiene a quien asignar la columna: mismo tratamiento."""
    medidas, grupos = _leer_columna(col)
    origen = f"columna {nombre}"
    en_set = len(els) > 1
    p = els[principal] if principal is not None else None
    con_atributos = [g for g in grupos if g.tiene_atributos()]
    if p is not None and (medidas or nombre == "MEDIDA"):
        _aplicar_medida_de_columna(p, medidas, col, origen, E03_02_B if en_set else E03_01, bool(con_atributos), sistema)
    if p is not None and nombre == "MEDIDA" and not medidas and not con_atributos:
        _longitud_suelta(p, col, origen)
    _acabado_de_columna(els, grupos, col, origen, E03_01)
    if nombre == "MATERIAL":   # en la columna MEDIDA un texto suelto sin atributo no es un valor ('LG')
        con_atributos = [g for g in grupos if g.tiene_atributos() or g.sc.resto]
    principales = [el for el in els if el.nombre in PRINCIPALES]
    if len(con_atributos) == 1 and len(principales) > 1:   # E03.02.d: un grupo y varios principales
        _alcance_de_columna_ambiguo(principales, con_atributos[0], origen, col)
        return
    if len(con_atributos) == 1 and p is not None:
        _aplicar_grupo(p, con_atributos[0], col, origen, E03_02_A if en_set else E03_01, sistema)
        return
    for g in con_atributos:
        attr = _atributo_del_grupo(g)
        if len(con_atributos) == 1:
            for el in els:
                el.add_motivo(motivo(INCERTIDUMBRE, attr, f"{origen} sin componente principal en el set: '{col}'"))
            continue
        normas = {n.valor for n in g.sc.norma}
        destino = [el for el in els if el.valor("norma") in normas]
        if len(destino) == 1:
            _aplicar_grupo(destino[0], g, col, origen, E03_02_C)
            continue
        if destino:   # E03.02.d: la misma norma en varios componentes; los demas no dependen de este grupo
            _alcance_de_columna_ambiguo(destino, g, origen, col)
            continue
        for el in els:
            el.add_motivo(motivo(INCERTIDUMBRE, attr, f"grupo de columna sin componente: {g.texto}"))


def _aplicar_columnas(els: list, principal: Optional[int], row: SourceRow,
                      sistema: int = P.SISTEMA_POR_DEFECTO) -> None:
    for col, nombre in ((row.material_col, "MATERIAL"), (row.medida_col, "MEDIDA")):
        if col:
            _aplicar_columna(els, principal, col, nombre, sistema)


def _marcar_sin_calidad_propia(els: list, principal: Optional[int]) -> None:
    """E03.03: la calidad de la columna se quedo en el principal; el componente que no trae la suya
    sale con FALTA_DATO_MTO:calidad y la marca que explica por que no hereda la de la columna."""
    if principal is None or E03_02_A_FLAG not in els[principal].flags:
        return
    for i, el in enumerate(els):
        if i != principal and el.valor("calidad") is None and E05_02_FLAG not in el.flags and not el.incierto("calidad"):
            el.add_flag(E03_03_FLAG)
            el.set_reglas.append(E03_03)
