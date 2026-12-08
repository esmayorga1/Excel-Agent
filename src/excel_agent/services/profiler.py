"""Perfilador automático de archivos Excel (multi-hoja) con detección de columnas texto.

Responsabilidades:
- OpenPyXL: inspecciona hojas y tipos/formatos reales de celdas (ej. formato `@`,
  cadenas con ceros iniciales o códigos numéricos largos) para proteger columnas
  identificadoras como `numero_predial`, `cedula`, `nit` o `matricula`.
- Pandas: calcula estadísticas descriptivas (filas, nulos, valores únicos,
  duplicados en columnas clave y muestras ligeras).
- Salida 100% serializable (`dict` con tipos primitivos) apta para LangGraph `State`,
  prompts compactos de LLM y futura API FastAPI.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from excel_agent.services.excel_io import compute_sha256

# Palabras clave habituales en columnas identificadoras que deben conservarse como texto
_ID_COLUMN_KEYWORDS = (
    "predial",
    "codigo",
    "code",
    "cedula",
    "documento",
    "nit",
    "matricula",
    "cuenta",
    "telefono",
    "celular",
    "identificacion",
    "id_",
    "_id",
)

_DIGITS_ONLY_RE = re.compile(r"^\d+$")


def _normalize_scalar(value: Any) -> Any:
    """Convierte valores de Pandas/NumPy a tipos JSON nativos de Python."""
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def detect_protected_text_columns(file_path: Path, sheet_name: str) -> list[str]:
    """Detecta con OpenPyXL qué columnas deben leerse y guardarse siempre como texto.

    Una columna se marca como texto protegido si cumple cualquiera de estos criterios:
    1. Su encabezado sugiere un código o identificador (ej. `numero_predial`, `cedula`).
    2. Al menos una celda tiene formato Excel `@` (Texto explícito).
    3. Al menos una celda es una cadena solo de dígitos con cero inicial (`0...`)
       o una cadena de 10 o más dígitos (riesgo de truncamiento en Excel/float64).
    """
    protected: list[str] = []
    workbook = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        sheet = workbook[sheet_name]
        rows_iter = sheet.iter_rows(values_only=False)
        try:
            header_cells = next(rows_iter)
        except StopIteration:
            return []

        headers = [str(cell.value).strip() if cell.value is not None else f"col_{idx + 1}" for idx, cell in enumerate(header_cells)]
        flagged = {idx: False for idx in range(len(headers))}

        # Regla 1: heurística por nombre de encabezado
        for idx, header in enumerate(headers):
            lower_header = header.lower()
            if lower_header == "id" or any(kw in lower_header for kw in _ID_COLUMN_KEYWORDS):
                flagged[idx] = True

        # Reglas 2 y 3: inspección directa de hasta 100 filas de celdas reales
        for row_num, row_cells in enumerate(rows_iter):
            if row_num >= 100:
                break
            for idx, cell in enumerate(row_cells):
                if idx >= len(headers) or flagged[idx]:
                    continue
                val = cell.value
                if val is None:
                    continue
                if cell.number_format == "@":
                    flagged[idx] = True
                    continue
                if isinstance(val, str):
                    stripped = val.strip()
                    if _DIGITS_ONLY_RE.match(stripped) and (
                        (len(stripped) > 1 and stripped.startswith("0"))
                        or len(stripped) >= 10
                    ):
                        flagged[idx] = True

        for idx, is_flagged in flagged.items():
            if is_flagged:
                protected.append(headers[idx])
    finally:
        workbook.close()

    return protected


def read_sheet_safely(
    file_path: Path,
    sheet_name: str,
    protected_text_columns: list[str] | None = None,
) -> pd.DataFrame:
    """Lee una hoja de Excel con Pandas protegiendo automáticamente columnas de texto."""
    text_cols = (
        protected_text_columns
        if protected_text_columns is not None
        else detect_protected_text_columns(file_path, sheet_name)
    )
    dtype_map = {col: str for col in text_cols}
    df = pd.read_excel(
        file_path,
        sheet_name=sheet_name,
        engine="openpyxl",
        dtype=dtype_map or None,
    )
    for col in text_cols:
        if col in df.columns:
            df[col] = df[col].where(df[col].notna(), None).map(lambda v: None if v is None else str(v))
    return df


def profile_sheet(file_path: Path, sheet_name: str, preview_limit: int = 3) -> dict[str, Any]:
    """Genera un perfil serializable completo de una hoja de Excel."""
    protected_cols = detect_protected_text_columns(file_path, sheet_name)
    df = read_sheet_safely(file_path, sheet_name, protected_text_columns=protected_cols)

    columns_profile: list[dict[str, Any]] = []
    duplicate_counts: dict[str, int] = {}

    for col in df.columns:
        series = df[col]
        non_null = series.dropna()
        sample_values = [_normalize_scalar(v) for v in non_null.head(3).tolist()]
        is_protected = col in protected_cols

        columns_profile.append(
            {
                "name": str(col),
                "inferred_type": "text_id" if is_protected else str(series.dtype),
                "null_count": int(series.isna().sum()),
                "unique_count": int(series.nunique(dropna=True)),
                "is_protected_text": is_protected,
                "sample_values": sample_values,
            }
        )

        if is_protected and len(df) > 0:
            dup_count = int(series.duplicated(keep="first").sum())
            if dup_count > 0:
                duplicate_counts[str(col)] = dup_count

    preview_rows = [
        {str(k): _normalize_scalar(v) for k, v in row.items()}
        for row in df.head(preview_limit).to_dict(orient="records")
    ]

    return {
        "sheet_name": sheet_name,
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "protected_text_columns": protected_cols,
        "duplicate_counts_on_id_columns": duplicate_counts,
        "columns": columns_profile,
        "preview_rows": preview_rows,
    }


def profile_excel_file(file_path: Path, alias: str | None = None) -> dict[str, Any]:
    """Perfila todas las hojas de un archivo `.xlsx` junto con su huella `SHA-256`."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"El archivo Excel no existe: {path}")

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheet_names = list(workbook.sheetnames)
    finally:
        workbook.close()

    sheets = [profile_sheet(path, name) for name in sheet_names]

    return {
        "alias": alias or path.stem,
        "filename": path.name,
        "path": str(path),
        "sha256": compute_sha256(path),
        "sheet_names": sheet_names,
        "sheets": sheets,
    }


