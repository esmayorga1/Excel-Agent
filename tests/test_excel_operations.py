"""Pruebas de operaciones seguras sobre múltiples Excel (DuckDB SQL, Diff, Join, Exportación)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from excel_agent.services import (
    ExcelWorkspace,
    compare_excel_sheets,
    deduplicate_workspace_sheet,
    export_sql_to_excel,
    join_excel_sheets,
    query_workspace_sql,
    validate_readonly_sql,
    verify_key_column_is_text,
    write_predial_excel,
)


@pytest.fixture
def two_file_workspace(tmp_path: Path, sample_excel_path: Path) -> ExcelWorkspace:
    """Workspace aislado con dos archivos Excel prediales (2025 y 2026)."""
    file_2026 = tmp_path / "avaluos_2026.xlsx"
    df_2026 = pd.DataFrame(
        [
            {
                "numero_predial": "001000010002000300040005000601",
                "municipio": "Bogotá D.C.",
                "avaluo_catastral_cop": 285000000,
                "propietario": "Ana María Gómez",
            },
            {
                "numero_predial": "001000010002000300040005000602",
                "municipio": "Chía",
                "avaluo_catastral_cop": 540000000,
                "propietario": "Carlos Eduardo Ruiz",
            },
            {
                "numero_predial": "000050010000000100020000000099",
                "municipio": "Zipaquirá",
                "avaluo_catastral_cop": 178000000,
                "propietario": "Lucía Fernanda Torres",
            },
            {
                "numero_predial": "009999990000000100000002000003",
                "municipio": "Tenjo",
                "avaluo_catastral_cop": 310000000,
                "propietario": "Sofía Herrera",
            },
        ]
    )
    write_predial_excel(df_2026, file_2026, sheet_name="predios")

    ws = ExcelWorkspace("test_ops", base_dir=tmp_path / "workspaces")
    ws.register_input_file(sample_excel_path, alias="predios_2025")
    ws.register_input_file(file_2026, alias="avaluos_2026")
    return ws


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "DROP TABLE predios_2025",
        "DELETE FROM predios_2025",
        "INSERT INTO predios_2025 VALUES (1)",
        "SELECT * FROM predios_2025; DROP TABLE predios_2025",
        "SELECT * FROM read_csv_auto('C:/secret.csv')",
        "COPY (SELECT 1) TO 'out.csv'",
        "PRAGMA version",
    ],
)
def test_validate_readonly_sql_blocks_dangerous_statements(bad_sql: str) -> None:
    with pytest.raises(ValueError):
        validate_readonly_sql(bad_sql)


def test_query_workspace_sql_joins_two_excel_files(two_file_workspace: ExcelWorkspace) -> None:
    res = query_workspace_sql(
        two_file_workspace,
        sql=(
            "SELECT DISTINCT p.numero_predial, p.municipio, "
            "(a.avaluo_catastral_cop - p.avaluo_catastral_cop) AS incremento "
            "FROM predios_2025 p INNER JOIN avaluos_2026 a "
            "ON p.numero_predial = a.numero_predial "
            "ORDER BY incremento DESC"
        ),
    )

    assert res["total_rows"] == 3
    assert res["rows"][0]["numero_predial"] == "001000010002000300040005000601"
    assert res["rows"][0]["incremento"] == 40000000
    assert res["rows"][1]["incremento"] == 30000000
    assert res["rows"][2]["incremento"] == 0


def test_export_sql_to_excel_preserves_text_format(two_file_workspace: ExcelWorkspace) -> None:
    exported = export_sql_to_excel(
        two_file_workspace,
        sql="SELECT DISTINCT numero_predial, municipio FROM predios_2025",
        output_filename="municipios_unicos.xlsx",
    )

    assert exported["rows_exported"] == 7
    assert exported["sheets"] == ["resultado", "Resumen_Consulta"]

    is_text, errs = verify_key_column_is_text(
        Path(exported["output_path"]), sheet_name="resultado", key_column="numero_predial"
    )
    assert is_text is True and errs == []


def test_compare_excel_sheets_detects_added_removed_and_modified_cells(
    two_file_workspace: ExcelWorkspace,
) -> None:
    diff = compare_excel_sheets(
        two_file_workspace,
        left_alias="predios_2025",
        right_alias="avaluos_2026",
        key_column="numero_predial",
        output_filename="diff_predios.xlsx",
    )

    assert diff["only_in_left_count"] == 4
    assert diff["only_in_right_count"] == 1
    assert diff["modified_records_count"] == 2
    assert diff["modified_cells_count"] == 2
    assert diff["unchanged_records_count"] == 1
    assert diff["output_filename"] == "diff_predios.xlsx"

    is_text, errs = verify_key_column_is_text(
        Path(diff["output_path"]), sheet_name="Celdas_Modificadas", key_column="numero_predial"
    )
    assert is_text is True and errs == []


def test_join_and_deduplicate_operations_keep_inputs_unchanged(
    two_file_workspace: ExcelWorkspace,
) -> None:
    joined = join_excel_sheets(
        two_file_workspace,
        left_alias="predios_2025",
        right_alias="avaluos_2026",
        key_column="numero_predial",
        how="inner",
        output_filename="cruce_inner.xlsx",
    )
    assert joined["matched_both"] == 6  # predios_2025 tiene duplicados antes de depurar
    assert joined["output_filename"] == "cruce_inner.xlsx"

    dedup = deduplicate_workspace_sheet(
        two_file_workspace,
        file_alias="predios_2025",
        key_column="numero_predial",
    )
    assert dedup["initial_rows"] == 10
    assert dedup["duplicate_count"] == 3
    assert dedup["unique_rows"] == 7

    unchanged, errs = two_file_workspace.verify_all_inputs_unchanged()
    assert unchanged is True and errs == []
