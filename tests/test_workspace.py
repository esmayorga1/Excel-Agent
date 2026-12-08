"""Pruebas del gestor de Workspace multi-archivo (`services/workspace.py`)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from excel_agent.services import ExcelWorkspace, write_predial_excel


def test_workspace_registers_multiple_files_and_verifies_immutability(
    tmp_path: Path,
    sample_excel_path: Path,
) -> None:
    second_file = tmp_path / "avaluos_2026.xlsx"
    df_2026 = pd.DataFrame(
        [
            {
                "numero_predial": "001000010002000300040005000601",
                "avaluo_2026_cop": 270000000,
                "estado": "Actualizado",
            },
            {
                "numero_predial": "001000010002000300040005000602",
                "avaluo_2026_cop": 540000000,
                "estado": "Actualizado",
            },
        ]
    )
    write_predial_excel(df_2026, second_file, sheet_name="avaluos_2026")

    ws = ExcelWorkspace("sesion_demo", base_dir=tmp_path / "workspaces")
    reg1 = ws.register_input_file(sample_excel_path, alias="predios_2025")
    reg2 = ws.register_input_file(second_file, alias="avaluos_2026")

    assert len(ws.list_input_files()) == 2
    assert ws.get_input_file("predios_2025")["sha256"] == reg1["sha256"]
    assert ws.get_input_file("avaluos_2026")["sha256"] == reg2["sha256"]

    unchanged, errors = ws.verify_all_inputs_unchanged()
    assert unchanged is True
    assert errors == []

    summary = ws.get_llm_context_summary()
    assert "predios_2025" in summary
    assert "avaluos_2026" in summary


def test_workspace_versions_outputs_and_blocks_writing_outside_outputs(
    tmp_path: Path,
    sample_excel_path: Path,
) -> None:
    ws = ExcelWorkspace("sesion_versiones", base_dir=tmp_path / "workspaces")
    ws.register_input_file(sample_excel_path, alias="predios")

    out_v1 = ws.allocate_output_path("resultado.xlsx")
    assert out_v1.name == "resultado.xlsx"
    df = pd.DataFrame([{"numero_predial": "001000010002000300040005000601", "valor": 1}])
    write_predial_excel(df, out_v1)
    ws.register_output_file(out_v1, description="Primera versión")

    # La segunda asignación del mismo nombre se versiona automáticamente
    out_v2 = ws.allocate_output_path("resultado.xlsx")
    assert out_v2.name == "resultado_v2.xlsx"

    # Registrar un archivo fuera de outputs/ debe fallar
    with pytest.raises(ValueError, match="outputs/"):
        ws.register_output_file(sample_excel_path, description="Intento inválido")