def format_workspace_profile_for_llm(file_profiles: list[dict[str, Any]]) -> str:
    """Construye un resumen compacto de esquemas listo para el prompt del Planner LLM.

    Nunca envía tablas enteras al modelo: solo archivos, hojas, columnas,
    columnas protegidas como texto, conteo de filas y ejemplos pequeños.
    """
    if not file_profiles:
        return "No hay archivos Excel cargados en el workspace."

    lines: list[str] = ["Archivos Excel disponibles en el workspace:"]
    for item in file_profiles:
        lines.append(
            f"\n- Archivo alias='{item['alias']}' (nombre='{item['filename']}', "
            f"hojas={item['sheet_names']})"
        )
        for sheet in item["sheets"]:
            lines.append(
                f"  * Hoja '{sheet['sheet_name']}': {sheet['row_count']} filas, "
                f"{sheet['column_count']} columnas | texto_protegido={sheet['protected_text_columns']}"
            )
            if sheet["duplicate_counts_on_id_columns"]:
                lines.append(
                    f"    Duplicados detectados en columnas clave: {sheet['duplicate_counts_on_id_columns']}"
                )
            for col in sheet["columns"]:
                lines.append(
                    f"    - {col['name']} ({col['inferred_type']}, "
                    f"nulos={col['null_count']}, unicos={col['unique_count']}, "
                    f"ejemplos={col['sample_values']})"
                )
    return "\n".join(lines)
