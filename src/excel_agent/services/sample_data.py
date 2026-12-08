"""Generador de archivo Excel de prueba con información predial ficticia.

Incluye intencionalmente:
1. Números prediales de 30 dígitos con ceros iniciales (ejemplo catastral),
   ideales para comprobar que el formato texto preserva precisión y ceros.
2. Registros duplicados por `numero_predial` (10 filas totales: 7 predios
   únicos y 3 filas duplicadas).

Tecnologías usadas: Python estándar + Pandas + OpenPyXL (a través de `excel_io`).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from excel_agent.config import DEFAULT_INPUT_FILE, DEFAULT_KEY_COLUMN, DEFAULT_SHEET_NAME
from excel_agent.services.excel_io import write_predial_excel


def build_sample_predial_dataframe() -> pd.DataFrame:
    """Construye en memoria un DataFrame de Pandas con registros prediales ficticios."""
    rows = [
        {
            "numero_predial": "001000010002000300040005000601",
            "matricula_inmobiliaria": "050C-00100001",
            "municipio": "Bogotá D.C.",
            "direccion": "Calle 10 # 5-20",
            "area_terreno_m2": 120.5,
            "avaluo_catastral_cop": 245000000,
            "propietario": "Ana María Gómez",
        },
        {
            "numero_predial": "001000010002000300040005000602",
            "matricula_inmobiliaria": "050C-00100002",
            "municipio": "Chía",
            "direccion": "Vereda Fonquetá Lote 4",
            "area_terreno_m2": 450.0,
            "avaluo_catastral_cop": 510000000,
            "propietario": "Carlos Eduardo Ruiz",
        },
        # Duplicado #1 del primer predio
        {
            "numero_predial": "001000010002000300040005000601",
            "matricula_inmobiliaria": "050C-00100001",
            "municipio": "Bogotá D.C.",
            "direccion": "Calle 10 # 5-20",
            "area_terreno_m2": 120.5,
            "avaluo_catastral_cop": 245000000,
            "propietario": "Ana María Gómez",
        },
        {
            "numero_predial": "000050010000000100020000000099",
            "matricula_inmobiliaria": "050N-00452100",
            "municipio": "Zipaquirá",
            "direccion": "Carrera 7 # 14-35",
            "area_terreno_m2": 88.25,
            "avaluo_catastral_cop": 178000000,
            "propietario": "Lucía Fernanda Torres",
        },
        {
            "numero_predial": "002575400001000000120003000015",
            "matricula_inmobiliaria": "176-00089412",
            "municipio": "Sopó",
            "direccion": "Finca El Mirador Km 3",
            "area_terreno_m2": 1850.0,
            "avaluo_catastral_cop": 920000000,
            "propietario": "Jorge Alberto Castro",
        },
        # Duplicado #2 del primer predio (aparece 3 veces en total)
        {
            "numero_predial": "001000010002000300040005000601",
            "matricula_inmobiliaria": "050C-00100001",
            "municipio": "Bogotá D.C.",
            "direccion": "Calle 10 # 5-20 (Registro repetido)",
            "area_terreno_m2": 120.5,
            "avaluo_catastral_cop": 245000000,
            "propietario": "Ana María Gómez",
        },
        {
            "numero_predial": "000990000001000400080012000007",
            "matricula_inmobiliaria": "050S-00774120",
            "municipio": "Cajicá",
            "direccion": "Calle 4 Sur # 8-12",
            "area_terreno_m2": 210.0,
            "avaluo_catastral_cop": 340000000,
            "propietario": "Diana Carolina Mejía",
        },
        # Duplicado #3 (segundo predio repetido: 000050010000000100020000000099)
        {
            "numero_predial": "000050010000000100020000000099",
            "matricula_inmobiliaria": "050N-00452100",
            "municipio": "Zipaquirá",
            "direccion": "Carrera 7 # 14-35",
            "area_terreno_m2": 88.25,
            "avaluo_catastral_cop": 178000000,
            "propietario": "Lucía Fernanda Torres",
        },
        {
            "numero_predial": "001000090003000700010002000888",
            "matricula_inmobiliaria": "050C-00991234",
            "municipio": "Cota",
            "direccion": "Vereda Pueblo Viejo Parcela 9",
            "area_terreno_m2": 640.0,
            "avaluo_catastral_cop": 615000000,
            "propietario": "Ricardo Andrés Pardo",
        },
        {
            "numero_predial": "000000010000000200000003000004",
            "matricula_inmobiliaria": "176-00011223",
            "municipio": "Tabio",
            "direccion": "Camino Real Casa 12",
            "area_terreno_m2": 315.75,
            "avaluo_catastral_cop": 412000000,
            "propietario": "Martha Isabel León",
        },
    ]
    return pd.DataFrame(rows)


def generate_sample_predial_excel(
    output_path: Path = DEFAULT_INPUT_FILE,
    sheet_name: str = DEFAULT_SHEET_NAME,
    key_column: str = DEFAULT_KEY_COLUMN,
) -> Path:
    """Genera y guarda el archivo Excel de prueba en `output_path`."""
    df = build_sample_predial_dataframe()
    return write_predial_excel(
        df=df,
        output_path=output_path,
        sheet_name=sheet_name,
        key_column=key_column,
    )
