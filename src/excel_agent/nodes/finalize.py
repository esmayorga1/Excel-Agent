"""Nodos terminales para las dos ramas de la conexión condicional."""

from __future__ import annotations

import logging

from excel_agent.state import ExcelAgentState

logger = logging.getLogger("excel_agent.nodes.finalize")


def finalize_success(state: ExcelAgentState) -> dict:
    """Rama exitosa: confirma la depuración y cierra el estado como `completed`."""
    summary = (
        f"Proceso completado con éxito: {state.get('total_rows', 0)} filas iniciales -> "
        f"{state.get('output_rows', 0)} predios únicos "
        f"({state.get('duplicate_count', 0)} duplicados eliminados). "
        f"Archivo original intacto y números prediales conservados como texto."
    )
    logger.info("[Nodo finalize_success] %s", summary)

    return {
        "status": "completed",
        "summary": summary,
        "execution_log": [f"[finalize_success] status=completed"],
    }


def finalize_failure(state: ExcelAgentState) -> dict:
    """Rama de fallo: registra los errores detectados y cierra el estado como `failed`."""
    errors = state.get("validation_errors", [])
    detail = "; ".join(errors) if errors else "Error de validación no especificado."
    summary = f"Validación fallida ({len(errors)} error/es): {detail}"

    logger.warning("[Nodo finalize_failure] %s", summary)

    return {
        "status": "failed",
        "summary": summary,
        "execution_log": [f"[finalize_failure] status=failed | {detail}"],
    }
