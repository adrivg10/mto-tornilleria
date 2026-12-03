"""python -m mto.cli <fichero.xlsx> [--no-llm] [--sistema {1,2,3}] [-o out.json]"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from mto.lectura.ingest import IngestError
from mto.llm import default_adapter
from mto.model import PipelineConfig
from mto.pipeline import run
from mto.reglas.politicas import SISTEMA_POR_DEFECTO, SISTEMAS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mto.cli", description="MTO de tornilleria -> lineas normalizadas")
    ap.add_argument("xlsx")
    ap.add_argument("-o", "--out", help="fichero JSON de salida (por defecto stdout)")
    ap.add_argument("--no-llm", action="store_true", help="modo solo determinista")
    ap.add_argument("--no-coherence", action="store_true", help="ablacion: sin matriz de coherencias")
    ap.add_argument("--no-medida-extrapolation", action="store_true", help="ablacion: sin extrapolacion de medida (I02.01.a)")
    ap.add_argument("--sin-alcance-acabado-set", action="store_true", help="ablacion: sin alcance del acabado en set (E05.01.a-05)")
    ap.add_argument("--umbral-pulgadas-mm", type=float, default=40.0, help="I01.04.b: umbral (>) para leer en mm")
    ap.add_argument("--sistema", type=int, choices=sorted(SISTEMAS), default=SISTEMA_POR_DEFECTO,
                    help="politica de hipotesis. " + "; ".join(f"{n} = {s.lema}" for n, s in sorted(SISTEMAS.items())))
    a = ap.parse_args(argv)
    config = PipelineConfig(use_llm=not a.no_llm, coherence=not a.no_coherence,
                            medida_extrapolation=not a.no_medida_extrapolation, alcance_acabado_set=not a.sin_alcance_acabado_set,
                            umbral_pulgadas_mm=a.umbral_pulgadas_mm, sistema=a.sistema,
                            llm_adapter=None if a.no_llm else default_adapter())
    try:
        res = run(a.xlsx, config)
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    payload = json.dumps(res.to_dict(), ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(payload)
        c = Counter(l.estado for l in res.lines)
        print(f"{len(res.rows)} filas -> {len(res.lines)} lineas | " + ", ".join(f"{k}={v}" for k, v in sorted(c.items()))
              + f" | {a.out}", file=sys.stderr)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
