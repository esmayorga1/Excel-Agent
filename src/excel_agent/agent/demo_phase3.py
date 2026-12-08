"""Demostración educativa de la Fase 3: Superpoderes avanzados de LangGraph.

Ejecuta y muestra en vivo los 4 superpoderes sobre un workspace real:
1. Memoria a largo plazo (`LangGraph Store`): guarda reglas de negocio persistentes.
2. `Human-in-the-Loop` (`interrupt()` + `Command(resume=...)`): pausa antes de
   depurar un archivo, espera confirmación humana y reanuda exactamente ahí.
3. Persistencia SQLite (`SqliteSaver` + `thread_id`): verifica que el estado
   sobrevive al crear una nueva instancia del grafo apuntando al mismo SQLite.
4. `Time-Travel` (`get_state_history` + `update_state` + replay): retrocede a un
   checkpoint anterior y bifurca hacia una respuesta distinta sin borrar la historia.
5. Streaming multi-modo (`updates` + `custom`) con progreso porcentual.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from langgraph.types import Command

from excel_agent.agent import (
    DEFAULT_AGENT_V3_MERMAID_FILE,
    DomainMemoryStore,
    ExecutionPlan,
    build_agent_graph,
    build_agent_initial_state,
    export_agent_mermaid,
    list_thread_checkpoints,
    make_thread_config,
    replay_from_checkpoint,
    sqlite_checkpointer,
)
from excel_agent.agent.demo import ScriptedDemoLLM, create_demo_workspace
from excel_agent.config import configure_logging


def run_phase3_demo() -> None:
    configure_logging()
    tmp_dir = Path(tempfile.mkdtemp(prefix="excel_agent_f3_"))
    ws = create_demo_workspace(tmp_dir)

    sqlite_db = tmp_dir / "checkpoints" / "agent_f3.sqlite"
    memory_json = tmp_dir / "checkpoints" / "domain_memory.json"

    # 1. Memoria a largo plazo (LangGraph Store)
    memory = DomainMemoryStore(storage_path=memory_json)
    memory.add_rule("edison", "predial_texto", "Trata siempre numero_predial y matricula_inmobiliaria como texto.")
    memory.add_rule("edison", "moneda_cop", "Expresa los avalúos catastrales en pesos colombianos (COP).")
    print("\n=== 1. MEMORIA A LARGO PLAZO (LangGraph Store) ===")
    for r in memory.list_rules("edison"):
        print(f"  - [{r['key']}] {r['rule']}")

    plan = ExecutionPlan(
        intent="Depurar duplicados prediales de predios_2025 con confirmación previa.",
        route="subgraph",
        requires_human_approval=True,
        approval_reason="Se eliminarán 3 registros duplicados y se generará un nuevo Excel oficial.",
        steps=[
            "Inspeccionar predios_2025 y verificar huella SHA-256.",
            "Eliminar duplicados por numero_predial preservando texto '@'.",
            "Validar integridad y registrar archivo depurado.",
        ],
        target_file_alias="predios_2025",
        target_key_column="numero_predial",
    )

    with sqlite_checkpointer(sqlite_db) as checkpointer:
        app = build_agent_graph(
            workspace=ws,
            llm=ScriptedDemoLLM(plan=plan, responses=[]),
            checkpointer=checkpointer,
            store=memory.store,
            enable_human_in_the_loop=True,
        )

        # Exportar diagrama Mermaid v3 (incluye nodo `human_approval`)
        mermaid = export_agent_mermaid(app, DEFAULT_AGENT_V3_MERMAID_FILE)
        print("\n=== DIAGRAMA MERMAID FASE 3 (docs/agent_graph_v3.mmd) ===")
        print(mermaid.strip())

        thread_id = "sesion_predial_001"
        config = make_thread_config(thread_id=thread_id, user_id="edison")
        initial = build_agent_initial_state(
            "Depura los duplicados prediales de predios_2025.",
            workspace_id=ws.workspace_id,
        )

        # 2. Human-in-the-Loop + Streaming multi-modo (`updates` + `custom`)
        print("\n=== 2. HUMAN-IN-THE-LOOP (interrupt) + STREAMING MULTI-MODO ===")
        for mode, chunk in app.stream(initial, config=config, stream_mode=["updates", "custom"]):
            if mode == "custom":
                print(f"  [PROGRESO {chunk['progress']:3d}%] {chunk['stage']}: {chunk['message']}")
            elif mode == "updates":
                node_key = next(iter(chunk.keys()))
                print(f"  [UPDATE] nodo={node_key}")

        paused_snapshot = app.get_state(config)
        interrupt_payload = paused_snapshot.tasks[0].interrupts[0].value
        print(f"\n  Grafo PAUSADO en nodo -> {paused_snapshot.next}")
        print(f"  Reglas cargadas desde Store -> {len(paused_snapshot.values['domain_rules'])} reglas")
        print(f"  Solicitud enviada al humano -> {interrupt_payload}")

        # 3. Persistencia SQLite: simulamos un reinicio creando una NUEVA instancia del grafo
        print("\n=== 3. REANUDACIÓN DESDE SQLITE (Command(resume={'action': 'approve'})) ===")
        app_restarted = build_agent_graph(
            workspace=ws,
            llm=ScriptedDemoLLM(plan=plan, responses=[]),
            checkpointer=checkpointer,
            store=memory.store,
            enable_human_in_the_loop=True,
        )
        resumed_state = app_restarted.invoke(
            Command(resume={"action": "approve", "feedback": "Adelante, confirmado."}),
            config=config,
        )
        print(f"  Decisión humana -> {resumed_state['human_decision']}")
        print(f"  Verificación OK -> {resumed_state['verification_passed']} | Salidas -> {resumed_state['generated_files']}")
        print(f"  Respuesta final -> {resumed_state['final_answer'].splitlines()[0]}")

        # 4. Time-Travel: inspeccionamos historial de checkpoints y bifurcamos desde el pasado
        print("\n=== 4. TIME-TRAVEL (Historial de checkpoints y bifurcación) ===")
        timeline = list_thread_checkpoints(app_restarted, thread_id)
        for idx, cp in enumerate(timeline, start=1):
            print(
                f"  CP {idx:02d} | step={cp['step']} | next={cp['next']} | "
                f"decision={cp['human_decision']} | interrupted={cp['interrupted']}"
            )

        # Buscamos el checkpoint justo ANTES de `responder` y bifurcamos con un resumen personalizado
        pre_responder = next(cp for cp in timeline if cp["next"] == ["responder"])
        forked_result = replay_from_checkpoint(
            app_restarted,
            thread_id=thread_id,
            checkpoint_id=pre_responder["checkpoint_id"],
            state_updates={
                "human_decision": "rejected",
                "human_feedback": "Bifurcación Time-Travel: simulando cancelación retrospectiva.",
            },
            as_node="human_approval",
            user_id="edison",
        )
        print(f"\n  Resultado de la rama bifurcada (Time-Travel) -> {forked_result['final_answer']}")


if __name__ == "__main__":
    run_phase3_demo()
