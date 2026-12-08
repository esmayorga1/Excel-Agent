"""Punto de entrada educativo de Excel Agent (Fase 1).

Demuestra tres formas prácticas de trabajar con el grafo compilado de LangGraph:
1. `invoke()` en escenario exitoso (devuelve directamente el estado final).
2. `stream(stream_mode="updates")` para ver qué campos cambia cada nodo en vivo.
3. `invoke()` en un escenario de fallo controlado (`min_expected_rows=50`) para
   comprobar el desvío automático por la conexión condicional (`finalize_failure`).
"""

from __future__ import annotations

from pathlib import Path

from excel_agent.config import (
    DEFAULT_INPUT_FILE,
    DEFAULT_MERMAID_FILE,
    DEFAULT_OUTPUT_FILE,
    OUTPUT_DIR,
    configure_logging,
)
from excel_agent.graph import build_excel_graph, export_mermaid_diagram
from excel_agent.services import generate_sample_predial_excel
from excel_agent.state import ExcelAgentState, build_initial_state


def run_with_invoke(
    compiled_graph,
    initial_state: ExcelAgentState,
) -> ExcelAgentState:
    """Ejecuta todo el grafo de principio a fin y retorna el estado final completo."""
    return compiled_graph.invoke(initial_state)


def run_with_stream(
    compiled_graph,
    initial_state: ExcelAgentState,
) -> list[dict]:
    """Ejecuta el grafo paso a paso y captura los cambios emitidos por cada nodo."""
    events: list[dict] = []
    for event in compiled_graph.stream(initial_state, stream_mode="updates"):
        events.append(event)
    return events


def main() -> None:
    """Orquesta la demostración completa de la Fase 1 en consola."""
    configure_logging()

    # 1. Asegurar el archivo Excel de prueba sin modificarlo luego en el flujo
    input_path: Path = generate_sample_predial_excel(DEFAULT_INPUT_FILE)

    # 2. Construir y compilar el grafo de LangGraph
    app = build_excel_graph()

    # 3. Exportar la representación Mermaid generada por LangGraph
    mermaid_code = export_mermaid_diagram(app, DEFAULT_MERMAID_FILE)
    print("\n=== DIAGRAMA MERMAID GENERADO POR LANGGRAPH ===")
    print(mermaid_code.strip())

    # 4. Demo A: ejecución con invoke() (escenario exitoso)
    print("\n=== DEMO 1: invoke() — ESCENARIO EXITOSO ===")
    success_state = build_initial_state(
        input_path=input_path,
        output_path=DEFAULT_OUTPUT_FILE,
        min_expected_rows=1,
    )
    final_success = run_with_invoke(app, success_state)
    print(f"Estado final -> status={final_success['status']!r} | summary={final_success['summary']}")

    # 5. Demo B: ejecución con stream() (observando cambios por nodo)
    print("\n=== DEMO 2: stream(stream_mode='updates') — CAMBIOS NODO POR NODO ===")
    stream_output_file = OUTPUT_DIR / "predios_depurados_stream.xlsx"
    stream_state = build_initial_state(
        input_path=input_path,
        output_path=stream_output_file,
        min_expected_rows=1,
    )
    events = run_with_stream(app, stream_state)
    for step_idx, event in enumerate(events, start=1):
        for node_name, node_diff in event.items():
            visible_diff = {k: v for k, v in node_diff.items() if k != "execution_log"}
            print(f"  Paso {step_idx} [{node_name}] actualizó -> {visible_diff}")

    # 6. Demo C: escenario de fallo controlado (Conditional Edge -> finalize_failure)
    print("\n=== DEMO 3: invoke() — FALLO CONTROLADO (min_expected_rows=50) ===")
    failure_output_file = OUTPUT_DIR / "predios_depurados_fallo_controlado.xlsx"
    failure_state = build_initial_state(
        input_path=input_path,
        output_path=failure_output_file,
        min_expected_rows=50,
    )
    final_failure = run_with_invoke(app, failure_state)
    print(f"Estado final -> status={final_failure['status']!r} | summary={final_failure['summary']}")


if __name__ == "__main__":
    main()
