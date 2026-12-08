"""Operaciones seguras y deterministas sobre uno o múltiples archivos Excel.

Tecnologías y separación de responsabilidades:
- DuckDB (en memoria, solo lectura): ejecuta consultas SQL analíticas sobre
  múltiples hojas/archivos Excel registrados como vistas temporales, bloqueando
  cualquier instrucción de escritura o lectura directa del sistema de archivos.
- Pandas: cruces (`merge`), comparación/diff de registros, deduplicación y
  normalización tabular preservando columnas identificadoras como texto.
- OpenPyXL: exportación profesional multi-hoja con encabezados estilizados,
  inmovilización de paneles, autofiltro y formato texto `@` obligatorio en
  columnas protegidas (como `numero_predial`).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import duckdb
import openpyxl
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from excel_agent.services.profiler import read_sheet_safely
from excel_agent.services.workspace import ExcelWorkspace

_FORBIDDEN_SQL_RE = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|COPY|ATTACH|DETACH|EXPORT|IMPORT|"
    r"PRAGMA|CALL|LOAD|INSTALL|TRUNCATE|REPLACE|MERGE|EXEC|EXECUTE|"
    r"READ_CSV|READ_CSV_AUTO|READ_PARQUET|READ_JSON|READ_JSON_AUTO|GLOB|HTTPFS"
    r")\b",
    re.IGNORECASE,
)
_SAFE_IDENT_RE = re.compile(r"[^a-zA-Z0-9_]+")
_VALID_JOINS = {"left", "inner", "right", "outer"}


def _to_json_scalar(value: Any) -> Any:
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def _sanitize_sql_name(raw: str) -> str:
    cleaned = _SAFE_IDENT_RE.sub("_", raw.strip()).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def validate_readonly_sql(sql: str) -> str:
    """Valida que una consulta SQL sea estrictamente de solo lectura (`SELECT`/`WITH`)."""
    cleaned = sql.strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()

    if not cleaned:
        raise ValueError("La consulta SQL no puede estar vacía.")
    if ";" in cleaned:
        raise ValueError("No se permiten múltiples sentencias SQL separadas por ';'.")

    upper_start = cleaned.lstrip("(").upper()
    if not (upper_start.startswith("SELECT") or upper_start.startswith("WITH")):
        raise ValueError(
            "Solo se permiten consultas de lectura que inicien con SELECT o WITH."
        )

    match = _FORBIDDEN_SQL_RE.search(cleaned)
    if match:
        raise ValueError(
            f"Sentencia SQL bloqueada por seguridad: la palabra clave '{match.group(0)}' no está permitida."
        )

    return cleaned


def _resolve_sheet_info(
    workspace: ExcelWorkspace,
    file_alias: str,
    sheet_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    file_info = workspace.get_input_file(file_alias)
    sheets = file_info["sheets"]
    if not sheets:
        raise ValueError(f"El archivo '{file_alias}' no contiene hojas.")

    if sheet_name is None:
        return file_info, sheets[0]

    for sheet in sheets:
        if sheet["sheet_name"] == sheet_name:
            return file_info, sheet

    available = [s["sheet_name"] for s in sheets]
    raise ValueError(
        f"La hoja '{sheet_name}' no existe en '{file_alias}'. Hojas disponibles: {available}"
    )


def _collect_workspace_protected_columns(workspace: ExcelWorkspace) -> set[str]:
    protected: set[str] = set()
    for file_info in workspace.list_input_files():
        for sheet in file_info["sheets"]:
            protected.update(sheet.get("protected_text_columns", []))
    return protected


def write_multisheet_excel(
    sheets: dict[str, pd.DataFrame],
    output_path: Path,
    protected_text_columns: set[str] | None = None,
) -> Path:
    """Escribe un libro `.xlsx` profesional con múltiples hojas preservando columnas texto `@`."""
    if not sheets:
        raise ValueError("Debe proporcionar al menos una hoja para exportar a Excel.")

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    protected = protected_text_columns or set()

    workbook = Workbook()
    # Eliminamos la hoja vacía inicial para crear las hojas nombradas limpiamente
    default_sheet = workbook.active
    workbook.remove(default_sheet)

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for raw_name, df in sheets.items():
        # Excel limita nombres de hojas a 31 caracteres
        safe_sheet_name = raw_name[:31]
        ws = workbook.create_sheet(title=safe_sheet_name)

        columns = [str(c) for c in df.columns]
        ws.append(columns)

        for col_idx in range(1, len(columns) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font

        protected_indices = {
            idx for idx, col_name in enumerate(columns, start=1) if col_name in protected
        }

        for row_idx, record in enumerate(df.itertuples(index=False, name=None), start=2):
            for col_idx, value in enumerate(record, start=1):
                cell = ws.cell(row=row_idx, column=col_idx)
                if col_idx in protected_indices:
                    cell.value = "" if pd.isna(value) else str(value)
                    cell.number_format = "@"
                else:
                    cell.value = None if pd.isna(value) else _to_json_scalar(value)

        ws.freeze_panes = "A2"
        if columns:
            last_col = openpyxl.utils.get_column_letter(len(columns))
            ws.auto_filter.ref = f"A1:{last_col}{max(ws.max_row, 1)}"

        for col_idx, col_name in enumerate(columns, start=1):
            col_letter = openpyxl.utils.get_column_letter(col_idx)
            sample_lengths = [len(col_name)] + [
                len(str(ws.cell(row=r, column=col_idx).value or ""))
                for r in range(2, min(ws.max_row + 1, 200))
            ]
            ws.column_dimensions[col_letter].width = min(max(sample_lengths) + 4, 42)

    workbook.save(target)
    workbook.close()
    return target


def list_sql_table_names(workspace: ExcelWorkspace) -> dict[str, str]:
    """Devuelve el mapa `{nombre_tabla_sql: 'alias / hoja'}` disponible para DuckDB."""
    tables: dict[str, str] = {}
    for file_info in workspace.list_input_files():
        alias = _sanitize_sql_name(file_info["alias"])
        sheets = file_info["sheets"]
        if len(sheets) == 1:
            tables[alias] = f"{file_info['alias']} (hoja '{sheets[0]['sheet_name']}')"
        for sheet in sheets:
            sheet_sql = _sanitize_sql_name(sheet["sheet_name"])
            tables[f"{alias}__{sheet_sql}"] = (
                f"{file_info['alias']} (hoja '{sheet['sheet_name']}')"
            )
    return tables


def _execute_duckdb_query(workspace: ExcelWorkspace, sql: str) -> tuple[pd.DataFrame, list[str]]:
    """Ejecuta SQL validado en una instancia DuckDB en memoria con los Excel cargados."""
    validated_sql = validate_readonly_sql(sql)
    conn = duckdb.connect(database=":memory:")
    registered_tables: list[str] = []
    # Mantenemos referencias a los DataFrames mientras DuckDB ejecuta
    dataframes: dict[str, pd.DataFrame] = {}

    try:
        for file_info in workspace.list_input_files():
            file_path = Path(file_info["path"])
            alias = _sanitize_sql_name(file_info["alias"])
            sheets = file_info["sheets"]

            for sheet in sheets:
                df = read_sheet_safely(
                    file_path,
                    sheet["sheet_name"],
                    protected_text_columns=sheet.get("protected_text_columns", []),
                )
                sheet_sql = _sanitize_sql_name(sheet["sheet_name"])
                full_name = f"{alias}__{sheet_sql}"
                dataframes[full_name] = df
                conn.register(full_name, df)
                registered_tables.append(full_name)

                if len(sheets) == 1:
                    dataframes[alias] = df
                    conn.register(alias, df)
                    registered_tables.append(alias)

        result_df = conn.execute(validated_sql).fetchdf()
        return result_df, sorted(set(registered_tables))
    finally:
        conn.close()


def query_workspace_sql(
    workspace: ExcelWorkspace,
    sql: str,
    max_rows: int = 100,
) -> dict[str, Any]:
    """Ejecuta una consulta SQL de solo lectura sobre los Excel del workspace."""
    result_df, tables = _execute_duckdb_query(workspace, sql)
    total_rows = int(len(result_df))
    preview_df = result_df.head(max_rows)
    rows = [
        {str(k): _to_json_scalar(v) for k, v in rec.items()}
        for rec in preview_df.to_dict(orient="records")
    ]
    return {
        "sql": sql.strip(),
        "available_tables": tables,
        "columns": [str(c) for c in result_df.columns],
        "total_rows": total_rows,
        "truncated": total_rows > max_rows,
        "rows": rows,
    }


def export_sql_to_excel(
    workspace: ExcelWorkspace,
    sql: str,
    output_filename: str,
    sheet_name: str = "resultado",
    description: str = "Resultado de consulta SQL exportado a Excel",
) -> dict[str, Any]:
    """Ejecuta una consulta DuckDB de solo lectura y guarda el resultado en un nuevo Excel."""
    result_df, _ = _execute_duckdb_query(workspace, sql)
    protected = _collect_workspace_protected_columns(workspace)

    summary_df = pd.DataFrame(
        [
            {"metrica": "consulta_sql", "valor": sql.strip()},
            {"metrica": "filas_exportadas", "valor": int(len(result_df))},
            {"metrica": "columnas", "valor": ", ".join(str(c) for c in result_df.columns)},
        ]
    )

    output_path = workspace.allocate_output_path(output_filename)
    write_multisheet_excel(
        sheets={sheet_name: result_df, "Resumen_Consulta": summary_df},
        output_path=output_path,
        protected_text_columns=protected,
    )
    registered = workspace.register_output_file(output_path, description=description)

    return {
        "output_filename": output_path.name,
        "output_path": str(output_path),
        "rows_exported": int(len(result_df)),
        "columns": [str(c) for c in result_df.columns],
        "sheets": registered["sheet_names"],
    }


def compare_excel_sheets(
    workspace: ExcelWorkspace,
    left_alias: str,
    right_alias: str,
    key_column: str,
    left_sheet: str | None = None,
    right_sheet: str | None = None,
    output_filename: str | None = None,
) -> dict[str, Any]:
    """Compara dos archivos Excel por `key_column` y detecta altas, bajas y cambios de celda."""
    left_file, left_meta = _resolve_sheet_info(workspace, left_alias, left_sheet)
    right_file, right_meta = _resolve_sheet_info(workspace, right_alias, right_sheet)

    left_protected = set(left_meta.get("protected_text_columns", [])) | {key_column}
    right_protected = set(right_meta.get("protected_text_columns", [])) | {key_column}

    left_df = read_sheet_safely(Path(left_file["path"]), left_meta["sheet_name"], list(left_protected))
    right_df = read_sheet_safely(Path(right_file["path"]), right_meta["sheet_name"], list(right_protected))

    if key_column not in left_df.columns:
        raise ValueError(f"La columna llave '{key_column}' no existe en '{left_alias}'.")
    if key_column not in right_df.columns:
        raise ValueError(f"La columna llave '{key_column}' no existe en '{right_alias}'.")

    left_dedup = left_df.drop_duplicates(subset=[key_column], keep="first").set_index(key_column)
    right_dedup = right_df.drop_duplicates(subset=[key_column], keep="first").set_index(key_column)

    left_keys = set(left_dedup.index)
    right_keys = set(right_dedup.index)

    only_left_keys = sorted(left_keys - right_keys)
    only_right_keys = sorted(right_keys - left_keys)
    common_keys = sorted(left_keys & right_keys)
    common_columns = [c for c in left_dedup.columns if c in right_dedup.columns]

    modified_cells: list[dict[str, Any]] = []
    modified_keys: set[str] = set()

    for key in common_keys:
        for col in common_columns:
            old_val = _to_json_scalar(left_dedup.at[key, col])
            new_val = _to_json_scalar(right_dedup.at[key, col])
            if old_val != new_val:
                modified_keys.add(str(key))
                modified_cells.append(
                    {
                        key_column: str(key),
                        "columna": str(col),
                        "valor_base": old_val,
                        "valor_comparado": new_val,
                    }
                )

    unchanged_count = len(common_keys) - len(modified_keys)

    result: dict[str, Any] = {
        "left_alias": left_file["alias"],
        "right_alias": right_file["alias"],
        "key_column": key_column,
        "common_columns_compared": [str(c) for c in common_columns],
        "only_in_left_count": len(only_left_keys),
        "only_in_right_count": len(only_right_keys),
        "modified_records_count": len(modified_keys),
        "modified_cells_count": len(modified_cells),
        "unchanged_records_count": unchanged_count,
        "only_in_left_keys": only_left_keys[:25],
        "only_in_right_keys": only_right_keys[:25],
        "modified_cells_preview": modified_cells[:50],
        "output_path": None,
        "output_filename": None,
    }

    if output_filename:
        protected = left_protected | right_protected
        summary_df = pd.DataFrame(
            [
                {"metrica": "archivo_base", "valor": left_file["alias"]},
                {"metrica": "archivo_comparado", "valor": right_file["alias"]},
                {"metrica": "columna_llave", "valor": key_column},
                {"metrica": "solo_en_base", "valor": len(only_left_keys)},
                {"metrica": "solo_en_comparado", "valor": len(only_right_keys)},
                {"metrica": "registros_modificados", "valor": len(modified_keys)},
                {"metrica": "celdas_modificadas", "valor": len(modified_cells)},
                {"metrica": "registros_sin_cambios", "valor": unchanged_count},
            ]
        )
        mod_df = (
            pd.DataFrame(modified_cells)
            if modified_cells
            else pd.DataFrame(columns=[key_column, "columna", "valor_base", "valor_comparado"])
        )
        only_left_df = left_dedup.loc[only_left_keys].reset_index() if only_left_keys else pd.DataFrame(columns=left_df.columns)
        only_right_df = right_dedup.loc[only_right_keys].reset_index() if only_right_keys else pd.DataFrame(columns=right_df.columns)

        output_path = workspace.allocate_output_path(output_filename)
        write_multisheet_excel(
            sheets={
                "Resumen_Diff": summary_df,
                "Celdas_Modificadas": mod_df,
                "Solo_En_Base": only_left_df,
                "Solo_En_Comparado": only_right_df,
            },
            output_path=output_path,
            protected_text_columns=protected,
        )
        workspace.register_output_file(
            output_path,
            description=f"Comparación (Diff) entre {left_file['alias']} y {right_file['alias']} por {key_column}",
        )
        result["output_path"] = str(output_path)
        result["output_filename"] = output_path.name

    return result


def join_excel_sheets(
    workspace: ExcelWorkspace,
    left_alias: str,
    right_alias: str,
    key_column: str,
    how: str = "left",
    left_sheet: str | None = None,
    right_sheet: str | None = None,
    output_filename: str | None = None,
) -> dict[str, Any]:
    """Cruza (JOIN) dos archivos Excel por `key_column` preservando claves como texto."""
    join_type = how.lower().strip()
    if join_type not in _VALID_JOINS:
        raise ValueError(f"Tipo de cruce inválido '{how}'. Use uno de: {sorted(_VALID_JOINS)}")

    left_file, left_meta = _resolve_sheet_info(workspace, left_alias, left_sheet)
    right_file, right_meta = _resolve_sheet_info(workspace, right_alias, right_sheet)

    left_protected = set(left_meta.get("protected_text_columns", [])) | {key_column}
    right_protected = set(right_meta.get("protected_text_columns", [])) | {key_column}

    left_df = read_sheet_safely(Path(left_file["path"]), left_meta["sheet_name"], list(left_protected))
    right_df = read_sheet_safely(Path(right_file["path"]), right_meta["sheet_name"], list(right_protected))

    if key_column not in left_df.columns:
        raise ValueError(f"La columna llave '{key_column}' no existe en '{left_alias}'.")
    if key_column not in right_df.columns:
        raise ValueError(f"La columna llave '{key_column}' no existe en '{right_alias}'.")

    joined_df = pd.merge(
        left_df,
        right_df,
        on=key_column,
        how=join_type,
        suffixes=(f"_{left_file['alias']}", f"_{right_file['alias']}"),
        indicator="_origen_cruce",
    )

    match_counts = joined_df["_origen_cruce"].value_counts().to_dict()
    export_df = joined_df.drop(columns=["_origen_cruce"])

    result: dict[str, Any] = {
        "left_alias": left_file["alias"],
        "right_alias": right_file["alias"],
        "key_column": key_column,
        "how": join_type,
        "result_rows": int(len(export_df)),
        "columns": [str(c) for c in export_df.columns],
        "matched_both": int(match_counts.get("both", 0)),
        "only_left": int(match_counts.get("left_only", 0)),
        "only_right": int(match_counts.get("right_only", 0)),
        "preview_rows": [
            {str(k): _to_json_scalar(v) for k, v in rec.items()}
            for rec in export_df.head(10).to_dict(orient="records")
        ],
        "output_path": None,
        "output_filename": None,
    }

    if output_filename:
        protected = left_protected | right_protected
        summary_df = pd.DataFrame(
            [
                {"metrica": "archivo_izquierdo", "valor": left_file["alias"]},
                {"metrica": "archivo_derecho", "valor": right_file["alias"]},
                {"metrica": "columna_llave", "valor": key_column},
                {"metrica": "tipo_cruce", "valor": join_type},
                {"metrica": "filas_resultado", "valor": int(len(export_df))},
                {"metrica": "coincidencias_ambos", "valor": result["matched_both"]},
                {"metrica": "solo_izquierdo", "valor": result["only_left"]},
                {"metrica": "solo_derecho", "valor": result["only_right"]},
            ]
        )
        output_path = workspace.allocate_output_path(output_filename)
        write_multisheet_excel(
            sheets={"Datos_Cruzados": export_df, "Resumen_Cruce": summary_df},
            output_path=output_path,
            protected_text_columns=protected,
        )
        workspace.register_output_file(
            output_path,
            description=f"Cruce {join_type.upper()} entre {left_file['alias']} y {right_file['alias']} por {key_column}",
        )
        result["output_path"] = str(output_path)
        result["output_filename"] = output_path.name

    return result


def deduplicate_workspace_sheet(
    workspace: ExcelWorkspace,
    file_alias: str,
    key_column: str,
    sheet_name: str | None = None,
    output_filename: str | None = None,
) -> dict[str, Any]:
    """Depura duplicados por `key_column` y genera un Excel multi-hoja auditable."""
    file_info, sheet_meta = _resolve_sheet_info(workspace, file_alias, sheet_name)
    protected = set(sheet_meta.get("protected_text_columns", [])) | {key_column}

    df = read_sheet_safely(Path(file_info["path"]), sheet_meta["sheet_name"], list(protected))
    if key_column not in df.columns:
        raise ValueError(f"La columna '{key_column}' no existe en '{file_alias}'.")

    dup_mask = df.duplicated(subset=[key_column], keep="first")
    clean_df = df.loc[~dup_mask].reset_index(drop=True)
    duplicates_df = df.loc[dup_mask].reset_index(drop=True)

    summary_df = pd.DataFrame(
        [
            {"metrica": "archivo_origen", "valor": file_info["alias"]},
            {"metrica": "hoja", "valor": sheet_meta["sheet_name"]},
            {"metrica": "columna_llave", "valor": key_column},
            {"metrica": "filas_iniciales", "valor": int(len(df))},
            {"metrica": "duplicados_eliminados", "valor": int(len(duplicates_df))},
            {"metrica": "filas_unicas_finales", "valor": int(len(clean_df))},
        ]
    )

    target_name = output_filename or f"{file_info['alias']}_depurado.xlsx"
    output_path = workspace.allocate_output_path(target_name)
    write_multisheet_excel(
        sheets={
            "Datos_Depurados": clean_df,
            "Duplicados_Eliminados": duplicates_df,
            "Resumen": summary_df,
        },
        output_path=output_path,
        protected_text_columns=protected,
    )
    workspace.register_output_file(
        output_path,
        description=f"Depuración de duplicados de {file_info['alias']} por {key_column}",
    )

    return {
        "file_alias": file_info["alias"],
        "key_column": key_column,
        "initial_rows": int(len(df)),
        "duplicate_count": int(len(duplicates_df)),
        "unique_rows": int(len(clean_df)),
        "output_filename": output_path.name,
        "output_path": str(output_path),
    }
