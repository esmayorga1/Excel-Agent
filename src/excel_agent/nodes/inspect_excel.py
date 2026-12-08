"""Nodo 1: Inspección del archivo Excel de entrada.

En LangGraph, un nodo es una función de Python que recibe el `State` actual y
devuelve un diccionario parcial con los campos nuevos o modificados.
"""

from __future__ import annotations

import logging
from pathlib import Path

from excel_agent.services import compute_sha256, get_sheet_names, read_predial_excel
from excel_agent.state import ExcelAgentState

logger = logging.getLogger("excel_agent.nodes.inspect_excel")


def inspect_excel(state: ExcelAgentState) -> dict:
    """Inspecciona hojas, columnas, total de filas y huella SHA-256 del archivo original."""
    input_path = Path(state["input_path"])
    sheet_name = state["sheet_name"]
    key_column = state["key_column"]

    logger.info("[Nodo inspect_excel] Iniciando inspección de: %s", input_path.name)

    if not input_path.exists():
        raise FileNotFoundError(f"El archivo de entrada no existe: {input_path}")

    # OpenPyXL: obtiene las hojas del libro
    available_sheets = get_sheet_names(input_path)
    if sheet_name not in available_sheets:
        raise ValueError(
            f"La hoja '{sheet_name}' no existe en {input_path.name}. "
            f"Hojas disponibles: {available_sheets}"
        )

    # Python estándar (hashlib): huella del archivo original para probar inmutabilidad
    original_sha256 = compute_sha256(input_path)

    # Pandas: carga la tabla preservando `numero_predial` como texto
    df = read_predial_excel(input_path, sheet_name=sheet_name, key_column=key_column)
    columns = list(df.columns)
    total_rows = int(len(df))

    if key_column not in columns:
        raise ValueError(
            f"La columna llave '{key_column}' no se encontró. Columnas: {columns}"
        )

    summary_msg = (
        f"[inspect_excel] Hoja='{sheet_name}', filas={total_rows}, "
        f"columnas={len(columns)}, sha256={original_sha256[:12]}..."
    )
    logger.info(
        "[Nodo inspect_excel] Estado actualizado -> total_rows=%d | columns=%s | sha256=%s...",
        total_rows,
        columns,
        original_sha256[:12],
    )

    return {
        "available_sheets": available_sheets,
        "columns": columns,
        "total_rows": total_rows,
        "original_sha256": original_sha256,
        "execution_log": [summary_msg],
    }
