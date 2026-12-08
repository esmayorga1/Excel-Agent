"""Estado compartido y esquema de planificación estructurada para Excel Agent (Fases 2 y 3).

Conceptos clave de LangGraph en este módulo:
- `add_messages`: reducer nativo de LangGraph para `HumanMessage`, `AIMessage` y `ToolMessage`.
- `ExecutionPlan` (Pydantic): esquema de *Structured Output* con soporte de
  `requires_human_approval` para disparar `interrupt()` en operaciones sensibles.
- `domain_rules`: reglas persistentes del usuario cargadas desde `LangGraph Store`.
- `operator.add`: reducer acumulativo para la bitácora `execution_log`.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class ExecutionPlan(BaseModel):
    """Plan estructurado producido por el LLM Planner antes de actuar."""

    intent: str = Field(
        description="Resumen breve de la intención detectada en la solicitud del usuario."
    )
    route: Literal["direct", "subgraph", "execute"] = Field(
        description=(
            "'direct' si se responde solo con el esquema del workspace sin ejecutar herramientas; "
            "'subgraph' si el usuario pide específicamente depurar duplicados prediales estándar "
            "en un único archivo (reutilizando el subgrafo de Fase 1); "
            "'execute' para análisis SQL, cruces, comparaciones/diff, filtros o generación de Excel."
        )
    )
    steps: list[str] = Field(
        default_factory=list,
        description="Lista ordenada y concisa de pasos que el agente seguirá.",
    )
    requires_human_approval: bool = Field(
        default=False,
        description=(
            "True cuando el plan implica una acción de alto impacto (depuración masiva, "
            "cruce/diff oficial o generación de nuevos archivos Excel que requieren visto bueno)."
        ),
    )
    approval_reason: str | None = Field(
        default=None,
        description="Motivo claro para mostrar al usuario cuando requires_human_approval=True.",
    )
    target_file_alias: str | None = Field(
        default=None,
        description="Alias del archivo objetivo cuando route='subgraph'.",
    )
    target_key_column: str | None = Field(
        default="numero_predial",
        description="Columna llave a depurar cuando route='subgraph'.",
    )
    direct_answer: str | None = Field(
        default=None,
        description="Respuesta directa al usuario cuando route='direct'.",
    )


class AgentGraphState(TypedDict, total=False):
    """Estado compartido del grafo agéntico de Excel Agent."""

    # Conversación con el usuario y llamadas/respuestas de herramientas
    messages: Annotated[list[AnyMessage], add_messages]

    # Contexto del workspace multi-archivo y reglas de negocio (Store)
    workspace_id: str
    workspace_context: str
    sql_tables: dict[str, str]
    initial_output_filenames: list[str]
    domain_rules: list[str]

    # Planificación estructurada
    plan: dict[str, Any]
    plan_route: Literal["direct", "subgraph", "execute"]
    plan_steps: list[str]

    # Control Human-in-the-Loop (interrupt / Command)
    human_decision: Literal["not_required", "approved", "rejected", "modified"]
    human_feedback: str

    # Resultados de subgrafo Fase 1 y artefactos generados
    subgraph_result: dict[str, Any]
    generated_files: list[str]

    # Verificación determinista y control de ciclo de autocorrección
    verification_passed: bool
    verification_errors: list[str]
    needs_retry: bool
    retry_count: int
    max_retries: int

    # Respuesta final y trazabilidad
    final_answer: str
    execution_log: Annotated[list[str], operator.add]


def build_agent_initial_state(
    user_request: str,
    workspace_id: str,
    max_retries: int = 2,
) -> AgentGraphState:
    """Crea el estado inicial para invocar o hacer stream del grafo agéntico."""
    return {
        "messages": [HumanMessage(content=user_request)],
        "workspace_id": workspace_id,
        "domain_rules": [],
        "human_decision": "not_required",
        "human_feedback": "",
        "generated_files": [],
        "verification_errors": [],
        "needs_retry": False,
        "retry_count": 0,
        "max_retries": max_retries,
        "execution_log": [],
    }
