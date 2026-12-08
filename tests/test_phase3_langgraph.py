"""Pruebas de Fase 3: SqliteSaver, Human-in-the-Loop (interrupt/Command), Store y Time-Travel."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.types import Command

from excel_agent.agent import (
    DomainMemoryStore,
    ExecutionPlan,
    build_agent_graph,
    build_agent_initial_state,
    list_thread_checkpoints,
    make_thread_config,
    replay_from_checkpoint,
    sqlite_checkpointer,
)
from excel_agent.agent.demo import ScriptedDemoLLM, create_demo_workspace


class _SequentialPlannerLLM:
    """Devuelve planes distintos en cada invocación del planner (útil para probar replanificación)."""

    def __init__(self, plans: list[ExecutionPlan]) -> None:
        self._plans = list(plans)
        self._idx = 0

    def with_structured_output(self, _schema: Any):
        parent = self

        class _Runner:
            def invoke(self, _messages: list[Any]) -> ExecutionPlan:
                plan = parent._plans[min(parent._idx, len(parent._plans) - 1)]
                parent._idx += 1
                return plan

        return _Runner()

    def bind_tools(self, _tools: list[Any]):
        return self


def test_domain_memory_store_persists_to_disk_and_loads_in_graph(tmp_path: Path) -> None:
    memory_file = tmp_path / "memory" / "domain_memory.json"
    store1 = DomainMemoryStore(storage_path=memory_file)
    store1.add_rule("ana", "texto_predial", "Conservar numero_predial como texto '@'.")
    store1.add_rule("ana", "moneda", "Usar COP en reportes.")

    # Simula reinicio recargando desde el archivo JSON
    store2 = DomainMemoryStore(storage_path=memory_file)
    rules = store2.list_rules("ana")
    assert len(rules) == 2

    ws = create_demo_workspace(tmp_path)
    plan = ExecutionPlan(intent="Info", route="direct", direct_answer="Listo.")
    app = build_agent_graph(ws, llm=ScriptedDemoLLM(plan, []), store=store2.store)

    cfg = make_thread_config("t_mem", user_id="ana")
    final_state = app.invoke(build_agent_initial_state("Hola", ws.workspace_id), config=cfg)
    assert len(final_state["domain_rules"]) == 2
    assert any("numero_predial" in r for r in final_state["domain_rules"])

    store2.delete_rule("ana", "moneda")
    assert len(DomainMemoryStore(storage_path=memory_file).list_rules("ana")) == 1


def test_human_in_the_loop_interrupt_resume_approve_across_sqlite_restart(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    db_path = tmp_path / "checkpoints" / "state.sqlite"
    plan = ExecutionPlan(
        intent="Depurar predios_2025",
        route="subgraph",
        requires_human_approval=True,
        approval_reason="Se eliminarán duplicados y se creará un Excel nuevo.",
        steps=["Depurar predios_2025 por numero_predial"],
        target_file_alias="predios_2025",
    )

    cfg = make_thread_config("thread_approve", user_id="edison")

    # Primera ejecución: se pausa en `human_approval` y persiste en SQLite
    with sqlite_checkpointer(db_path) as cp1:
        app1 = build_agent_graph(
            ws,
            llm=ScriptedDemoLLM(plan, []),
            checkpointer=cp1,
            enable_human_in_the_loop=True,
        )
        custom_events = []
        for mode, chunk in app1.stream(
            build_agent_initial_state("Depura predios_2025", ws.workspace_id),
            config=cfg,
            stream_mode=["updates", "custom"],
        ):
            if mode == "custom":
                custom_events.append(chunk)

        assert any(ev["stage"] == "human_approval" for ev in custom_events)
        paused = app1.get_state(cfg)
        assert paused.next == ("human_approval",)
        assert paused.tasks[0].interrupts[0].value["type"] == "approval_request"
        assert ws.list_output_files() == []  # Aún no se generó ningún archivo

    # Reinicio simulado: nueva conexión SQLite + nueva instancia del grafo reanuda con Command
    with sqlite_checkpointer(db_path) as cp2:
        app2 = build_agent_graph(
            ws,
            llm=ScriptedDemoLLM(plan, []),
            checkpointer=cp2,
            enable_human_in_the_loop=True,
        )
        final_state = app2.invoke(
            Command(resume={"action": "approve", "feedback": "Confirmado"}),
            config=cfg,
        )
        assert final_state["human_decision"] == "approved"
        assert final_state["verification_passed"] is True
        assert len(final_state["generated_files"]) == 1
        assert len(ws.list_output_files()) == 1


def test_human_in_the_loop_reject_cancels_without_generating_files(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    db_path = tmp_path / "checkpoints" / "reject.sqlite"
    plan = ExecutionPlan(
        intent="Depurar predios_2025",
        route="subgraph",
        requires_human_approval=True,
        steps=["Depurar predios_2025"],
        target_file_alias="predios_2025",
    )
    cfg = make_thread_config("thread_reject")

    with sqlite_checkpointer(db_path) as cp:
        app = build_agent_graph(
            ws,
            llm=ScriptedDemoLLM(plan, []),
            checkpointer=cp,
            enable_human_in_the_loop=True,
        )
        app.invoke(build_agent_initial_state("Depura predios_2025", ws.workspace_id), config=cfg)
        assert app.get_state(cfg).next == ("human_approval",)

        final_state = app.invoke(
            Command(resume={"action": "reject", "feedback": "Mejor no eliminar todavía"}),
            config=cfg,
        )
        assert final_state["human_decision"] == "rejected"
        assert "cancelada" in final_state["final_answer"].lower()
        assert ws.list_output_files() == []


def test_human_in_the_loop_modify_loops_back_to_planner(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    db_path = tmp_path / "checkpoints" / "modify.sqlite"
    llm = _SequentialPlannerLLM(
        plans=[
            ExecutionPlan(
                intent="Depurar predios_2025",
                route="subgraph",
                requires_human_approval=True,
                steps=["Depurar predios_2025"],
                target_file_alias="predios_2025",
            ),
            ExecutionPlan(
                intent="Solo informar cuántos duplicados hay sin escribir archivo",
                route="direct",
                requires_human_approval=False,
                direct_answer="Hay 3 registros duplicados en predios_2025.",
            ),
        ]
    )
    cfg = make_thread_config("thread_modify")

    with sqlite_checkpointer(db_path) as cp:
        app = build_agent_graph(ws, llm=llm, checkpointer=cp, enable_human_in_the_loop=True)
        app.invoke(build_agent_initial_state("Depura predios_2025", ws.workspace_id), config=cfg)
        assert app.get_state(cfg).next == ("human_approval",)

        final_state = app.invoke(
            Command(resume={"action": "modify", "feedback": "Solo dime cuántos duplicados hay"}),
            config=cfg,
        )
        assert final_state["plan_route"] == "direct"
        assert "3 registros duplicados" in final_state["final_answer"]
        assert ws.list_output_files() == []


def test_time_travel_lists_history_and_forks_from_past_checkpoint(tmp_path: Path) -> None:
    ws = create_demo_workspace(tmp_path)
    db_path = tmp_path / "checkpoints" / "timetravel.sqlite"
    plan = ExecutionPlan(
        intent="Depurar predios_2025",
        route="subgraph",
        requires_human_approval=True,
        steps=["Depurar predios_2025"],
        target_file_alias="predios_2025",
    )
    thread_id = "thread_tt"
    cfg = make_thread_config(thread_id)

    with sqlite_checkpointer(db_path) as cp:
        app = build_agent_graph(
            ws,
            llm=ScriptedDemoLLM(plan, []),
            checkpointer=cp,
            enable_human_in_the_loop=True,
        )
        app.invoke(build_agent_initial_state("Depura predios_2025", ws.workspace_id), config=cfg)
        app.invoke(Command(resume={"action": "approve"}), config=cfg)

        timeline = list_thread_checkpoints(app, thread_id)
        assert len(timeline) >= 6
        assert any(cp_item["interrupted"] for cp_item in timeline)

        pre_responder = next(cp_item for cp_item in timeline if cp_item["next"] == ["responder"])
        forked = replay_from_checkpoint(
            app,
            thread_id=thread_id,
            checkpoint_id=pre_responder["checkpoint_id"],
            state_updates={
                "human_decision": "rejected",
                "human_feedback": "Cancelado desde Time-Travel",
            },
            as_node="human_approval",
        )
        assert forked["human_decision"] == "rejected"
        assert "Cancelado desde Time-Travel" in forked["final_answer"]
