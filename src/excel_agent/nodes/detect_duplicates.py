"""Nodo 2: Identificación de registros duplicados por número predial."""

from __future__ import annotations

import logging
from pathlib import Path

from excel_agent.services import read_predial_excel
from excel_agent.state import ExcelAgentState

logger = logging.getLogger("excel_agent.nodes.detect_duplicates")


def detect_duplicates(state: ExcelAgentState) -> dict:
    """Detecta filas duplicadas por `key_column` usando Pandas."""
    input_path = Path(state["input_path"])
    sheet_name = state["sheet_name"]
    key_column = state["key_column"]

    logger.info("[Nodo detect_duplicates] Buscando duplicados por columna '%s'", key_column)

    df = read_predial_excel(input_path, sheet_name=sheet_name, key_column=key_column)

    # Pandas marca como True toda aparición repetida después de la primera (`keep="first"`)
    duplicated_mask = df.duplicated(subset=[key_column], keep="first")
    duplicate_count = int(duplicated_mask.sum())
    duplicate_predial_numbers = list(dict.fromkeys(df.loc[duplicated_mask, key_column].tolist()))
    unique_rows = int(len(df) - duplicate_count)

    summary_msg = (
        f"[detect_duplicates] Duplicados={duplicate_count}, "
        f"unicos={unique_rows}, predios_repetidos={duplicate_predial_numbers}"
    )
    logger.info(
        "[Nodo detect_duplicates] Estado actualizado -> duplicate_count=%d | unique_rows=%d | repetidos=%s",
        duplicate_count,
        unique_rows,
        duplicate_predial_numbers,
    )

    return {
        "duplicate_count": duplicate_count,
        "duplicate_predial_numbers": duplicate_predial_numbers,
        "unique_rows": unique_rows,
        "execution_log": [summary_msg],
    }
