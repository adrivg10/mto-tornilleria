"""Datos editables del motor (sin codigo): el registro de reglas (reglas.json) y la base de conocimiento
(conocimiento/*.json). Este modulo carga la base de conocimiento: nombres, materiales, acabados, calidades, normas, validacion de
equivalencias, descriptores de forma y pasos de rosca.

Cada fichero JSON de este directorio es una tabla editable; el motor (mto/conocimiento/tables.py) genera a partir de ellas los
reconocedores, las deducciones y las comprobaciones de coherencia. Añadir un material, una calidad o una norma es
añadir una entrada aquí: no hace falta tocar código. Cada entrada lleva su fuente (cliente, norma técnica, mixta o
diseño propio)."""
from __future__ import annotations

import json
from pathlib import Path

_DIR = Path(__file__).parent / "conocimiento"


def cargar(nombre: str) -> dict:
    return json.loads((_DIR / f"{nombre}.json").read_text("utf-8"))


NOMBRES = cargar("nombres")
MATERIALES = cargar("materiales")
ACABADOS = cargar("acabados")
CALIDADES = cargar("calidades")
NORMAS = cargar("normas")
EQUIVALENCIAS = cargar("equivalencias")
DESCRIPTORES = cargar("descriptores")
MEDIDAS = cargar("medidas")
