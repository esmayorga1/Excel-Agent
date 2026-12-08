"""Gestor de Workspace multi-archivo para sesiones de Excel Agent.

Garantiza:
1. Soporte simultáneo para múltiples archivos `.xlsx` por sesión (`workspace_id`).
2. Inmutabilidad estricta de los archivos de entrada: al registrar un archivo se
   guarda en `inputs/` con su huella `SHA-256` y cualquier resultado generado se
   escribe exclusivamente en `outputs/` con versionado automático.
3. Persistencia liviana de metadatos y perfiles en `manifest.json` para que tanto
   el grafo de LangGraph como la futura API FastAPI consulten el workspace sin
   re-escanear todos los archivos en cada turno.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from excel_agent.config import DATA_DIR
from excel_agent.services.excel_io import compute_sha256
from excel_agent.services.profiler import (
    format_workspace_profile_for_llm,
    profile_excel_file,
)

DEFAULT_WORKSPACES_DIR: Path = DATA_DIR / "workspaces"
_SAFE_ALIAS_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _sanitize_name(raw_name: str) -> str:
    cleaned = _SAFE_ALIAS_RE.sub("_", raw_name.strip()).strip("_")
    return cleaned or "archivo"


class ExcelWorkspace:
    """Administra archivos de entrada inmutables y salidas versionadas por sesión."""

    def __init__(
        self,
        workspace_id: str,
        base_dir: Path = DEFAULT_WORKSPACES_DIR,
    ) -> None:
        self.workspace_id = _sanitize_name(workspace_id)
        self.root_dir = Path(base_dir) / self.workspace_id
        self.inputs_dir = self.root_dir / "inputs"
        self.outputs_dir = self.root_dir / "outputs"
        self.manifest_path = self.root_dir / "manifest.json"

        self.inputs_dir.mkdir(parents=True, exist_ok=True)
        self.outputs_dir.mkdir(parents=True, exist_ok=True)

        if not self.manifest_path.exists():
            self._save_manifest(
                {
                    "workspace_id": self.workspace_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "inputs": [],
                    "outputs": [],
                }
            )

    def _load_manifest(self) -> dict[str, Any]:
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def _save_manifest(self, data: dict[str, Any]) -> None:
        self.manifest_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def register_input_file(
        self,
        source_path: Path | str,
        alias: str | None = None,
    ) -> dict[str, Any]:
        """Copia un Excel al área inmutable `inputs/`, lo perfila y lo registra."""
        src = Path(source_path)
        if not src.exists():
            raise FileNotFoundError(f"No se encontró el archivo a cargar: {src}")
        if src.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise ValueError(f"Solo se admiten archivos Excel (.xlsx/.xlsm); recibido: {src.name}")

        manifest = self._load_manifest()
        existing_aliases = {item["alias"] for item in manifest["inputs"]}

        base_alias = _sanitize_name(alias or src.stem)
        final_alias = base_alias
        counter = 2
        while final_alias in existing_aliases:
            final_alias = f"{base_alias}_{counter}"
            counter += 1

        dest_path = self.inputs_dir / f"{final_alias}{src.suffix.lower()}"
        shutil.copy2(src, dest_path)

        profile = profile_excel_file(dest_path, alias=final_alias)
        profile["original_filename"] = src.name
        profile["registered_at"] = datetime.now(timezone.utc).isoformat()

        manifest["inputs"].append(profile)
        self._save_manifest(manifest)
        return profile

    def list_input_files(self) -> list[dict[str, Any]]:
        """Retorna el catálogo perfilado de todos los archivos de entrada."""
        return list(self._load_manifest()["inputs"])

    def list_output_files(self) -> list[dict[str, Any]]:
        """Retorna el catálogo de archivos Excel generados en la sesión."""
        return list(self._load_manifest()["outputs"])

    def get_input_file(self, alias_or_filename: str) -> dict[str, Any]:
        """Busca un archivo registrado por alias o nombre original."""
        for item in self.list_input_files():
            if alias_or_filename in {
                item["alias"],
                item["filename"],
                item.get("original_filename"),
            }:
                return item
        available = [item["alias"] for item in self.list_input_files()]
        raise KeyError(
            f"Archivo '{alias_or_filename}' no encontrado en el workspace. Disponibles: {available}"
        )

    def allocate_output_path(self, filename: str) -> Path:
        """Asigna una ruta única y versionada dentro de `outputs/` sin sobrescribir entradas."""
        raw_path = Path(filename)
        stem = _sanitize_name(raw_path.stem)
        suffix = raw_path.suffix.lower() if raw_path.suffix.lower() == ".xlsx" else ".xlsx"

        candidate = self.outputs_dir / f"{stem}{suffix}"
        version = 2
        while candidate.exists():
            candidate = self.outputs_dir / f"{stem}_v{version}{suffix}"
            version += 1
        return candidate

    def register_output_file(
        self,
        output_path: Path | str,
        description: str = "",
    ) -> dict[str, Any]:
        """Registra y perfila un archivo Excel generado dentro de `outputs/`."""
        out = Path(output_path).resolve()
        if self.outputs_dir.resolve() not in out.parents:
            raise ValueError(
                "Todo archivo generado debe guardarse exclusivamente dentro de la carpeta outputs/ del workspace."
            )

        profile = profile_excel_file(out, alias=out.stem)
        profile["description"] = description
        profile["created_at"] = datetime.now(timezone.utc).isoformat()

        manifest = self._load_manifest()
        manifest["outputs"].append(profile)
        self._save_manifest(manifest)
        return profile

    def verify_all_inputs_unchanged(self) -> tuple[bool, list[str]]:
        """Comprueba que ningún archivo de entrada haya cambiado comparando sus SHA-256."""
        errors: list[str] = []
        for item in self.list_input_files():
            file_path = Path(item["path"])
            if not file_path.exists():
                errors.append(f"El archivo original '{item['alias']}' ya no existe.")
                continue
            current_sha = compute_sha256(file_path)
            if current_sha != item["sha256"]:
                errors.append(
                    f"El archivo original '{item['alias']}' fue modificado (SHA-256 alterado)."
                )
        return len(errors) == 0, errors

    def get_llm_context_summary(self) -> str:
        """Genera el resumen estructurado de esquemas listo para inyectar al Planner LLM."""
        return format_workspace_profile_for_llm(self.list_input_files())
