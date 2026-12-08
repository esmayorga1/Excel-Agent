"""Función de enrutamiento para la conexión condicional (`Conditional Edge`).

En LangGraph, una función de enrutamiento lee el `State` actual después de un
nodo y devuelve una etiqueta (string) que indica qué camino debe tomar el grafo.
IMPORTANTE: una función de enrutamiento NO modifica el estado; solo decide la ruta.
"""

from __future__ import annotations

import logging
from typing import Literal

from excel_agent.state import ExcelAgentState

logger = logging.getLogger("excel_agent.graph.routing")


def route_validation(state: ExcelAgentState) -> Literal["success", "failure"]:
    """Decide la rama siguiente según el resultado de `validate_results`."""
    if state.get("validation_passed", False):
        logger.info("[Conditional Edge route_validation] Validación exitosa -> rama 'success'")
        return "success"

    logger.warning("[Conditional Edge route_validation] Validación fallida -> rama 'failure'")
    return "failure"
