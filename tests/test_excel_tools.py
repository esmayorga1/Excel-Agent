"""Pruebas de las herramientas tipadas `@tool` preparadas para `ToolNode` de LangGraph."""

from __future__ import annotations

import json
from pathlib import Path

from excel_agent.services import ExcelWorkspace
from excel_agent.tools import create_workspace_tools


def test_workspace_tools_execute_and_return_structured_json(
    tmp_path: Path,
    sample_excel_path: Path,
) -> None:
    ws = ExcelWorkspace("test_tools", base_dir=tmp_path / "workspaces")
    ws.register_input_file(sample_excel_path, alias="predios_2025")

    tools_by_name = {t.name: t for t in create_workspace_tools(ws)}
    assert set(tools_by_name.keys()) == {
        "list_workspace_files",
        "query_excel_sql",
        "export_query_to_excel",
        "compare_excel_files",
        "join_excel_files",
        "deduplicate_excel_file",
    }

    listed = json.loads(tools_by_name["list_workspace_files"].invoke({}))
    assert listed["ok"] is True
    assert "predios_2025" in listed["sql_tables"]

    sql_ok = json.loads(
        tools_by_name["query_excel_sql"].invoke(
            {"sql": "SELECT COUNT(DISTINCT numero_predial) AS unicos FROM predios_2025"}
        )
    )
    assert sql_ok["ok"] is True
    assert sql_ok["rows"][0]["unicos"] == 7

    # Error controlado (columna inexistente) -> devuelve ok=False sin lanzar excepción
    sql_err = json.loads(
        tools_by_name["query_excel_sql"].invoke(
            {"sql": "SELECT columna_fantasma FROM predios_2025"}
        )
    )
    assert sql_err["ok"] is False
    assert "columna_fantasma" in sql_err["error"]

    dedup = json.loads(
        tools_by_name["deduplicate_excel_file"].invoke(
            {"file_alias": "predios_2025", "key_column": "numero_predial"}
        )
    )
    assert dedup["ok"] is True
    assert dedup["duplicate_count"] == 3
    assert dedup["unique_rows"] == 7
