"""Estructura del catalogo de reglas.

Ocho bloques en orden de lectura (del MTO recibido a la RFQ), 25 reglas principales y sus variantes con
numeracion jerarquica: I01 (regla principal) . 02 (variante) . b (caso). El identificador de caso es el que usa el
motor en trazas, motivos y marcas; la interfaz muestra la variante (I01.02) y lista sus casos dentro.
Una variante con un solo caso usa directamente el id de la variante. El orden de lectura no implica que el motor
se ejecute de forma lineal."""
from __future__ import annotations

from mto.reglas.registro import ENTRADAS, REGISTRO

# Bloques en orden de lectura: (id, titulo, descripcion, reglas principales).
BLOQUES = [(b["id"], b["titulo"], b["descripcion"], b["principales"]) for b in REGISTRO["bloques"]]
PRINCIPALES = REGISTRO["principales"]
# Variantes: id -> ficha y casos (en el orden en que se leen dentro de la variante).
VARIANTES = REGISTRO["variantes"]
# Codigos de incidencia y aviso: codigo del motor -> (codigo publicado, regla principal).
INCIDENCIAS = {r: (r, e["principal"]) for r, e in ENTRADAS.items() if "principal" in e and "ficha" not in e}
# Hipotesis: su regla principal.
HIPOTESIS_PRINCIPAL = {r: e["principal"] for r, e in ENTRADAS.items() if "ficha" in e}

# Politicas: SYS01-SYS03 (Sistemas 1, 2 y 3).
POLITICAS = {1: "SYS01", 2: "SYS02", 3: "SYS03"}


def principal_de(variante: str) -> str:
    return variante.split(".")[0]
