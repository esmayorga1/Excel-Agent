"""Servicios seguros de lectura, escritura e inspección de archivos Excel prediales.

Diferenciación de responsabilidades en este módulo:
- Python estándar (`hashlib`, `pathlib`): rutas seguras y huella SHA-256 para
  garantizar que el archivo original nunca se modifique.
- Pandas (`read_excel`, `DataFrame`): carga tabular en memoria forzando la
  columna llave (`numero_predial`) como texto (`str`).
- OpenPyXL (`Workbook`, `load_workbook`): control exacto a nivel de celda `.xlsx`
  para escribir `numero_predial` con formato texto (`@`) y verificar sus tipos reales.
- LangGraph: NO participa aquí (lógica de dominio 100% desacoplada).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from excel_agent.config import DEFAULT_KEY_COLUMN, DEFAULT_SHEET_NAME


def compute_sha256(file_path: Path) -> str:
    """Calcula la huella criptográfica SHA-256 de un archivo (Python estándar).

    Se utiliza para comprobar antes y después del flujo que el archivo Excel
    original permaneció intacto byte por byte.
    """
    hasher = hashlib.sha256()
    with Path(file_path).open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(8192), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def get_sheet_names(file_path: Path) -> list[str]:
    """Obtiene los nombres de las hojas de un libro Excel usando OpenPyXL."""
    workbook = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        return list(workbook.sheetnames)
    finally:
        workbook.close()


def read_predial_excel(
    file_path: Path,
    sheet_name: str = DEFAULT_SHEET_NAME,
    key_column: str = DEFAULT_KEY_COLUMN,
) -> pd.DataFrame:
    """Lee un archivo Excel con Pandas preservando `key_column` como texto puro.

    Pasar `dtype={key_column: str}` evita que Pandas/NumPy interprete códigos
    prediales de 30 dígitos como enteros enormes o flotantes con notación
    científica (lo cual destruiría ceros iniciales y últimos dígitos).
    """
    df = pd.read_excel(
        file_path,
        sheet_name=sheet_name,
        engine="openpyxl",
        dtype={key_column: str},
    )
    if key_column in df.columns:
        df[key_column] = df[key_column].astype(str)
    return df


def write_predial_excel(
    df: pd.DataFrame,
    output_path: Path,
    sheet_name: str = DEFAULT_SHEET_NAME,
    key_column: str = DEFAULT_KEY_COLUMN,
) -> Path:
    """Escribe un DataFrame en un nuevo archivo `.xlsx` usando OpenPyXL.

    Garantiza que cada celda de la columna `key_column`:
    1. Se almacene explícitamente como cadena (`str`).
    2. Tenga formato de número `@` (Texto en Excel) para impedir conversiones
       automáticas al abrir el archivo en Microsoft Excel.
    """
    target_path = Path(output_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name

    columns = list(df.columns)
    auto_text_keywords = ("predial", "matricula", "cedula", "nit")
    protected_col_indices = {
        idx
        for idx, col_name in enumerate(columns, start=1)
        if col_name == key_column
        or any(kw in str(col_name).lower() for kw in auto_text_keywords)
    }

    # Escribir encabezados con estilo legible
    sheet.append(columns)
    bold_font = Font(bold=True)
    for col_idx in range(1, len(columns) + 1):
        sheet.cell(row=1, column=col_idx).font = bold_font

    # Escribir filas de datos preservando texto explícito en las columnas identificadoras
    for row_idx, record in enumerate(df.itertuples(index=False, name=None), start=2):
        for col_idx, value in enumerate(record, start=1):
            cell = sheet.cell(row=row_idx, column=col_idx)
            if col_idx in protected_col_indices:
                cell.value = "" if pd.isna(value) else str(value)
                cell.number_format = "@"
            else:
                cell.value = None if pd.isna(value) else value

    # Ajuste sencillo del ancho de columnas para facilitar la lectura visual
    for col_idx, col_name in enumerate(columns, start=1):
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        max_len = max(
            [len(str(col_name))]
            + [len(str(sheet.cell(row=r, column=col_idx).value or "")) for r in range(2, sheet.max_row + 1)]
        )
        sheet.column_dimensions[col_letter].width = min(max_len + 4, 40)

    workbook.save(target_path)
    workbook.close()
    return target_path


def verify_key_column_is_text(
    file_path: Path,
    sheet_name: str = DEFAULT_SHEET_NAME,
    key_column: str = DEFAULT_KEY_COLUMN,
) -> tuple[bool, list[str]]:
    """Inspecciona celdas reales del `.xlsx` con OpenPyXL para verificar formato texto.

    Retorna `(es_valido, lista_de_errores)`.
    """
    errors: list[str] = []
    workbook = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            return False, [f"La hoja '{sheet_name}' no existe en {file_path}."]

        sheet = workbook[sheet_name]
        headers = [cell.value for cell in sheet[1]]
        if key_column not in headers:
            return False, [f"La columna '{key_column}' no existe en la hoja '{sheet_name}'."]

        col_idx = headers.index(key_column) + 1
        for row_idx in range(2, sheet.max_row + 1):
            cell = sheet.cell(row=row_idx, column=col_idx)
            if not isinstance(cell.value, str) or cell.data_type != "s":
                errors.append(
                    f"Fila {row_idx}: '{key_column}' no está almacenado como texto "
                    f"(tipo={type(cell.value).__name__}, data_type={cell.data_type})."
                )
            if cell.number_format != "@":
                errors.append(
                    f"Fila {row_idx}: '{key_column}' no tiene formato de celda texto '@' "
                    f"(formato actual={cell.number_format!r})."
                )
    finally:
        workbook.close()

    return len(errors) == 0, errors
