"""Configuración central y logging en consola para Excel Agent.

Este módulo utiliza exclusivamente la librería estándar de Python (`pathlib` y `logging`).
No depende de Pandas, OpenPyXL ni LangGraph.
"""

from __future__ import annotations

import logging
from pathlib import Path

# Rutas base del proyecto calculadas de forma portable respecto a este archivo
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DATA_DIR: Path = PROJECT_ROOT / "data"
INPUT_DIR: Path = DATA_DIR / "input"
OUTPUT_DIR: Path = DATA_DIR / "output"
DOCS_DIR: Path = PROJECT_ROOT / "docs"

# Archivos y parámetros de negocio por defecto
DEFAULT_INPUT_FILE: Path = INPUT_DIR / "predios_prueba.xlsx"
DEFAULT_OUTPUT_FILE: Path = OUTPUT_DIR / "predios_depurados.xlsx"
DEFAULT_MERMAID_FILE: Path = DOCS_DIR / "graph.mmd"

DEFAULT_SHEET_NAME: str = "predios"
DEFAULT_KEY_COLUMN: str = "numero_predial"


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configura y retorna el logger principal de la aplicación.

    Se evita duplicar handlers si la función se llama varias veces
    (por ejemplo, durante pruebas automatizadas o ejecuciones repetidas).
    """
    logger = logging.getLogger("excel_agent")
    logger.setLevel(level)

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setLevel(level)
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    logger.propagate = False
    return logger
