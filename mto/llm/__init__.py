"""Capa LLM (N3): adaptadores, cache, precios y componentes del seam del pipeline."""
from mto.llm.adapter import ClaudeCLIAdapter, FakeAdapter, LLMError, LLMResponse, NullAdapter, default_adapter
from mto.llm.segment_llm import (ContadorLLM, LLMClient, LLMComponents, LLMFragmentResolver, LLMSegmenter,
                                 build_components, build_contador)

__all__ = ["ClaudeCLIAdapter", "FakeAdapter", "LLMError", "LLMResponse", "NullAdapter",
           "default_adapter", "LLMClient", "LLMComponents", "LLMFragmentResolver", "LLMSegmenter",
           "build_components", "ContadorLLM", "build_contador"]
