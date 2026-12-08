"""Pruebas del perfilador automático de Excel y auto-protección de columnas texto."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from excel_agent.services import (
    detect_protected_text_columns,
    format_workspace_profile_for_llm,
    profile_excel_file,
    read_sheet_safely,
)


def test_profile_predial_excel_detects_protected_columns_and_duplicates(
    sample_excel_path: Path,
) -> None:
    profile = profile_excel_file(sample_excel_path, alias="predios_2025")

    assert profile["alias"] == "predios_2025"
    assert profile["sheet_names"] == ["predios"]
    assert len(profile["sha256"]) == 64

    sheet = profile["sheets"][0]
    assert sheet["row_count"] == 10
    assert sheet["column_count"] == 7
    assert "numero_predial" in sheet["protected_text_columns"]
    assert "matricula_inmobiliaria" in sheet["protected_text_columns"]
    assert sheet["duplicate_counts_on_id_columns"] == {
        "numero_predial": 3,
        "matricula_inmobiliaria": 3,
    }
    assert len(sheet["preview_rows"]) == 3


def test_profiler_detects_leading_zeros_even_without_id_keyword(tmp_path: Path) -> None:
    multi_sheet_file = tmp_path / "multisheet.xlsx"
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "clientes"
    ws1.append(["referencia_interna", "nombre", "saldo"])
    c = ws1.cell(row=2, column=1, value="00045123")
    c.number_format = "@"
    ws1.cell(row=2, column=2, value="Empresa Alfa")
    ws1.cell(row=2, column=3, value=150000)

    ws2 = wb.create_sheet("resumen")
    ws2.append(["categoria", "total"])
    ws2.append(["A", 10])
    wb.save(multi_sheet_file)
    wb.close()

    protected = detect_protected_text_columns(multi_sheet_file, "clientes")
    assert "referencia_interna" in protected

    df = read_sheet_safely(multi_sheet_file, "clientes")
    assert df.loc[0, "referencia_interna"] == "00045123"

    profile = profile_excel_file(multi_sheet_file)
    assert profile["sheet_names"] == ["clientes", "resumen"]
    llm_summary = format_workspace_profile_for_llm([profile])
    assert "clientes" in llm_summary
    assert "resumen" in llm_summary
    assert "referencia_interna" in llm_summary
