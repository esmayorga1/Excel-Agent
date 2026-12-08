"""Demostración educativa de la Fase 2 (Agente multi-archivo con LangGraph).

Modos de ejecución:
1. Modo offline determinista (por defecto, sin gastar créditos):
   python -m excel_agent.agent.demo
   Muestra:
   - Exportación del diagrama Mermaid (`docs/agent_graph_v2.mmd`).
   - Demo A: Análisis multi-archivo (DuckDB SQL + Diff Excel) con ciclo de
     autocorrección real cuando el primer SQL usa una columna inexistente.
   - Demo B: Composición de Subgrafo (invocación del grafo de Fase 1 dentro de Fase 2).

2. Modo OpenRouter real (cuando tengas tu clave en `.env`):
   python -m excel_agent.agent.demo --live "Compara predios_2025 y avaluos_2026 por numero_predial y genera un reporte"
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
from langchain_core.messages import AIMessage

from excel_agent.agent import (
    DEFAULT_AGENT_MERMAID_FILE,
    ExecutionPlan,
    build_agent_graph,
    build_agent_initial_state,
    export_agent_mermaid,
)
from excel_agent.config import configure_logging
from excel_agent.llm import get_openrouter_llm, is_openrouter_configured
from excel_agent.services import (
    ExcelWorkspace,
    generate_sample_predial_excel,
    write_predial_excel,
)


class _ScriptedStructuredPlanner:
    def __init__(self, plan: ExecutionPlan) -> None:
        self._plan = plan

    def invoke(self, _messages: list[Any]) -> ExecutionPlan:
        return self._plan


class ScriptedDemoLLM:
    """LLM determinista para demos educativas y tests sin consumir API externa."""

    def __init__(self, plan: ExecutionPlan, responses: list[AIMessage]) -> None:
        self._plan = plan
        self._responses = list(responses)
        self._call_index = 0

    def with_structured_output(self, _schema: Any) -> _ScriptedStructuredPlanner:
        return _ScriptedStructuredPlanner(self._plan)

    def bind_tools(self, _tools: list[Any]) -> ScriptedDemoLLM:
        return self

    def invoke(self, _messages: list[Any]) -> AIMessage:
        if self._call_index < len(self._responses):
            msg = self._responses[self._call_index]
            self._call_index += 1
            return msg
        return AIMessage(content="Proceso finalizado.")


def create_demo_workspace(base_dir: Path) -> ExcelWorkspace:
    """Prepara un workspace de demostración con dos archivos Excel realistas."""
    src_dir = base_dir / "source_samples"
    src_dir.mkdir(parents=True, exist_ok=True)

    file_2025 = generate_sample_predial_excel(src_dir / "predios_2025.xlsx")

    # Segundo archivo (vigencia 2026) con cambios de avalúo y un predio nuevo
    df_2026 = pd.DataFrame(
        [
            {
                "numero_predial": "001000010002000300040005000601",
                "municipio": "Bogotá D.C.",
                "avaluo_catastral_cop": 285000000,  # +40M respecto a 2025
                "propietario": "Ana María Gómez",
            },
            {
                "numero_predial": "001000010002000300040005000602",
                "municipio": "Chía",
                "avaluo_catastral_cop": 540000000,  # +30M respecto a 2025
                "propietario": "Carlos Eduardo Ruiz",
            },
            {
                "numero_predial": "000050010000000100020000000099",
                "municipio": "Zipaquirá",
                "avaluo_catastral_cop": 178000000,  # Sin cambio
                "propietario": "Lucía Fernanda Torres",
            },
            {
                "numero_predial": "009999990000000100000002000003",  # Predio nuevo en 2026
                "municipio": "Tenjo",
                "avaluo_catastral_cop": 310000000,
                "propietario": "Sofía Herrera",
            },
        ]
    )
    file_2026 = write_predial_excel(
        df_2026,
        src_dir / "avaluos_2026.xlsx",
        sheet_name="predios",
    )

    ws = ExcelWorkspace("demo_fase2", base_dir=base_dir / "workspaces")
    ws.register_input_file(file_2025, alias="predios_2025")
    ws.register_input_file(file_2026, alias="avaluos_2026")
    return ws


def run_offline_demos() -> None:
    """Ejecuta las demos educativas offline (autocorrección + subgrafo + Mermaid)."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="excel_agent_f2_"))
    ws = create_demo_workspace(tmp_dir)

    # Demo A: SQL con error intencional -> autocorrección -> reporte Diff multi-hoja
    plan_a = ExecutionPlan(
        intent="Calcular variación de avalúos entre 2025 y 2026 y generar reporte Diff.",
        route="execute",
        steps=[
            "Consultar variaciones de avalúo con DuckDB SQL entre predios_2025 y avaluos_2026.",
            "Generar reporte Excel multi-hoja de diferencias por numero_predial.",
        ],
    )
    llm_a = ScriptedDemoLLM(
        plan=plan_a,
        responses=[
            # Intento 1: error intencional en nombre de columna ('avaluo_2025' no existe)
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_bad_sql",
                        "name": "query_excel_sql",
                        "args": {
                            "sql": (
                                "SELECT p.numero_predial, p.avaluo_2025, a.avaluo_catastral_cop "
                                "FROM predios_2025 p JOIN avaluos_2026 a "
                                "ON p.numero_predial = a.numero_predial"
                            )
                        },
                    }
                ],
            ),
            # El executor ve el ToolMessage con error y se detiene para que verifier/executor corrija,
            # o corrige de inmediato; aquí simulamos que verifier detecta el error y reenvía al executor:
            AIMessage(content="No pude leer la columna avaluo_2025."),
            # Intento 2 (tras el ciclo de autocorrección del verifier): consulta corregida + Diff Excel
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_good_sql",
                        "name": "query_excel_sql",
                        "args": {
                            "sql": (
                                "SELECT DISTINCT p.numero_predial, p.municipio, "
                                "p.avaluo_catastral_cop AS avaluo_2025, "
                                "a.avaluo_catastral_cop AS avaluo_2026, "
                                "(a.avaluo_catastral_cop - p.avaluo_catastral_cop) AS incremento_cop "
                                "FROM predios_2025 p "
                                "INNER JOIN avaluos_2026 a ON p.numero_predial = a.numero_predial "
                                "ORDER BY incremento_cop DESC"
                            )
                        },
                    },
                    {
                        "id": "call_diff",
                        "name": "compare_excel_files",
                        "args": {
                            "left_alias": "predios_2025",
                            "right_alias": "avaluos_2026",
                            "key_column": "numero_predial",
                            "output_filename": "comparacion_2025_2026.xlsx",
                        },
                    },
                ],
            ),
            AIMessage(
                content=(
                    "Análisis completado tras autocorregir el nombre de columna: "
                    "se detectaron 2 predios con incremento de avalúo (Bogotá +40M COP y Chía +30M COP), "
                    "1 predio nuevo en 2026 y se exportó el reporte multi-hoja `comparacion_2025_2026.xlsx`."
                )
            ),
        ],
    )

    graph_a = build_agent_graph(ws, llm=llm_a)
    mermaid = export_agent_mermaid(graph_a, DEFAULT_AGENT_MERMAID_FILE)
    print("\n=== DIAGRAMA MERMAID DEL AGENTE FASE 2 (docs/agent_graph_v2.mmd) ===")
    print(mermaid.strip())

    print("\n=== DEMO A: MULTI-ARCHIVO + TOOLNODE + CICLO DE AUTOCORRECCIÓN (stream) ===")
    state_a = build_agent_initial_state(
        "Compara predios_2025 y avaluos_2026 por numero_predial y calcula incrementos de avalúo.",
        workspace_id=ws.workspace_id,
    )
    for idx, event in enumerate(graph_a.stream(state_a, stream_mode="updates"), start=1):
        for node_name, diff in event.items():
            log_line = (diff.get("execution_log") or [""])[-1]
            print(f"  Paso {idx:02d} [{node_name}] -> {log_line or list(diff.keys())}")

    # Demo B: Enrutamiento al Subgrafo compilado de Fase 1
    print("\n=== DEMO B: COMPOSICIÓN DE SUBGRAFO (FASE 1 DENTRO DE FASE 2) ===")
    plan_b = ExecutionPlan(
        intent="Depurar registros duplicados del archivo predios_2025.",
        route="subgraph",
        steps=["Ejecutar el subgrafo determinista de depuración predial (Fase 1)."],
        target_file_alias="predios_2025",
        target_key_column="numero_predial",
    )
    llm_b = ScriptedDemoLLM(plan=plan_b, responses=[])
    graph_b = build_agent_graph(ws, llm=llm_b)
    state_b = build_agent_initial_state(
        "Depura los duplicados prediales de predios_2025.",
        workspace_id=ws.workspace_id,
    )
    final_b = graph_b.invoke(state_b)
    print(f"  Ruta ejecutada: {final_b['plan_route']}")
    print(f"  Verificación OK: {final_b['verification_passed']} | Archivos generados: {final_b['generated_files']}")
    print(f"  Respuesta final:\n{final_b['final_answer']}")


