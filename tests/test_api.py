"""Pruebas completas de la API FastAPI + Streaming SSE (Fase 4)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from excel_agent.agent import ExecutionPlan
from excel_agent.agent.demo import ScriptedDemoLLM
from excel_agent.api import AgentRuntime, create_app


def _parse_sse_frames(raw_text: str) -> list[tuple[str, dict]]:
    frames: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_line = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_line = line.split(":", 1)[1].strip()
        frames.append((event_name, json.loads(data_line)))
    return frames


def _build_test_client(tmp_path: Path, plan: ExecutionPlan) -> TestClient:
    runtime = AgentRuntime(
        workspaces_dir=tmp_path / "workspaces",
        sqlite_path=tmp_path / "checkpoints" / "api_test.sqlite",
        memory_json_path=tmp_path / "checkpoints" / "memory.json",
        llm_factory=lambda: ScriptedDemoLLM(plan=plan, responses=[]),
    )
    return TestClient(create_app(runtime=runtime))


def test_health_workspaces_upload_preview_and_mermaid(
    tmp_path: Path,
    sample_excel_path: Path,
) -> None:
    plan = ExecutionPlan(intent="Info", route="direct", direct_answer="OK")
    client = _build_test_client(tmp_path, plan)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    created = client.post("/api/workspaces", json={"workspace_id": "ws_predial"})
    assert created.status_code == 200
    assert created.json()["workspace_id"] == "ws_predial"

    # Carga multipart real de un archivo .xlsx
    with sample_excel_path.open("rb") as fh:
        upload = client.post(
            "/api/workspaces/ws_predial/files/upload",
            files=[
                (
                    "files",
                    (
                        "predios_subidos.xlsx",
                        fh,
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                )
            ],
        )
    assert upload.status_code == 200
    assert len(upload.json()["uploaded"]) == 1

    # Rechazar archivos no Excel
    bad_upload = client.post(
        "/api/workspaces/ws_predial/files/upload",
        files=[("files", ("notas.txt", b"hola", "text/plain"))],
    )
    assert bad_upload.status_code == 400

    # Listar archivos y verificar integridad
    listed = client.get("/api/workspaces/ws_predial/files")
    assert listed.status_code == 200
    assert listed.json()["inputs_unchanged"] is True
    assert len(listed.json()["inputs"]) == 1

    # Vista previa tabular JSON
    preview = client.get(
        "/api/workspaces/ws_predial/files/input/predios_subidos.xlsx/preview?limit=5"
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["total_rows"] == 10
    assert body["preview_count"] == 5
    assert "numero_predial" in body["protected_text_columns"]
    assert body["rows"][0]["numero_predial"] == "001000010002000300040005000601"

    # Diagrama Mermaid del grafo
    mermaid = client.get("/api/workspaces/ws_predial/graph/mermaid")
    assert mermaid.status_code == 200
    assert "human_approval" in mermaid.json()["mermaid"]
    assert "predial_cleaning_subgraph" in mermaid.json()["mermaid"]


def test_memory_rules_crud_endpoints(tmp_path: Path) -> None:
    plan = ExecutionPlan(intent="Info", route="direct", direct_answer="OK")
    client = _build_test_client(tmp_path, plan)

    add_resp = client.post(
        "/api/memory/edison/rules",
        json={"key": "predial_texto", "rule": "Conservar siempre numero_predial como texto."},
    )
    assert add_resp.status_code == 200
    assert len(add_resp.json()["rules"]) == 1

    get_resp = client.get("/api/memory/edison/rules")
    assert get_resp.status_code == 200
    assert get_resp.json()["rules"][0]["key"] == "predial_texto"

    del_resp = client.delete("/api/memory/edison/rules/predial_texto")
    assert del_resp.status_code == 200
    assert del_resp.json()["rules"] == []


def test_sse_stream_human_in_the_loop_resume_download_and_timetravel(tmp_path: Path) -> None:
    plan = ExecutionPlan(
        intent="Depurar predios_2025",
        route="subgraph",
        requires_human_approval=True,
        approval_reason="Se eliminarán 3 duplicados y se generará un Excel depurado.",
        steps=["Inspeccionar predios_2025", "Depurar duplicados", "Validar integridad"],
        target_file_alias="predios_2025",
    )
    client = _build_test_client(tmp_path, plan)

    # Sembrar los 2 archivos demo en 1 clic
    seed = client.post("/api/workspaces/demo_sse/seed-demo")
    assert seed.status_code == 200
    assert seed.json()["seeded_files"] == ["predios_2025", "avaluos_2026"]

    # 1. Ejecutar /chat/stream -> debe emitir progreso, node_updates y pausarse con `interrupt`
    stream_resp = client.post(
        "/api/workspaces/demo_sse/chat/stream",
        json={
            "message": "Depura los duplicados de predios_2025",
            "thread_id": "hilo_sse_1",
            "user_id": "edison",
            "enable_human_in_the_loop": True,
        },
    )
    assert stream_resp.status_code == 200
    assert "text/event-stream" in stream_resp.headers["content-type"]

    frames = _parse_sse_frames(stream_resp.text)
    event_names = [name for name, _ in frames]
    assert "progress" in event_names
    assert "node_update" in event_names
    assert event_names[-1] == "interrupt"

    interrupt_data = frames[-1][1]
    assert interrupt_data["status"] == "interrupted"
    assert interrupt_data["interrupt_payload"]["type"] == "approval_request"

    # 2. Reanudar en SSE con aprobación humana (`Command(resume=...)`)
    resume_resp = client.post(
        "/api/workspaces/demo_sse/threads/hilo_sse_1/resume/stream",
        json={"action": "approve", "feedback": "Aprobado desde la UI", "user_id": "edison"},
    )
    assert resume_resp.status_code == 200
    resume_frames = _parse_sse_frames(resume_resp.text)
    assert resume_frames[-1][0] == "done"

    done_payload = resume_frames[-1][1]
    assert done_payload["status"] == "completed"
    assert done_payload["verification_passed"] is True
    assert len(done_payload["generated_files"]) == 1
    out_filename = done_payload["generated_files"][0]

    # 3. Descargar el Excel generado (.xlsx real)
    download = client.get(f"/api/workspaces/demo_sse/files/output/{out_filename}/download")
    assert download.status_code == 200
    assert download.content[:2] == b"PK"  # Firma ZIP de archivo .xlsx válido

    # 4. Consultar historial de checkpoints y ejecutar Time-Travel
    hist_resp = client.get("/api/workspaces/demo_sse/threads/hilo_sse_1/history")
    assert hist_resp.status_code == 200
    checkpoints = hist_resp.json()["checkpoints"]
    assert len(checkpoints) >= 6

    pre_responder = next(cp for cp in checkpoints if cp["next"] == ["responder"])
    tt_resp = client.post(
        "/api/workspaces/demo_sse/threads/hilo_sse_1/time-travel",
        json={
            "checkpoint_id": pre_responder["checkpoint_id"],
            "user_id": "edison",
            "state_updates": {
                "human_decision": "rejected",
                "human_feedback": "Cancelación vía API Time-Travel",
            },
            "as_node": "human_approval",
        },
    )
    assert tt_resp.status_code == 200
    assert "Cancelación vía API Time-Travel" in tt_resp.json()["final_answer"]
