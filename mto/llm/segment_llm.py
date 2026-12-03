"""Segmentador LLM y localizador de fragmentos. Salida del LLM = spans/fragmentos, NUNCA valores.

El pipeline verifica de nuevo (literal, no solapes, nombre normalizable). Aqui solo se ubican los
spans y se rechazan respuestas malformadas; cualquier rechazo deja la fila como no confiable.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Optional

from mto.conocimiento import tables as T
from mto.model import FragmentHint, LLM, LLM_NO_DISPONIBLE, LLMUsage, PRINCIPALES, Segment, SegmentationResult, SourceRow
from mto.llm.adapter import LLMError, LLMResponse
from mto.llm.cache import DiskCache, cache_key
from mto.llm.pricing import cost_usd, usd_to_eur

# Delante del nombre de un componente: multiplicador entre parentesis («(2) WASHER») y numeros que el motor no sabe
# asignar («2 HVY HEX NUTS», «two», «pareja»). Si queda uno sin asignar, la cantidad no se supone: va a revision.
_MULT_PARENTESIS_RE = re.compile(r"\(\s*(\d{1,2})\s*\)")
_NUMERO_SIN_ASIGNAR_RE = re.compile(r"\d|\b(?:TWO|THREE|FOUR|FIVE|SIX|EIGHT|TEN|TWELVE|PAIR|DOS|TRES|CUATRO|CINCO|SEIS|"
                                    r"OCHO|DIEZ|DOCE|PAR|PAREJA)\b")
MAX_CONSECUTIVE_FAILURES = 3   # circuit breaker: tras 3 fallos seguidos el run sigue en modo determinista
_ATRIBUTOS_LLM = ("calidad", "acabado", "material", "norma", "medida")
_NOMBRES_CATALOGO = sorted({v for _p, v in T.NOMBRES})

SEG_SYSTEM = (
    "Eres un segmentador de descripciones de piezas de tornilleria (una fila de lista de materiales). "
    "Una descripcion puede contener varios elementos unidos por conectores. "
    "Responde SOLO con JSON: {\"elementos\": [{\"nombre\": \"...\", \"texto\": \"...\"}]}. "
    "'texto' es una subcadena EXACTA y literal de la descripcion (no la reescribas ni normalices), "
    "en orden de aparicion y sin solapes; cada elemento incluye su multiplicador o conector previo si lo tiene. "
    "'nombre' es el nombre del elemento tal como aparece en su texto. "
    "Los modificadores finales que aplican al conjunto completo no forman parte del texto de ningun elemento. "
    "Nombres de elemento posibles: " + ", ".join(_NOMBRES_CATALOGO) + ". "
    "Conectores posibles: CON, C/W, WITH, Y, E, AND, INCL, PLUS. No inventes texto."
)

def _lista(valores) -> str:
    return ", ".join(dict.fromkeys(valores))


# Contexto: listas cerradas de los catalogos. El LLM solo puede traducir el fragmento a uno de estos valores; el
# motor vuelve a comprobarlo y, si no lo reconocen sus tablas, lo deja como propuesta para la persona.
RES_SYSTEM = (
    "Localizas un fragmento no reconocido en la descripcion de una pieza de tornilleria. "
    "Indica a que atributo pertenece entre: calidad, acabado, material, norma, medida. "
    "Responde SOLO con JSON: {\"propuestas\": [{\"atributo\": \"...\", \"texto\": \"...\", \"valor\": \"...\"}]}. "
    "El fragmento pertenece al componente indicado. "
    "'texto' es una subcadena EXACTA de la fila que contiene el fragmento (no la reescribas). "
    "'valor' es la traduccion de ese texto a UN valor de la lista cerrada del atributo, o null si no hay "
    "equivalencia directa. Traduce solo lo que esta escrito en el fragmento: no deduzcas valores de otras "
    "partes de la fila ni completes datos que falten. Listas cerradas: "
    "medida = diametro nominal metrico 'M<d>' (un diametro escrito en mm, p. ej. 12mm, se expresa M12) o en "
    "pulgadas con comillas (p. ej. 7/8\"), sin longitud; "
    "calidad = " + _lista(list(T.GRUPOS) + list(T.GRADOS_ASTM)) + "; "
    "acabado = " + _lista(a for _p, a in T.ACABADOS) + "; "
    "material = " + _lista(m for _p, m, _r in T.MATERIALES) + "; "
    "norma = designacion completa (p. ej. ISO 4032, DIN 934, ASTM A194). "
    "Si no estas seguro, responde {\"propuestas\": []}."
)


def _parse_json(text: str):
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(text[i:j + 1])
    except ValueError:
        return None


def _patron(texto: str) -> Optional[re.Pattern]:
    chars = [c for c in T.fold(texto) if not c.isspace()]
    if not chars:
        return None
    return re.compile(r"\s*".join(re.escape(c) for c in chars))


class LLMClient:
    """Envoltorio unico: cache en disco, contabilidad de RunResult.usage y circuit breaker."""

    def __init__(self, adapter, cache: Optional[DiskCache] = None):
        self.adapter = adapter
        self.cache = cache if cache is not None else DiskCache()
        self.usage = LLMUsage()
        self.disabled = False
        self._consecutive = 0

    def requests(self) -> int:
        return self.usage.calls + self.usage.cache_hits

    def _eur(self, r: LLMResponse) -> float:
        usd = cost_usd(r.model, r.input_tokens, r.output_tokens, r.cache_write_tokens, r.cache_read_tokens)
        if usd is None:
            usd = r.cost_usd_reported or 0.0
        return usd_to_eur(usd)

    def complete(self, system: str, prompt: str) -> Optional[LLMResponse]:
        key = cache_key(str(getattr(self.adapter, "model", "?")), system, prompt)
        hit = self.cache.get(key)
        if hit is not None:
            r = LLMResponse(**hit)
            self.usage.cache_hits += 1
            self.usage.cost_eur_sin_cache += self._eur(r)   # coste marginal 0; el sin-cache se guarda
            return r
        if self.disabled:
            return None
        try:
            r = self.adapter.complete(system, prompt)
        except LLMError:
            self.usage.failures += 1
            self._consecutive += 1
            if self._consecutive >= MAX_CONSECUTIVE_FAILURES:
                self.disabled = True
            return None
        self._consecutive = 0
        self.cache.put(key, asdict(r))
        u, eur = self.usage, self._eur(r)
        u.calls += 1
        u.input_tokens += r.input_tokens
        u.output_tokens += r.output_tokens
        u.cache_read_tokens += r.cache_read_tokens
        u.cache_write_tokens += r.cache_write_tokens
        u.cost_eur += eur
        u.cost_eur_sin_cache += eur
        u.cost_usd_reported += r.cost_usd_reported or 0.0
        u.llm_latency_s += r.latency_s
        return r


def _no_seg(razon: str) -> SegmentationResult:
    return SegmentationResult(segments=[], confiable=False, componente=LLM, razon=razon)


class LLMSegmenter:
    """Mismo contrato que el segmentador determinista: segment(row) -> SegmentationResult."""

    def __init__(self, client: LLMClient):
        self.client = client

    def segment(self, row: SourceRow) -> SegmentationResult:
        self.client.usage.llamadas_segmentacion += 1
        r = self.client.complete(SEG_SYSTEM, f"Descripcion: {row.descripcion}")
        if r is None:
            return _no_seg(LLM_NO_DISPONIBLE)
        data = _parse_json(r.text)
        elems = data.get("elementos") if isinstance(data, dict) else None
        if not isinstance(elems, list) or not elems:
            return _no_seg("LLM sin elementos verificables")
        desc, fd = row.descripcion, T.fold(row.descripcion)
        bruto = []
        pos = 0
        for e in elems:
            if not isinstance(e, dict):
                return _no_seg("LLM: elemento malformado")
            texto, nombre = str(e.get("texto") or ""), str(e.get("nombre") or "")
            pt, pn = _patron(texto), _patron(nombre)
            if pt is None or pn is None:
                return _no_seg("LLM: elemento vacio")
            m = pt.search(fd, pos)
            if m is None:
                return _no_seg("span LLM no literal")
            gap = desc[pos:m.start()]
            # conectores/multiplicador/descriptor previos pertenecen al elemento; cualquier otro texto
            # queda fuera de los spans para que la verificacion de integridad lo detecte (E04.02.c)
            absorbe = T.PREFIJO_ELEMENTO_RE.fullmatch(gap.strip()) is not None
            a, b = (pos + len(gap) - len(gap.lstrip()) if absorbe else m.start()), m.end()
            mn = pn.search(fd, m.start(), b)
            if mn is not None:
                ns = T.find_nombres(T.fold(desc[mn.start():mn.end()]))
                if len(ns) != 1:
                    return _no_seg("nombre LLM no verificable")
                bruto.append((a, b, ns[0].valor, mn.start(), mn.end()))
            else:
                # El LLM nombra la pieza con el valor del catalogo («TUERCA» para «nuts»): vale solo si las tablas detectan
                # en su trozo un unico tipo de pieza y es ese. Se guarda el termino escrito, no el del LLM.
                propuesto = {x.valor for x in T.find_nombres(T.fold(nombre))}
                en_trozo = T.find_nombres(fd[m.start():b])
                if len(propuesto) != 1 or {x.valor for x in en_trozo} != propuesto:
                    return _no_seg("nombre LLM no literal ni verificable en su span")
                bruto.append((a, b, en_trozo[0].valor, m.start() + en_trozo[0].start, m.start() + en_trozo[0].end))
            pos = b
        principal = next((i for i, x in enumerate(bruto) if x[2] in PRINCIPALES), 0)
        segs = []
        for i, (a, b, valor, ns_, ne_) in enumerate(bruto):
            pre = fd[a:ns_]
            mm = T.PREFIJO_ELEMENTO_RE.search(pre)
            mult = int(mm.group("mult")) if mm and mm.group("mult") else None
            mult_span = (a + mm.start("mult"), a + mm.end("mult")) if mult is not None else None
            mp = _MULT_PARENTESIS_RE.search(pre) if mult is None else None
            if mp is not None:   # «(2) WASHER»
                mult, mult_span = int(mp.group(1)), (a + mp.start(1), a + mp.end(1))
            sin_asignar = mult is None and _NUMERO_SIN_ASIGNAR_RE.search(pre) is not None
            if i == principal:
                tipo, valor_m = "PRINCIPAL", 1
            elif mult is not None:
                tipo, valor_m = "EXPLICITO", mult
            elif sin_asignar:
                tipo, valor_m = "INCIERTO", None
            else:
                tipo, valor_m = "SUPUESTO", 1
            segs.append(Segment(nombre=valor, nombre_raw=desc[ns_:ne_], texto=desc[a:b], span=(a, b),
                                multiplicador=valor_m, multiplicador_tipo=tipo,
                                nombre_span=(ns_, ne_), mult_span=mult_span))
        last = segs[-1].span[1]
        tail = desc[last:]
        return SegmentationResult(segments=segs, texto_final=tail if tail.strip() else "",
                                  span_final=(last, len(desc)) if tail.strip() else None,
                                  confiable=True, componente=LLM)


class LLMFragmentResolver:
    """resolve(fila, fragmento) -> propuestas (attr, subcadena). El pipeline las verifica."""

    def __init__(self, client: LLMClient):
        self.client = client

    def resolve(self, fila_texto: str, fragmento: str, componente: Optional[str] = None) -> list[FragmentHint]:
        prompt = f"Fila: {fila_texto}\n" + (f"Componente: {componente}\n" if componente else "") + f"Fragmento: {fragmento}"
        self.client.usage.llamadas_fragmento += 1
        r = self.client.complete(RES_SYSTEM, prompt)
        if r is None:
            return None   # LLM no disponible: no hay intento que registrar

        data = _parse_json(r.text)
        props = data.get("propuestas") if isinstance(data, dict) else None
        if not isinstance(props, list):
            return []
        out = []
        for p in props:
            if isinstance(p, dict):
                attr = str(p.get("atributo") or "").strip().lower()
                if attr in _ATRIBUTOS_LLM:
                    valor = p.get("valor")
                    out.append(FragmentHint(attr=attr, texto=str(p.get("texto") or ""),
                                            valor=str(valor).strip() if valor not in (None, "") else None))
        return out


@dataclass
class LLMComponents:
    segmenter: LLMSegmenter
    resolver: LLMFragmentResolver
    client: LLMClient


class ContadorLLM(LLMClient):
    """Sin LLM disponible: cuenta las llamadas que el motor haria y responde como «no disponible», así que la
    salida es exactamente la del modo determinista. Sirve para estimar el coste del LLM sin llamarlo."""

    def __init__(self):
        self.usage = LLMUsage()

    def complete(self, system: str, prompt: str) -> Optional[LLMResponse]:
        return None


def build_contador() -> LLMComponents:
    client = ContadorLLM()
    return LLMComponents(LLMSegmenter(client), LLMFragmentResolver(client), client)


def build_components(adapter, cache: Optional[DiskCache] = None) -> LLMComponents:
    client = LLMClient(adapter, cache)
    return LLMComponents(LLMSegmenter(client), LLMFragmentResolver(client), client)
