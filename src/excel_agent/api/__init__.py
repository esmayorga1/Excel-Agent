"""Módulo API FastAPI + SSE de Excel Agent (Fase 4)."""

from excel_agent.api.app import app, create_app
from excel_agent.api.runtime import AgentRuntime

__all__ = ["AgentRuntime", "app", "create_app"]
