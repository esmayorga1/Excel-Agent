"""Esquemas Pydantic de entrada y salida para la API FastAPI de Excel Agent."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class WorkspaceCreateRequest(BaseModel):
    workspace_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Identificador amigable del espacio de trabajo (ej. 'analisis_predial').",
    )


class RuleCreateRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    rule: str = Field(..., min_length=3, max_length=500)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Instrucción en lenguaje natural.")
    thread_id: str = Field(default="default_thread", min_length=1, max_length=80)
    user_id: str = Field(default="default", min_length=1, max_length=64)
    enable_human_in_the_loop: bool = Field(
        default=True,
        description="Si es True, pausa con `interrupt()` ante acciones sensibles.",
    )
    max_retries: int = Field(default=2, ge=0, le=5)


class ResumeRequest(BaseModel):
    action: Literal["approve", "reject", "modify"]
    feedback: str = Field(default="", max_length=1000)
    user_id: str = Field(default="default", min_length=1, max_length=64)
    enable_human_in_the_loop: bool = Field(default=True)


class TimeTravelRequest(BaseModel):
    checkpoint_id: str = Field(..., min_length=1)
    user_id: str = Field(default="default", min_length=1, max_length=64)
    enable_human_in_the_loop: bool = Field(default=True)
    state_updates: dict[str, Any] | None = Field(default=None)
    as_node: str | None = Field(default=None)


class AgentExecutionResponse(BaseModel):
    status: Literal["completed", "interrupted"]
    thread_id: str
    workspace_id: str
    final_answer: str = ""
    plan: dict[str, Any] | None = None
    plan_route: str | None = None
    plan_steps: list[str] = Field(default_factory=list)
    human_decision: str | None = None
    generated_files: list[str] = Field(default_factory=list)
    verification_passed: bool | None = None
    verification_errors: list[str] = Field(default_factory=list)
    interrupt_payload: dict[str, Any] | None = None
    execution_log: list[str] = Field(default_factory=list)
    checkpoints_count: int = 0
