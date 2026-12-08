"""Herramientas tipadas (`@tool`) listas para el `ToolNode` de LangGraph.

Diseño clave de seguridad y ergonomía para LLMs:
- Cada herramienta está vinculada por clausura a un `ExcelWorkspace` concreto.
- El LLM NUNCA manipula rutas del sistema de archivos (`C:/...`); únicamente pasa
  alias lógicos (`predios_2025`), nombres de columnas, SQL de solo lectura y
  nombres de salida.
- Si ocurre un error (p. ej. columna inexistente o SQL mal escrito), la herramienta
  devuelve un JSON con `{"ok": false, "error": "..."}` para que el nodo
  `verifier` de LangGraph active el ciclo de autocorrección en lugar de romper el proceso.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import BaseTool, tool

from excel_agent.services.excel_operations import (
    compare_excel_sheets,
    deduplicate_workspace_sheet,
    export_sql_to_excel,
    join_excel_sheets,
    list_sql_table_names,
    query_workspace_sql,
)
from excel_agent.services.workspace import ExcelWorkspace


def _ok(payload: dict[str, Any]) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _err(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


def create_workspace_tools(workspace: ExcelWorkspace) -> list[BaseTool]:
    """Construye la lista de herramientas LangGraph enlazadas al workspace actual."""

    @tool
    def list_workspace_files() -> str:
        """Lista los archivos Excel cargados, sus hojas, columnas, tablas SQL y salidas generadas."""
        return _ok(
            {
                "summary": workspace.get_llm_context_summary(),
                "sql_tables": list_sql_table_names(workspace),
                "outputs": [o["filename"] for o in workspace.list_output_files()],
            }
        )

    @tool
    def query_excel_sql(sql: str, max_rows: int = 50) -> str:
        """Ejecuta una consulta DuckDB SQL de SOLO LECTURA (SELECT/WITH) sobre los archivos Excel cargados.

        Usa los nombres de tabla de `list_workspace_files` (normalmente el alias del archivo,
        o `alias__hoja` para libros con varias hojas). Nunca ejecutes comandos de escritura.
        """
        try:
            result = query_workspace_sql(workspace, sql=sql, max_rows=max_rows)
            return _ok(result)
        except Exception as exc:
            return _err(f"Error al ejecutar SQL en DuckDB: {exc}")

    @tool
    def export_query_to_excel(
        sql: str,
        output_filename: str,
        sheet_name: str = "resultado",
        description: str = "Resultado de consulta SQL",
    ) -> str:
        """Ejecuta una consulta DuckDB SQL de solo lectura y guarda el resultado en un nuevo Excel multi-hoja."""
        try:
            result = export_sql_to_excel(
                workspace=workspace,
                sql=sql,
                output_filename=output_filename,
                sheet_name=sheet_name,
                description=description,
            )
            return _ok(result)
        except Exception as exc:
            return _err(f"Error al exportar consulta SQL a Excel: {exc}")

    @tool
    def compare_excel_files(
        left_alias: str,
        right_alias: str,
        key_column: str,
        output_filename: str = "reporte_comparacion.xlsx",
    ) -> str:
        """Compara dos archivos Excel por `key_column`, detecta filas nuevas, eliminadas y celdas modificadas, y genera un reporte Excel multi-hoja."""
        try:
            result = compare_excel_sheets(
                workspace=workspace,
                left_alias=left_alias,
                right_alias=right_alias,
                key_column=key_column,
                output_filename=output_filename,
            )
            return _ok(result)
        except Exception as exc:
            return _err(f"Error al comparar archivos Excel: {exc}")

    @tool
    def join_excel_files(
        left_alias: str,
        right_alias: str,
        key_column: str,
        how: str = "left",
        output_filename: str = "cruce_excel.xlsx",
    ) -> str:
        """Cruza (JOIN: left, inner, right, outer) dos archivos Excel por `key_column` y guarda el resultado en un nuevo libro Excel."""
        try:
            result = join_excel_sheets(
                workspace=workspace,
                left_alias=left_alias,
                right_alias=right_alias,
                key_column=key_column,
                how=how,
                output_filename=output_filename,
            )
            return _ok(result)
        except Exception as exc:
            return _err(f"Error al cruzar archivos Excel: {exc}")

    @tool
    def deduplicate_excel_file(
        file_alias: str,
        key_column: str,
        output_filename: str = "",
    ) -> str:
        """Elimina registros duplicados por `key_column` sin modificar el original y genera un Excel con hojas Datos_Depurados, Duplicados_Eliminados y Resumen."""
        try:
            result = deduplicate_workspace_sheet(
                workspace=workspace,
                file_alias=file_alias,
                key_column=key_column,
                output_filename=output_filename or None,
            )
            return _ok(result)
        except Exception as exc:
            return _err(f"Error al depurar duplicados: {exc}")

    return [
        list_workspace_files,
        query_excel_sql,
        export_query_to_excel,
        compare_excel_files,
        join_excel_files,
        deduplicate_excel_file,
    ]
