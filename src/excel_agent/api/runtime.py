"""Runtime central del backend FastAPI: workspaces, SQLite, Store y previews Excel."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from excel_agent.agent import (
    DEFAULT_MEMORY_JSON_PATH,
    DEFAULT_SQLITE_PATH,
    DomainMemoryStore,
    build_agent_graph,
    sqlite_checkpointer,
)
from excel_agent.llm import get_openrouter_llm, is_openrouter_configured, load_llm_settings
from excel_agent.services import (
    ExcelWorkspace,
    generate_sample_predial_excel,
    profile_excel_file,
    read_sheet_safely,
    write_predial_excel,
)
from excel_agent.services.workspace import DEFAULT_WORKSPACES_DIR


def _json_scalar(value: Any) -> Any:
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


class AgentRuntime:
    """Agrupa las dependencias persistentes del servidor FastAPI.

    Permite inyectar rutas temporales y un `llm_factory` simulado en `pytest`
    sin acoplar los endpoints a rutas globales ni gastar créditos de OpenRouter.
    """

    def __init__(
        self,
        workspaces_dir: Path = DEFAULT_WORKSPACES_DIR,
        sqlite_path: Path = DEFAULT_SQLITE_PATH,
        memory_json_path: Path = DEFAULT_MEMORY_JSON_PATH,
        llm_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.workspaces_dir = Path(workspaces_dir)
        self.sqlite_path = Path(sqlite_path)
        self.memory_json_path = Path(memory_json_path)
        self.llm_factory = llm_factory

        self.workspaces_dir.mkdir(parents=True, exist_ok=True)
        self.memory = DomainMemoryStore(storage_path=self.memory_json_path)

    def get_workspace(self, workspace_id: str) -> ExcelWorkspace:
        return ExcelWorkspace(workspace_id=workspace_id, base_dir=self.workspaces_dir)

    def list_workspaces(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        if not self.workspaces_dir.exists():
            return results
        for child in sorted(self.workspaces_dir.iterdir()):
            if child.is_dir() and (child / "manifest.json").exists():
                ws = self.get_workspace(child.name)
                results.append(
                    {
                        "workspace_id": ws.workspace_id,
                        "inputs_count": len(ws.list_input_files()),
                        "outputs_count": len(ws.list_output_files()),
                    }
                )
        return results

    def resolve_llm(self) -> Any:
        if self.llm_factory is not None:
            return self.llm_factory()
        return get_openrouter_llm()

    def health_info(self) -> dict[str, Any]:
        settings = load_llm_settings()
        return {
            "status": "ok",
            "openrouter_configured": is_openrouter_configured() or self.llm_factory is not None,
            "model": settings.model,
            "base_url": settings.base_url,
            "workspaces_count": len(self.list_workspaces()),
        }

    def seed_demo_files(self, workspace_id: str) -> list[dict[str, Any]]:
        """Carga 2 archivos prediales realistas (`predios_2025` y `avaluos_2026`) en 1 clic."""
        ws = self.get_workspace(workspace_id)
        tmp_dir = Path(tempfile.mkdtemp(prefix="excel_seed_"))
        try:
            f1 = generate_sample_predial_excel(tmp_dir / "predios_2025.xlsx")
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
            f2 = write_predial_excel(df_2026, tmp_dir / "avaluos_2026.xlsx", sheet_name="predios")

            r1 = ws.register_input_file(f1, alias="predios_2025")
            r2 = ws.register_input_file(f2, alias="avaluos_2026")
            return [r1, r2]
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def resolve_scoped_file(
        self,
        workspace_id: str,
        scope: str,
        filename: str,
    ) -> Path:
        """Resuelve de forma segura un archivo dentro de `inputs/` u `outputs/` sin path traversal."""
        ws = self.get_workspace(workspace_id)
        if scope == "input":
            base = ws.inputs_dir.resolve()
        elif scope == "output":
            base = ws.outputs_dir.resolve()
        else:
            raise ValueError("El parámetro `scope` debe ser 'input' o 'output'.")

        safe_name = Path(filename).name
        target = (base / safe_name).resolve()
        if target.parent != base or not target.exists():
            raise FileNotFoundError(f"Archivo '{safe_name}' no encontrado en {scope}/.")
        return target

    def preview_excel_file(
        self,
        workspace_id: str,
        scope: str,
        filename: str,
        sheet_name: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Devuelve una vista previa tabular JSON-safe lista para tablas y gráficos en React."""
        file_path = self.resolve_scoped_file(workspace_id, scope, filename)
        profile = profile_excel_file(file_path, alias=file_path.stem)
        sheet_names = profile["sheet_names"]
        active_sheet = sheet_name if sheet_name in sheet_names else sheet_names[0]

        sheet_meta = next(s for s in profile["sheets"] if s["sheet_name"] == active_sheet)
        protected_cols = sheet_meta["protected_text_columns"]
        df = read_sheet_safely(file_path, active_sheet, protected_text_columns=protected_cols)

        capped_limit = max(1, min(limit, 500))
        rows = [
            {str(k): _json_scalar(v) for k, v in rec.items()}
            for rec in df.head(capped_limit).to_dict(orient="records")
        ]

        numeric_columns = [
            str(col)
            for col in df.columns
            if col not in protected_cols and pd.api.types.is_numeric_dtype(df[col])
        ]

        return {
            "filename": file_path.name,
            "scope": scope,
            "sheet_names": sheet_names,
            "active_sheet": active_sheet,
            "total_rows": int(len(df)),
            "preview_count": len(rows),
            "columns": [str(c) for c in df.columns],
            "protected_text_columns": protected_cols,
            "numeric_columns": numeric_columns,
            "rows": rows,
        }

    def get_mermaid_diagram(self, workspace_id: str) -> str:
        """Genera el diagrama Mermaid del grafo actual sin invocar ningún LLM."""
        ws = self.get_workspace(workspace_id)

        class _NoOpLLM:
            def bind_tools(self, _tools):
                return self

            def with_structured_output(self, _schema):
                return self

        with sqlite_checkpointer(self.sqlite_path) as cp:
            app = build_agent_graph(
                workspace=ws,
                llm=_NoOpLLM(),
                checkpointer=cp,
                store=self.memory.store,
                enable_human_in_the_loop=True,
            )
            return app.get_graph().draw_mermaid()
