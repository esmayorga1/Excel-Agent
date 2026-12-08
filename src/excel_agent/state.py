"""Definición del Estado compartido (`State`) para Excel Agent en LangGraph.

En LangGraph, el `State` es la memoria compartida que viaja a través de todo el
grafo. Cada nodo recibe una foto del estado actual y devuelve únicamente un
diccionario parcial con los campos que desea actualizar.

Tecnologías en este archivo:
- Python estándar (`typing.TypedDict`, `typing.Literal`, `typing.Annotated`,
  `operator.add`): define el esquema de datos y la regla de acumulación.
- LangGraph: leerá estas anotaciones cuando construyamos `StateGraph(ExcelAgentState)`
  en la Etapa 5 para saber qué campos se reemplazan y cuáles se acumulan.
- Pandas / OpenPyXL: NO se almacenan DataFrames ni Workbooks en el estado; solo
  metadatos livianos y serializables (rutas, contadores, listas, booleanos).
"""

from __future__ import annotations

import operator
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from excel_agent.config import (
    DEFAULT_INPUT_FILE,
    DEFAULT_KEY_COLUMN,
    DEFAULT_OUTPUT_FILE,
    DEFAULT_SHEET_NAME,
)


class ExcelAgentState(TypedDict, total=False):
    """Esquema del estado compartido entre todos los nodos del grafo."""

    # --- 1. Parámetros de entrada (definidos antes de invocar el grafo) ---
    input_path: str
    output_path: str
    sheet_name: str
    key_column: str
    min_expected_rows: int

    # --- 2. Metadatos producidos por `inspect_excel` ---
    available_sheets: list[str]
    columns: list[str]
    total_rows: int
    original_sha256: str

    # --- 3. Hallazgos producidos por `detect_duplicates` ---
    duplicate_count: int
    duplicate_predial_numbers: list[str]
    unique_rows: int

    # --- 4. Resultados producidos por `generate_clean_excel` ---
    output_created: bool
    output_rows: int

    # --- 5. Verificaciones producidas por `validate_results` ---
    original_unchanged: bool
    key_column_is_text: bool
    validation_passed: bool
    validation_errors: list[str]

    # --- 6. Cierre producido por `finalize_success` o `finalize_failure` ---
    status: Literal["pending", "completed", "failed"]
    summary: str

    # --- 7. Bitácora acumulativa (usa reducer `operator.add` en LangGraph) ---
    # Cada nodo devuelve `{"execution_log": ["mensaje"]}` y LangGraph concatena
    # automáticamente la lista en lugar de sobrescribirla.
    execution_log: Annotated[list[str], operator.add]


def build_initial_state(
    input_path: Path | str = DEFAULT_INPUT_FILE,
    output_path: Path | str = DEFAULT_OUTPUT_FILE,
    sheet_name: str = DEFAULT_SHEET_NAME,
    key_column: str = DEFAULT_KEY_COLUMN,
    min_expected_rows: int = 1,
) -> ExcelAgentState:
    """Construye un estado inicial limpio y listo para pasarlo al grafo."""
    return {
        "input_path": str(Path(input_path)),
        "output_path": str(Path(output_path)),
        "sheet_name": sheet_name,
        "key_column": key_column,
        "min_expected_rows": min_expected_rows,
        "status": "pending",
        "validation_errors": [],
        "execution_log": [],
    }
