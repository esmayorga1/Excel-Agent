"""Pruebas de integración del Grafo Agéntico Fase 2 (ToolNode, Autocorrección y Subgrafo)."""

from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage

from excel_agent.agent import (
    ExecutionPlan,
    build_agent_graph,
    build_agent_initial_state,
    export_agent_mermaid,
)
from excel_agent.agent.demo import ScriptedDemoLLM, create_demo_workspace


def test_agent_graph_direct_route_skips_tools(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    plan = ExecutionPlan(
        intent="Informar archivos cargados",
        route="direct",
        steps=["Responder directamente con el perfil del workspace."],
        direct_answer="Tienes 2 archivos cargados: predios_2025 y avaluos_2026.",
    )
    app = build_agent_graph(ws, llm=ScriptedDemoLLM(plan=plan, responses=[]))

    initial = build_agent_initial_state("¿Qué archivos tengo cargados?", ws.workspace_id)
    events = list(app.stream(initial, stream_mode="updates"))
    nodes_executed = [next(iter(e.keys())) for e in events]

    assert nodes_executed == ["profile_workspace", "planner", "responder"]
    final_state = app.invoke(initial)
    assert "predios_2025" in final_state["final_answer"]


def test_agent_graph_invokes_phase1_subgraph_and_verifies_output(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    plan = ExecutionPlan(
        intent="Depurar duplicados prediales en predios_2025",
        route="subgraph",
        steps=["Invocar el subgrafo determinista Fase 1."],
        target_file_alias="predios_2025",
        target_key_column="numero_predial",
    )
    app = build_agent_graph(ws, llm=ScriptedDemoLLM(plan=plan, responses=[]))

    initial = build_agent_initial_state("Depura predios_2025", ws.workspace_id)
    final_state = app.invoke(initial)

    assert final_state["plan_route"] == "subgraph"
    assert final_state["verification_passed"] is True
    assert final_state["subgraph_result"]["status"] == "completed"
    assert final_state["subgraph_result"]["output_rows"] == 7
    assert len(final_state["generated_files"]) == 1

    unchanged, errs = ws.verify_all_inputs_unchanged()
    assert unchanged is True and errs == []


def test_agent_graph_self_correction_loop_recovers_from_bad_sql(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    plan = ExecutionPlan(
        intent="Cruzar y comparar avalúos 2025 vs 2026",
        route="execute",
        steps=["Consultar incremento con SQL", "Exportar reporte Diff"],
    )
    llm = ScriptedDemoLLM(
        plan=plan,
        responses=[
            # Intento 1 fallido (columna inexistente)
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "t1",
                        "name": "query_excel_sql",
                        "args": {"sql": "SELECT columna_incorrecta FROM predios_2025"},
                    }
                ],
            ),
            AIMessage(content="Falló la primera consulta."),
            # Intento 2 corregido tras el retorno del verifier
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "t2",
                        "name": "compare_excel_files",
                        "args": {
                            "left_alias": "predios_2025",
                            "right_alias": "avaluos_2026",
                            "key_column": "numero_predial",
                            "output_filename": "diff_corregido.xlsx",
                        },
                    }
                ],
            ),
            AIMessage(content="Comparación generada tras corregir el error."),
        ],
    )
    app = build_agent_graph(ws, llm=llm)
    initial = build_agent_initial_state(
        "Compara 2025 y 2026", ws.workspace_id, max_retries=2
    )

    events = list(app.stream(initial, stream_mode="updates"))
    executed = [next(iter(e.keys())) for e in events]
    assert executed == [
        "profile_workspace",
        "planner",
        "executor",
        "tools",
        "executor",
        "verifier",  # Detecta el error de herramienta y dispara retry -> executor
        "executor",
        "tools",
        "executor",
        "verifier",  # Ahora pasa verificación
        "responder",
    ]

    last_verifier = [e["verifier"] for e in events if "verifier" in e][-1]
    assert last_verifier["verification_passed"] is True
    assert "diff_corregido.xlsx" in last_verifier["generated_files"]


def test_agent_graph_stops_after_max_retries_on_persistent_error(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    plan = ExecutionPlan(
        intent="Consulta con error persistente",
        route="execute",
        steps=["Intentar consulta SQL"],
    )
    llm = ScriptedDemoLLM(
        plan=plan,
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "e1", "name": "query_excel_sql", "args": {"sql": "SELECT x FROM predios_2025"}}],
            ),
            AIMessage(content="Error 1"),
            AIMessage(
                content="",
                tool_calls=[{"id": "e2", "name": "query_excel_sql", "args": {"sql": "SELECT y FROM predios_2025"}}],
            ),
            AIMessage(content="Error 2"),
        ],
    )
    app = build_agent_graph(ws, llm=llm)
    initial = build_agent_initial_state("Prueba límite reintentos", ws.workspace_id, max_retries=1)
    final_state = app.invoke(initial)

    assert final_state["retry_count"] == 1
    assert final_state["verification_passed"] is False
    assert final_state["needs_retry"] is False
    assert "Advertencias de verificación" in final_state["final_answer"]


def test_export_agent_mermaid_writes_full_topology(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    plan = ExecutionPlan(intent="Demo", route="direct", direct_answer="Ok")
    app = build_agent_graph(ws, llm=ScriptedDemoLLM(plan=plan, responses=[]))

    mermaid_path = tmp_path / "agent_graph_v2.mmd"
    code = export_agent_mermaid(app, output_path=mermaid_path)

    assert mermaid_path.exists()
    for token in (
        "profile_workspace",
        "planner",
        "predial_cleaning_subgraph",
        "executor",
        "tools",
        "verifier",
        "responder",
        "retry",
        "subgraph",
    ):
        assert token in code
