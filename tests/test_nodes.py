"""Pruebas unitarias de los nodos y la función de enrutamiento condicional."""

from __future__ import annotations

from pathlib import Path

import pytest

from excel_agent.graph import route_validation
from excel_agent.nodes import (
    detect_duplicates,
    finalize_failure,
    finalize_success,
    generate_clean_excel,
    inspect_excel,
    validate_results,
)
from excel_agent.state import build_initial_state


def test_inspect_and_detect_duplicates_nodes(
    sample_excel_path: Path,
    output_excel_path: Path,
) -> None:
    state = build_initial_state(sample_excel_path, output_excel_path)

    inspect_diff = inspect_excel(state)
    assert inspect_diff["total_rows"] == 10
    assert inspect_diff["available_sheets"] == ["predios"]
    assert "numero_predial" in inspect_diff["columns"]
    assert len(inspect_diff["original_sha256"]) == 64

    state.update(inspect_diff)
    dup_diff = detect_duplicates(state)
    assert dup_diff["duplicate_count"] == 3
    assert dup_diff["unique_rows"] == 7
    assert dup_diff["duplicate_predial_numbers"] == [
        "001000010002000300040005000601",
        "000050010000000100020000000099",
    ]


def test_generate_clean_excel_refuses_to_overwrite_original(sample_excel_path: Path) -> None:
    state = build_initial_state(
        input_path=sample_excel_path,
        output_path=sample_excel_path,  # Mismo archivo: debe bloquearse
    )
    with pytest.raises(ValueError, match="no puede ser igual"):
        generate_clean_excel(state)


def test_validate_results_and_finalize_nodes(
    sample_excel_path: Path,
    output_excel_path: Path,
) -> None:
    state = build_initial_state(sample_excel_path, output_excel_path)
    state.update(inspect_excel(state))
    state.update(detect_duplicates(state))
    state.update(generate_clean_excel(state))

    val_diff = validate_results(state)
    assert val_diff["validation_passed"] is True
    assert val_diff["original_unchanged"] is True
    assert val_diff["key_column_is_text"] is True
    assert val_diff["validation_errors"] == []

    state.update(val_diff)
    assert finalize_success(state)["status"] == "completed"


def test_route_validation_branches() -> None:
    assert route_validation({"validation_passed": True}) == "success"
    assert route_validation({"validation_passed": False}) == "failure"
    assert route_validation({}) == "failure"

    failure_diff = finalize_failure({"validation_errors": ["Error de prueba"]})
    assert failure_diff["status"] == "failed"
    assert "Error de prueba" in failure_diff["summary"]
