"""Registro unico de reglas (mto/datos/reglas.json): estructura del catalogo y una ficha por caso, codigo de incidencia o
hipotesis. Las demas vistas (registro de fuentes, clasificacion, catalogo de reglas, catalogos, descargas) se derivan
de aqui; añadir o cambiar una regla es editar su ficha."""
from __future__ import annotations

import json
from pathlib import Path

REGISTRO = json.loads((Path(__file__).resolve().parents[1] / "datos" / "reglas.json").read_text("utf-8"))
ENTRADAS: dict = REGISTRO["entradas"]


def con(campo: str) -> dict:
    """{id: valor} de las entradas que tienen ese campo, en el orden del registro."""
    return {r: e[campo] for r, e in ENTRADAS.items() if campo in e}
