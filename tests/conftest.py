"""Fixtures compartidas de pytest con directorios temporales aislados.

Usar `tmp_path` garantiza que ninguna prueba toque ni modifique los archivos
reales dentro de `data/input/` o `data/output/`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from excel_agent.graph import build_excel_graph
from excel_agent.services import generate_sample_predial_excel


@pytest.fixture
def sample_excel_path(tmp_path: Path) -> Path:
    """Genera un archivo Excel predial de prueba aislado para cada test."""
    input_file = tmp_path / "input" / "predios_prueba.xlsx"
    return generate_sample_predial_excel(output_path=input_file)


@pytest.fixture
def output_excel_path(tmp_path: Path) -> Path:
    """Retorna una ruta de salida aislada dentro del directorio temporal."""
    return tmp_path / "output" / "predios_depurados.xlsx"


@pytest.fixture
def compiled_graph():
    """Compila una instancia limpia del grafo de LangGraph."""
    return build_excel_graph()
