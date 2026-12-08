"""Aplicación FastAPI con endpoints REST y streaming SSE del motor LangGraph.

Endpoints principales:
- Salud y topología: `GET /api/health`, `GET /api/workspaces/{id}/graph/mermaid`
- Gestión multi-archivo:
  - `GET/POST /api/workspaces`
  - `POST /api/workspaces/{id}/seed-demo`
  - `GET /api/workspaces/{id}/files`
  - `POST /api/workspaces/{id}/files/upload`
  - `GET /api/workspaces/{id}/files/{scope}/{filename}/preview`
  - `GET /api/workspaces/{id}/files/output/{filename}/download`
- Ejecución del agente LangGraph:
  - `POST /api/workspaces/{id}/chat` (síncrono)
  - `POST /api/workspaces/{id}/chat/stream` (SSE en vivo: progress + node_update + interrupt + done)
  - `POST /api/workspaces/{id}/threads/{tid}/resume` (Human-in-the-Loop con Command)
  - `POST /api/workspaces/{id}/threads/{tid}/resume/stream` (reanudación en SSE)
- Superpoderes LangGraph (Time-Travel y Memoria Store):
  - `GET /api/workspaces/{id}/threads/{tid}/history`
  - `POST /api/workspaces/{id}/threads/{tid}/time-travel`
  - `GET/POST/DELETE /api/memory/{user_id}/rules`
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.types import Command

from excel_agent.agent import (
    build_agent_graph,
    build_agent_initial_state,
    list_thread_checkpoints,
    make_thread_config,
    replay_from_checkpoint,
    sqlite_checkpointer,
)
from excel_agent.api.runtime import AgentRuntime
from excel_agent.api.schemas import (
    AgentExecutionResponse,
    ChatRequest,
    ResumeRequest,
    RuleCreateRequest,
    TimeTravelRequest,
    WorkspaceCreateRequest,
)
from excel_agent.config import configure_logging


def _sse_event(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _extract_interrupt_payload(snapshot: Any) -> dict[str, Any] | None:
    if not snapshot or not getattr(snapshot, "tasks", None):
        return None
    for task in snapshot.tasks:
        interrupts = getattr(task, "interrupts", None)
        if interrupts:
            val = interrupts[0].value
            return val if isinstance(val, dict) else {"value": val}
    return None


def _build_execution_response(
    compiled_graph: Any,
    workspace_id: str,
    thread_id: str,
    config: dict[str, Any],
) -> AgentExecutionResponse:
    snapshot = compiled_graph.get_state(config)
    values = snapshot.values or {}
    interrupt_payload = _extract_interrupt_payload(snapshot)
    timeline = list_thread_checkpoints(compiled_graph, thread_id)

    return AgentExecutionResponse(
        status="interrupted" if interrupt_payload is not None else "completed",
        thread_id=thread_id,
        workspace_id=workspace_id,
        final_answer=str(values.get("final_answer", "")),
        plan=values.get("plan"),
        plan_route=values.get("plan_route"),
        plan_steps=list(values.get("plan_steps", [])),
        human_decision=values.get("human_decision"),
        generated_files=list(values.get("generated_files", [])),
        verification_passed=values.get("verification_passed"),
        verification_errors=list(values.get("verification_errors", [])),
        interrupt_payload=interrupt_payload,
        execution_log=list(values.get("execution_log", [])),
        checkpoints_count=len(timeline),
    )


def _sanitize_node_diff(node_name: str, diff: Any) -> dict[str, Any]:
    if not isinstance(diff, dict):
        return {"node": node_name}
    payload: dict[str, Any] = {"node": node_name}
    for key in (
        "plan_route",
        "plan_steps",
        "human_decision",
        "generated_files",
        "verification_passed",
        "verification_errors",
        "retry_count",
        "domain_rules",
    ):
        if key in diff:
            payload[key] = diff[key]
    logs = diff.get("execution_log")
    if isinstance(logs, list) and logs:
        payload["log"] = logs[-1]
    return payload


def create_app(runtime: AgentRuntime | None = None) -> FastAPI:
    """Fábrica de aplicación FastAPI con `AgentRuntime` inyectable para pruebas."""
    configure_logging()
    rt = runtime or AgentRuntime()

    app = FastAPI(
        title="Excel Agent API (LangGraph)",
        description="API REST + Streaming SSE para automatización inteligente de archivos Excel con LangGraph.",
        version="0.4.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Salud y diagnóstico
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def get_health() -> dict[str, Any]:
        return rt.health_info()

    # ------------------------------------------------------------------
    # Workspaces y archivos Excel
    # ------------------------------------------------------------------
    @app.get("/api/workspaces")
    def list_workspaces() -> dict[str, Any]:
        return {"workspaces": rt.list_workspaces()}

    @app.post("/api/workspaces")
    def create_workspace(req: WorkspaceCreateRequest) -> dict[str, Any]:
        ws = rt.get_workspace(req.workspace_id)
        return {
            "workspace_id": ws.workspace_id,
            "inputs": ws.list_input_files(),
            "outputs": ws.list_output_files(),
        }

    @app.post("/api/workspaces/{workspace_id}/seed-demo")
    def seed_demo_workspace(workspace_id: str) -> dict[str, Any]:
        seeded = rt.seed_demo_files(workspace_id)
        return {
            "workspace_id": workspace_id,
            "seeded_files": [f["alias"] for f in seeded],
            "inputs": rt.get_workspace(workspace_id).list_input_files(),
        }

    @app.get("/api/workspaces/{workspace_id}/files")
    def list_workspace_files(workspace_id: str) -> dict[str, Any]:
        ws = rt.get_workspace(workspace_id)
        unchanged, integrity_errors = ws.verify_all_inputs_unchanged()
        return {
            "workspace_id": ws.workspace_id,
            "inputs": ws.list_input_files(),
            "outputs": ws.list_output_files(),
            "inputs_unchanged": unchanged,
            "integrity_errors": integrity_errors,
        }

    @app.post("/api/workspaces/{workspace_id}/files/upload")
    async def upload_excel_files(
        workspace_id: str,
        files: list[UploadFile] = File(...),
    ) -> dict[str, Any]:
        ws = rt.get_workspace(workspace_id)
        uploaded: list[dict[str, Any]] = []
        tmp_dir = Path(tempfile.mkdtemp(prefix="excel_upload_"))
        try:
            for item in files:
                raw_name = Path(item.filename or "archivo.xlsx").name
                if Path(raw_name).suffix.lower() not in {".xlsx", ".xlsm"}:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Archivo no soportado '{raw_name}'. Solo se permiten .xlsx o .xlsm.",
                    )
                temp_file = tmp_dir / raw_name
                content = await item.read()
                temp_file.write_bytes(content)
                profile = ws.register_input_file(temp_file, alias=Path(raw_name).stem)
                uploaded.append(profile)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        return {
            "workspace_id": ws.workspace_id,
            "uploaded": uploaded,
            "inputs": ws.list_input_files(),
        }

    @app.get("/api/workspaces/{workspace_id}/files/{scope}/{filename}/preview")
    def preview_file(
        workspace_id: str,
        scope: str,
        filename: str,
        sheet: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        try:
            return rt.preview_excel_file(
                workspace_id=workspace_id,
                scope=scope,
                filename=filename,
                sheet_name=sheet,
                limit=limit,
            )
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/workspaces/{workspace_id}/files/output/{filename}/download")
    def download_output_file(workspace_id: str, filename: str) -> FileResponse:
        try:
            target = rt.resolve_scoped_file(workspace_id, "output", filename)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        return FileResponse(
            path=target,
            filename=target.name,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    # ------------------------------------------------------------------
    # Ejecución del Agente LangGraph (REST + Streaming SSE)
    # ------------------------------------------------------------------
    @app.post("/api/workspaces/{workspace_id}/chat", response_model=AgentExecutionResponse)
    def chat_invoke(workspace_id: str, req: ChatRequest) -> AgentExecutionResponse:
        ws = rt.get_workspace(workspace_id)
        try:
            llm = rt.resolve_llm()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = make_thread_config(thread_id=req.thread_id, user_id=req.user_id)
        initial = build_agent_initial_state(
            user_request=req.message,
            workspace_id=ws.workspace_id,
            max_retries=req.max_retries,
        )

        with sqlite_checkpointer(rt.sqlite_path) as cp:
            compiled = build_agent_graph(
                workspace=ws,
                llm=llm,
                checkpointer=cp,
                store=rt.memory.store,
                enable_human_in_the_loop=req.enable_human_in_the_loop,
            )
            compiled.invoke(initial, config=cfg)
            return _build_execution_response(compiled, ws.workspace_id, req.thread_id, cfg)

    @app.post("/api/workspaces/{workspace_id}/chat/stream")
    def chat_stream(workspace_id: str, req: ChatRequest) -> StreamingResponse:
        ws = rt.get_workspace(workspace_id)
        try:
            llm = rt.resolve_llm()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = make_thread_config(thread_id=req.thread_id, user_id=req.user_id)
        initial = build_agent_initial_state(
            user_request=req.message,
            workspace_id=ws.workspace_id,
            max_retries=req.max_retries,
        )

        def event_generator() -> Iterator[str]:
            try:
                with sqlite_checkpointer(rt.sqlite_path) as cp:
                    compiled = build_agent_graph(
                        workspace=ws,
                        llm=llm,
                        checkpointer=cp,
                        store=rt.memory.store,
                        enable_human_in_the_loop=req.enable_human_in_the_loop,
                    )
                    for mode, chunk in compiled.stream(
                        initial,
                        config=cfg,
                        stream_mode=["updates", "custom"],
                    ):
                        if mode == "custom" and isinstance(chunk, dict):
                            yield _sse_event("progress", chunk)
                        elif mode == "updates" and isinstance(chunk, dict):
                            for node_name, diff in chunk.items():
                                if node_name == "__interrupt__":
                                    continue
                                yield _sse_event("node_update", _sanitize_node_diff(node_name, diff))

                    final_resp = _build_execution_response(
                        compiled, ws.workspace_id, req.thread_id, cfg
                    )
                    if final_resp.status == "interrupted":
                        yield _sse_event("interrupt", final_resp.model_dump())
                    else:
                        yield _sse_event("done", final_resp.model_dump())
            except Exception as exc:
                yield _sse_event("error", {"detail": str(exc)})

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post(
        "/api/workspaces/{workspace_id}/threads/{thread_id}/resume",
        response_model=AgentExecutionResponse,
    )
    def resume_thread(
        workspace_id: str,
        thread_id: str,
        req: ResumeRequest,
    ) -> AgentExecutionResponse:
        ws = rt.get_workspace(workspace_id)
        try:
            llm = rt.resolve_llm()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = make_thread_config(thread_id=thread_id, user_id=req.user_id)
        with sqlite_checkpointer(rt.sqlite_path) as cp:
            compiled = build_agent_graph(
                workspace=ws,
                llm=llm,
                checkpointer=cp,
                store=rt.memory.store,
                enable_human_in_the_loop=req.enable_human_in_the_loop,
            )
            compiled.invoke(
                Command(resume={"action": req.action, "feedback": req.feedback}),
                config=cfg,
            )
            return _build_execution_response(compiled, ws.workspace_id, thread_id, cfg)

    @app.post("/api/workspaces/{workspace_id}/threads/{thread_id}/resume/stream")
    def resume_thread_stream(
        workspace_id: str,
        thread_id: str,
        req: ResumeRequest,
    ) -> StreamingResponse:
        ws = rt.get_workspace(workspace_id)
        try:
            llm = rt.resolve_llm()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = make_thread_config(thread_id=thread_id, user_id=req.user_id)

        def event_generator() -> Iterator[str]:
            try:
                with sqlite_checkpointer(rt.sqlite_path) as cp:
                    compiled = build_agent_graph(
                        workspace=ws,
                        llm=llm,
                        checkpointer=cp,
                        store=rt.memory.store,
                        enable_human_in_the_loop=req.enable_human_in_the_loop,
                    )
                    for mode, chunk in compiled.stream(
                        Command(resume={"action": req.action, "feedback": req.feedback}),
                        config=cfg,
                        stream_mode=["updates", "custom"],
                    ):
                        if mode == "custom" and isinstance(chunk, dict):
                            yield _sse_event("progress", chunk)
                        elif mode == "updates" and isinstance(chunk, dict):
                            for node_name, diff in chunk.items():
                                if node_name == "__interrupt__":
                                    continue
                                yield _sse_event("node_update", _sanitize_node_diff(node_name, diff))

                    final_resp = _build_execution_response(
                        compiled, ws.workspace_id, thread_id, cfg
                    )
                    if final_resp.status == "interrupted":
                        yield _sse_event("interrupt", final_resp.model_dump())
                    else:
                        yield _sse_event("done", final_resp.model_dump())
            except Exception as exc:
                yield _sse_event("error", {"detail": str(exc)})

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ------------------------------------------------------------------
    # Inspector LangGraph: Time-Travel, Mermaid y Memoria Store
    # ------------------------------------------------------------------
    @app.get("/api/workspaces/{workspace_id}/threads/{thread_id}/history")
    def get_thread_history(workspace_id: str, thread_id: str) -> dict[str, Any]:
        ws = rt.get_workspace(workspace_id)

        class _NoOpLLM:
            def bind_tools(self, _tools):
                return self

            def with_structured_output(self, _schema):
                return self

        with sqlite_checkpointer(rt.sqlite_path) as cp:
            compiled = build_agent_graph(
                workspace=ws,
                llm=_NoOpLLM(),
                checkpointer=cp,
                store=rt.memory.store,
                enable_human_in_the_loop=True,
            )
            timeline = list_thread_checkpoints(compiled, thread_id)
            return {
                "workspace_id": ws.workspace_id,
                "thread_id": thread_id,
                "checkpoints": timeline,
            }

    @app.post(
        "/api/workspaces/{workspace_id}/threads/{thread_id}/time-travel",
        response_model=AgentExecutionResponse,
    )
    def time_travel_thread(
        workspace_id: str,
        thread_id: str,
        req: TimeTravelRequest,
    ) -> AgentExecutionResponse:
        ws = rt.get_workspace(workspace_id)
        try:
            llm = rt.resolve_llm()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = make_thread_config(thread_id=thread_id, user_id=req.user_id)
        with sqlite_checkpointer(rt.sqlite_path) as cp:
            compiled = build_agent_graph(
                workspace=ws,
                llm=llm,
                checkpointer=cp,
                store=rt.memory.store,
                enable_human_in_the_loop=req.enable_human_in_the_loop,
            )
            replay_from_checkpoint(
                compiled_graph=compiled,
                thread_id=thread_id,
                checkpoint_id=req.checkpoint_id,
                state_updates=req.state_updates,
                as_node=req.as_node,
                user_id=req.user_id,
            )
            return _build_execution_response(compiled, ws.workspace_id, thread_id, cfg)

    @app.get("/api/workspaces/{workspace_id}/graph/mermaid")
    def get_graph_mermaid(workspace_id: str) -> dict[str, str]:
        return {
            "workspace_id": workspace_id,
            "mermaid": rt.get_mermaid_diagram(workspace_id),
        }

    @app.get("/api/memory/{user_id}/rules")
    def list_memory_rules(user_id: str) -> dict[str, Any]:
        return {"user_id": user_id, "rules": rt.memory.list_rules(user_id)}

    @app.post("/api/memory/{user_id}/rules")
    def add_memory_rule(user_id: str, req: RuleCreateRequest) -> dict[str, Any]:
        saved = rt.memory.add_rule(user_id, req.key, req.rule)
        return {"user_id": user_id, "saved": saved, "rules": rt.memory.list_rules(user_id)}

    @app.delete("/api/memory/{user_id}/rules/{key}")
    def delete_memory_rule(user_id: str, key: str) -> dict[str, Any]:
        rt.memory.delete_rule(user_id, key)
        return {"user_id": user_id, "deleted": key, "rules": rt.memory.list_rules(user_id)}

    return app


app = create_app()
