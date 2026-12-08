"""Nodo 4: Validación integral de los resultados generados."""

from __future__ import annotations

import logging
from pathlib import Path

from excel_agent.services import (
    compute_sha256,
    read_predial_excel,
    verify_key_column_is_text,
)
from excel_agent.state import ExcelAgentState

logger = logging.getLogger("excel_agent.nodes.validate_results")


def validate_results(state: ExcelAgentState) -> dict:
    """Ejecuta validaciones de integridad, unicidad, formato texto e inmutabilidad.

    El booleano `validation_passed` que devuelve este nodo será leído después
    por la conexión condicional (`Conditional Edge`) para decidir si el grafo
    toma el camino de éxito o el de fallo.
    """
    input_path = Path(state["input_path"])
    output_path = Path(state["output_path"])
    sheet_name = state["sheet_name"]
    key_column = state["key_column"]
    expected_unique_rows = state.get("unique_rows", 0)
    min_expected_rows = state.get("min_expected_rows", 1)
    original_sha256 = state.get("original_sha256", "")

    logger.info("[Nodo validate_results] Validando archivo depurado e integridad del original")

    errors: list[str] = []

    # 1. Verificar que el archivo original NO haya cambiado (Python hashlib)
    current_original_sha256 = compute_sha256(input_path)
    original_unchanged = current_original_sha256 == original_sha256
    if not original_unchanged:
        errors.append("El archivo Excel original fue modificado durante el proceso.")

    # 2. Verificar existencia del archivo de salida
    actual_output_rows = 0
    key_column_is_text = False
    if not output_path.exists():
        errors.append(f"El archivo depurado no existe en {output_path}.")
    else:
        # 3. Verificar con Pandas cantidad de filas y ausencia de duplicados
        out_df = read_predial_excel(output_path, sheet_name=sheet_name, key_column=key_column)
        actual_output_rows = int(len(out_df))

        remaining_duplicates = int(out_df.duplicated(subset=[key_column]).sum())
        if remaining_duplicates > 0:
            errors.append(
                f"El archivo depurado todavía contiene {remaining_duplicates} duplicados."
            )

        if actual_output_rows != expected_unique_rows:
            errors.append(
                f"Inconsistencia de filas: se esperaban {expected_unique_rows} "
                f"registros únicos, pero la salida tiene {actual_output_rows}."
            )

        # 4. Verificar regla de negocio (útil también para escenario de fallo controlado)
        if actual_output_rows < min_expected_rows:
            errors.append(
                f"Regla de negocio incumplida: se esperaban al menos {min_expected_rows} "
                f"predios únicos, pero solo se obtuvieron {actual_output_rows}."
            )

        # 5. Verificar con OpenPyXL que la columna llave esté en formato texto '@'
        key_column_is_text, text_errors = verify_key_column_is_text(
            output_path, sheet_name=sheet_name, key_column=key_column
        )
        errors.extend(text_errors)

    validation_passed = len(errors) == 0
    summary_msg = (
        f"[validate_results] validation_passed={validation_passed}, "
        f"original_unchanged={original_unchanged}, "
        f"key_column_is_text={key_column_is_text}, errores={len(errors)}"
    )
    logger.info(
        "[Nodo validate_results] Estado actualizado -> validation_passed=%s | "
        "original_unchanged=%s | key_column_is_text=%s | errores=%s",
        validation_passed,
        original_unchanged,
        key_column_is_text,
        errors,
    )

    return {
        "original_unchanged": original_unchanged,
        "key_column_is_text": key_column_is_text,
        "output_rows": actual_output_rows,
        "validation_passed": validation_passed,
        "validation_errors": errors,
        "execution_log": [summary_msg],
    }
