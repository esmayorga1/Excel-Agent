"""Construcción, compilación y exportación Mermaid del grafo de Excel Agent.

Conceptos de LangGraph aplicados directamente en este archivo:
- `StateGraph`: constructor del grafo parametrizado con `ExcelAgentState`.
- `add_node`: registra cada función de Python como un nodo con nombre.
- `START` / `END`: marcadores especiales que indican dónde inicia y termina el flujo.
- `add_edge`: conexión fija (después del nodo A, siempre va el nodo B).
- `add_conditional_edges`: conexión dinámica gobernada por `route_validation`.
- `compile()`: valida la topología del grafo y produce un objeto ejecutable que
  expone `.invoke()`, `.stream()` y `.get_graph().draw_mermaid()`.
"""

from __future__ import annotations

from pathlib import Path

from langgraph.graph import END, START, StateGraph

from excel_agent.config import DEFAULT_MERMAID_FILE
from excel_agent.graph.routing import route_validation
from excel_agent.nodes import (
    detect_duplicates,
    finalize_failure,
    finalize_success,
    generate_clean_excel,
    inspect_excel,
    validate_results,
)
from excel_agent.state import ExcelAgentState


def build_excel_graph():
    """Construye y compila el StateGraph de la Fase 1 de Excel Agent."""
    # 1. Crear el constructor del grafo indicando el esquema del estado compartido
    workflow = StateGraph(ExcelAgentState)

    # 2. Registrar los nodos (nombre_en_el_grafo, función_python)
    workflow.add_node("inspect_excel", inspect_excel)
    workflow.add_node("detect_duplicates", detect_duplicates)
    workflow.add_node("generate_clean_excel", generate_clean_excel)
    workflow.add_node("validate_results", validate_results)
    workflow.add_node("finalize_success", finalize_success)
    workflow.add_node("finalize_failure", finalize_failure)

    # 3. Conectar aristas fijas (`Edge`) desde START hasta la validación
    workflow.add_edge(START, "inspect_excel")
    workflow.add_edge("inspect_excel", "detect_duplicates")
    workflow.add_edge("detect_duplicates", "generate_clean_excel")
    workflow.add_edge("generate_clean_excel", "validate_results")

    # 4. Conectar arista condicional (`Conditional Edge`) según `route_validation`
    workflow.add_conditional_edges(
        "validate_results",
        route_validation,
        {
            "success": "finalize_success",
            "failure": "finalize_failure",
        },
    )

    # 5. Conectar ambos nodos terminales hacia END
    workflow.add_edge("finalize_success", END)
    workflow.add_edge("finalize_failure", END)

    # 6. Compilar el grafo para hacerlo ejecutable
    return workflow.compile()


def export_mermaid_diagram(
    compiled_graph,
    output_path: Path = DEFAULT_MERMAID_FILE,
) -> str:
    """Genera el código Mermaid del grafo compilado y lo guarda en disco."""
    mermaid_code: str = compiled_graph.get_graph().draw_mermaid()
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(mermaid_code, encoding="utf-8")
    return mermaid_code
