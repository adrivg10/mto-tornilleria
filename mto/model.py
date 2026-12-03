"""Tipos de dominio del pipeline. Contrato de salida: Line.to_dict()."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional, Protocol

from mto import datos as _K

RESUELTA = "RESUELTA"
REVISION_MANUAL = "REVISION_MANUAL"
DETERMINISTA = "DETERMINISTA"
LLM = "LLM"
FALTA = "FALTA_DATO_MTO"
INCOHERENCIA = "INCOHERENCIA"
INCERTIDUMBRE = "INCERTIDUMBRE_SISTEMA"
NO_VERIFICADO = "NO_VERIFICADO"
# Estados internos del acabado (Line.estado_acabado y traza["estado_acabado"])
ACABADO_EXPLICITO = "EXPLICITO"              # se conocen el acabado y su alcance
ACABADO_NO_ESPECIFICADO = "NO_ESPECIFICADO"  # no se menciona para el componente: el blanco es valido
ACABADO_ALCANCE_AMBIGUO = "ALCANCE_AMBIGUO"  # hay un acabado y no se sabe si es de este componente: bloquea
LLM_NO_DISPONIBLE = "LLM no disponible"  # razon del segmentador LLM sin backend (-> modo determinista)

# Tipos de componente principales (dan medida y cantidad al set) y sin longitud: de la base de conocimiento.
PRINCIPALES = tuple(e["valor"] for e in _K.NOMBRES["entradas"] if e["principal"])
SIN_LONGITUD = tuple(e["valor"] for e in _K.NOMBRES["entradas"] if not e["lleva_longitud"])
ATRIBUTOS = ("nombre", "material", "calidad", "medida", "longitud", "norma", "acabado")
OBLIGATORIOS = ("nombre", "material", "calidad", "medida", "longitud", "norma")


def motivo(categoria: str, objeto: str, detalle: str = "") -> str:
    return f"{categoria}:{objeto}" + (f" ({detalle})" if detalle else "")


@dataclass
class SourceRow:
    item: Any
    descripcion: str
    material_col: str = ""
    medida_col: str = ""
    cantidad: Optional[int] = None
    unidad: str = ""
    hoja: str = ""
    fila: int = 0

    @property
    def texto(self) -> str:
        partes = [self.descripcion]
        if self.material_col:
            partes.append(f"MATERIAL: {self.material_col}")
        if self.medida_col:
            partes.append(f"MEDIDA: {self.medida_col}")
        partes.append(f"CANT: {self.cantidad if self.cantidad is not None else ''} {self.unidad}".rstrip())
        return " | ".join(partes)


@dataclass
class Segment:
    nombre: Optional[str]
    nombre_raw: str
    texto: str
    span: tuple[int, int]
    multiplicador: Optional[int] = None
    multiplicador_tipo: str = "PRINCIPAL"  # EXPLICITO | SUPUESTO | PRINCIPAL
    nombre_span: Optional[tuple[int, int]] = None  # absoluto en la descripcion
    mult_span: Optional[tuple[int, int]] = None


@dataclass
class SegmentationResult:
    segments: list[Segment]
    texto_final: str = ""
    span_final: Optional[tuple[int, int]] = None
    confiable: bool = True
    componente: str = DETERMINISTA
    razon: str = ""


@dataclass
class AttrTrace:
    fragmento: Optional[str] = None
    original: Optional[str] = None
    normalizado: Optional[str] = None
    reglas: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    componente: str = DETERMINISTA


@dataclass
class Line:
    linea_id: str
    item_origen: Any
    nombre: Optional[str]
    material: Optional[str]
    calidad: Optional[str]
    medida: Optional[str]
    longitud: Optional[str]
    norma: Optional[str]
    acabado: Optional[str]
    cantidad: Optional[int]
    estado: str
    motivos: list[str]
    flags: list[str]
    validado_por_humano: bool
    traza: dict
    norma_original: Optional[str] = None  # norma canonica del MTO antes de normalizar (= norma si no hubo)
    avisos: list[str] = field(default_factory=list)  # "CODIGO (detalle)"; nunca cambian el estado
    # EXPLICITO | NO_ESPECIFICADO | ALCANCE_AMBIGUO. None si el acabado no se pudo leer por otra
    # causa (fila sin segmentar, fragmento no reconocido, varios valores): la linea ya va a revision.
    estado_acabado: Optional[str] = None
    # Grupo de equivalencia de la calidad original (G1-G14) o GR; None si no hay calidad. Solo clasifica.
    grupo_calidad: Optional[str] = None
    # Sistema (1|2|3) con el que se proceso la linea e hipotesis del registro mto.politicas.
    sistema: int = 3
    hipotesis_aplicadas: list = field(default_factory=list)       # [{id, nivel, atributos}] aplicadas a esta linea
    hipotesis_no_autorizadas: list = field(default_factory=list)  # [{id, nivel, atributos, sistemas}] que el sistema bloquea

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LLMUsage:
    calls: int = 0                 # llamadas reales al backend (no cache)
    cache_hits: int = 0            # respuestas servidas desde disco: coste marginal 0
    rows_with_llm: int = 0         # filas con >=1 llamada (real o cache)
    failures: int = 0              # fallos del backend (-> modo determinista para esa llamada)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0     # prompt-cache de Anthropic (no la cache en disco)
    cache_write_tokens: int = 0
    cost_eur: float = 0.0          # coste marginal de las llamadas reales (EUR)
    cost_eur_sin_cache: float = 0.0  # coste que costarian tambien los cache hits, sin cache
    cost_usd_reported: float = 0.0   # suma de total_cost_usd de la CLI (contraste)
    llm_latency_s: float = 0.0       # suma de latencias de las llamadas reales
    # Llamadas que el motor necesita, haya o no LLM disponible: base de la estimacion de coste del KPI.
    llamadas_segmentacion: int = 0   # filas que el motor no sabe separar
    llamadas_fragmento: int = 0      # fragmentos de texto sin interpretar
    filas_requieren_llm: int = 0     # filas con al menos una de esas llamadas


@dataclass
class RunResult:
    lines: list[Line]
    usage: LLMUsage
    timings: dict
    rows: list[SourceRow]

    def to_dict(self) -> dict:
        return {"lines": [l.to_dict() for l in self.lines], "usage": asdict(self.usage),
                "timings": self.timings, "rows": [asdict(r) for r in self.rows]}


# ---- costura LLM (nodo N3). El nucleo determinista solo conoce estos protocolos. ----

class LLMAdapter(Protocol):
    def is_available(self) -> bool: ...
    def complete(self, system: str, prompt: str) -> Any: ...


class Segmenter(Protocol):
    """Mismo contrato para el segmentador determinista y el LLM."""
    def segment(self, row: SourceRow) -> SegmentationResult: ...


@dataclass
class FragmentHint:
    attr: str   # calidad | acabado | material | norma | medida
    texto: str  # subcadena literal de la fila; se normaliza SIEMPRE via tables
    valor: Optional[str] = None  # traduccion del LLM a un valor del catalogo (solo propuesta; la confirma una persona)


class FragmentResolver(Protocol):
    """Localizador de spans: dado un fragmento no reconocido, propone (attr, subcadena literal)."""
    def resolve(self, fila_texto: str, fragmento: str, componente: Optional[str] = None) -> list[FragmentHint]: ...


@dataclass
class PipelineConfig:
    use_llm: bool = True
    coherence: bool = True
    medida_extrapolation: bool = True
    alcance_acabado_set: bool = True  # alcance del acabado en un set (E05.01.a-05); False = extrapolacion ingenua
    norm_validation: bool = True  # validacion post-normalizacion (ablacion: False -> sin validar)
    umbral_pulgadas_mm: float = 40  # I01.04.b: umbral (>) configurable
    sistema: int = 3  # politica 1|2|3 (mto.politicas); 3 = todas las hipotesis (lo que esperan las ejecuciones guardadas)
    llm_adapter: Optional[LLMAdapter] = None
    # Pueden inyectarse directamente; si son None y hay adapter, pipeline intenta
    # mto.llm.build_components(adapter) -> (Segmenter, FragmentResolver).
    llm_segmenter: Optional[Segmenter] = None
    llm_fragment_resolver: Optional[FragmentResolver] = None
