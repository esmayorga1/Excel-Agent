"""Pruebas de lectura/escritura segura de Excel (`services/excel_io.py`)."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from excel_agent.services import (
    compute_sha256,
    read_predial_excel,
    verify_key_column_is_text,
    write_predial_excel,
)


def test_write_and_verify_preserves_text_format_and_leading_zeros(
    sample_excel_path: Path,
    output_excel_path: Path,
) -> None:
    df = read_predial_excel(sample_excel_path)
    write_predial_excel(df, output_excel_path)

    is_text, errors = verify_key_column_is_text(output_excel_path)
    assert is_text is True
    assert errors == []

    reloaded = read_predial_excel(output_excel_path)
    assert reloaded["numero_predial"].tolist() == df["numero_predial"].tolist()


def test_verify_key_column_detects_numeric_cell_error(tmp_path: Path) -> None:
    bad_file = tmp_path / "mal_formato.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "predios"
    ws.append(["numero_predial", "municipio"])
    # Guardamos un número entero en lugar de texto '@' a propósito
    ws.append([123456789, "Bogotá D.C."])
    wb.save(bad_file)
    wb.close()

    is_text, errors = verify_key_column_is_text(bad_file)
    assert is_text is False
    assert len(errors) >= 1


def test_compute_sha256_detects_file_changes(tmp_path: Path) -> None:
    file_path = tmp_path / "prueba.txt"
    file_path.write_text("contenido original", encoding="utf-8")
    hash_before = compute_sha256(file_path)

    assert compute_sha256(file_path) == hash_before

    file_path.write_text("contenido alterado", encoding="utf-8")
    assert compute_sha256(file_path) != hash_before
