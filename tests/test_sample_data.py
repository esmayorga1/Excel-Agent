"""Pruebas del generador de datos prediales ficticios (`services/sample_data.py`)."""

from __future__ import annotations

from pathlib import Path

from excel_agent.services import (
    build_sample_predial_dataframe,
    get_sheet_names,
    read_predial_excel,
)


def test_sample_dataframe_contains_expected_duplicates_and_leading_zeros() -> None:
    df = build_sample_predial_dataframe()

    assert len(df) == 10
    assert df["numero_predial"].nunique() == 7
    assert int(df.duplicated(subset=["numero_predial"]).sum()) == 3
    # Todos los códigos tienen 30 dígitos y comienzan con cero
    assert all(len(code) == 30 and code.startswith("0") for code in df["numero_predial"])


def test_generate_sample_excel_creates_valid_workbook(sample_excel_path: Path) -> None:
    assert sample_excel_path.exists()
    assert get_sheet_names(sample_excel_path) == ["predios"]

    df = read_predial_excel(sample_excel_path)
    assert len(df) == 10
    assert df.loc[0, "numero_predial"] == "001000010002000300040005000601"
    assert df.loc[9, "numero_predial"] == "000000010000000200000003000004"