def run_live_openrouter(prompt: str) -> None:
    """Ejecuta el grafo agéntico real contra OpenRouter usando `.env`."""
    if not is_openrouter_configured():
        raise SystemExit(
            "No hay OPENROUTER_API_KEY configurada en `.env`. "
            "Copia `.env.example` a `.env`, coloca tu clave y vuelve a intentarlo."
        )

    tmp_dir = Path(tempfile.mkdtemp(prefix="excel_agent_live_"))
    ws = create_demo_workspace(tmp_dir)
    llm = get_openrouter_llm()
    app = build_agent_graph(ws, llm=llm)

    initial = build_agent_initial_state(prompt, workspace_id=ws.workspace_id)
    final_state = app.invoke(initial)
    print("\n=== RESPUESTA REAL DE OPENROUTER ===")
    print(final_state["final_answer"])
    print("\nBitácora de nodos:", final_state["execution_log"])


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Demo del Agente Excel Fase 2 con LangGraph")
    parser.add_argument(
        "--live",
        type=str,
        default=None,
        help="Prompt en lenguaje natural para ejecutar usando tu clave real de OpenRouter (.env).",
    )
    args = parser.parse_args()

    if args.live:
        run_live_openrouter(args.live)
    else:
        run_offline_demos()


if __name__ == "__main__":
    main()
