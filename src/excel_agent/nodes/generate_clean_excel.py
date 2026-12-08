"""Nodo 3: Generación del archivo Excel depurado sin modificar el original."""

from __future__ import annotations

import logging
from pathlib import Path

from excel_agent.services import read_predial_excel, write_predial_excel
from excel_agent.state import ExcelAgentState

logger = logging.getLogger("excel_agent.nodes.generate_clean_excel")


def generate_clean_excel(state: ExcelAgentState) -> dict:
    """Elimina duplicados con Pandas y guarda un archivo nuevo con OpenPyXL."""
    input_path = Path(state["input_path"])
    output_path = Path(state["output_path"])
    sheet_name = state["sheet_name"]
    key_column = state["key_column"]

    # Protección explícita para garantizar que nunca se sobrescriba el archivo original
    if input_path.resolve() == output_path.resolve():
        raise ValueError(
            "La ruta de salida no puede ser igual a la ruta de entrada; "
            "el archivo original no debe modificarse."
        )

    logger.info("[Nodo generate_clean_excel] Generando archivo depurado en: %s", output_path.name)

    df = read_predial_excel(input_path, sheet_name=sheet_name, key_column=key_column)
    clean_df = df.drop_duplicates(subset=[key_column], keep="first").reset_index(drop=True)

    write_predial_excel(
        df=clean_df,
        output_path=output_path,
        sheet_name=sheet_name,
        key_column=key_column,
    )

    output_rows = int(len(clean_df))
    summary_msg = (
        f"[generate_clean_excel] Archivo creado='{output_path.name}', filas_escritas={output_rows}"
    )
    logger.info(
        "[Nodo generate_clean_excel] Estado actualizado -> output_created=True | output_rows=%d",
        output_rows,
    )

    return {
        "output_created": True,
        "output_rows": output_rows,
        "execution_log": [summary_msg],
    }
