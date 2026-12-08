"""Pruebas de integración del grafo LangGraph (`invoke`, `stream`, rutas y Mermaid)."""

from __future__ import annotations

from pathlib import Path

from excel_agent.graph import export_mermaid_diagram
from excel_agent.main import run_with_invoke, run_with_stream
from excel_agent.services import compute_sha256, read_predial_excel, verify_key_column_is_text
from excel_agent.state import build_initial_state


def test_graph_invoke_success_and_original_file_untouched(
    compiled_graph,
    sample_excel_path: Path,
    output_excel_path: Path,
) -> None:
    sha_before = compute_sha256(sample_excel_path)
    initial_state = build_initial_state(sample_excel_path, output_excel_path)

    final_state = run_with_invoke(compiled_graph, initial_state)

    assert final_state["status"] == "completed"
    assert final_state["validation_passed"] is True
    assert final_state["original_unchanged"] is True
    assert final_state["key_column_is_text"] is True
    assert final_state["total_rows"] == 10
    assert final_state["duplicate_count"] == 3
    assert final_state["output_rows"] == 7
    # Verifica el reducer acumulativo `operator.add` en execution_log (5 nodos ejecutados)
    assert len(final_state["execution_log"]) == 5

    # Comprobación independiente en disco: archivo original intacto y salida limpia en texto
    assert compute_sha256(sample_excel_path) == sha_before
    clean_df = read_predial_excel(output_excel_path)
    assert len(clean_df) == 7
    assert int(clean_df.duplicated(subset=["numero_predial"]).sum()) == 0
    is_text, errors = verify_key_column_is_text(output_excel_path)
    assert is_text is True and errors == []


def test_graph_stream_emits_expected_node_sequence(
    compiled_graph,
    sample_excel_path: Path,
    output_excel_path: Path,
) -> None:
    initial_state = build_initial_state(sample_excel_path, output_excel_path)
    events = run_with_stream(compiled_graph, initial_state)

    executed_nodes = [next(iter(event.keys())) for event in events]
    assert executed_nodes == [
        "inspect_excel",
        "detect_duplicates",
        "generate_clean_excel",
        "validate_results",
        "finalize_success",
    ]


def test_graph_conditional_edge_routes_to_failure_on_controlled_error(
    compiled_graph,
    sample_excel_path: Path,
    output_excel_path: Path,
) -> None:
    sha_before = compute_sha256(sample_excel_path)
    initial_state = build_initial_state(
        input_path=sample_excel_path,
        output_path=output_excel_path,
        min_expected_rows=50,  # Escenario de fallo controlado
    )

    events = run_with_stream(compiled_graph, initial_state)
    executed_nodes = [next(iter(event.keys())) for event in events]
    assert executed_nodes == [
        "inspect_excel",
        "detect_duplicates",
        "generate_clean_excel",
        "validate_results",
        "finalize_failure",
    ]

    final_state = run_with_invoke(compiled_graph, initial_state)
    assert final_state["validation_passed"] is False
    assert final_state["status"] == "failed"
    assert final_state["original_unchanged"] is True
    assert len(final_state["validation_errors"]) == 1
    assert compute_sha256(sample_excel_path) == sha_before


def test_export_mermaid_diagram_contains_nodes_and_branches(
    compiled_graph,
    tmp_path: Path,
) -> None:
    mermaid_file = tmp_path / "graph.mmd"
    mermaid_text = export_mermaid_diagram(compiled_graph, output_path=mermaid_file)

    assert mermaid_file.exists()
    for token in (
        "inspect_excel",
        "detect_duplicates",
        "generate_clean_excel",
        "validate_results",
        "finalize_success",
        "finalize_failure",
        "success",
        "failure",
    ):
        assert token in mermaid_text
