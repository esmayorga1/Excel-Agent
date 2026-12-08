"""Fábrica de modelos LLM conectada a OpenRouter (compatible con API OpenAI).

Tecnologías en este módulo:
- Python estándar (`os`, `dataclasses`): lectura limpia de variables de entorno.
- `python-dotenv`: carga automática del archivo `.env` local (ignorado en Git).
- `langchain-openai` (`ChatOpenAI`): cliente compatible con LangGraph y con
  OpenRouter mediante `base_url="https://openrouter.ai/api/v1"`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini"


@dataclass(frozen=True)
class LLMSettings:
    """Configuración tipada para instanciar el modelo de OpenRouter."""

    api_key: str
    model: str = DEFAULT_OPENROUTER_MODEL
    base_url: str = DEFAULT_OPENROUTER_BASE_URL
    temperature: float = 0.0
    app_name: str = "Excel Agent LangGraph"


def load_llm_settings(load_env_file: bool = True) -> LLMSettings:
    """Lee la configuración de OpenRouter desde las variables de entorno."""
    if load_env_file:
        load_dotenv()

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    model = os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip() or DEFAULT_OPENROUTER_MODEL
    base_url = (
        os.getenv("OPENROUTER_BASE_URL", DEFAULT_OPENROUTER_BASE_URL).strip()
        or DEFAULT_OPENROUTER_BASE_URL
    )
    temperature_raw = os.getenv("OPENROUTER_TEMPERATURE", "0.0").strip()
    try:
        temperature = float(temperature_raw)
    except ValueError as exc:
        raise ValueError(
            f"OPENROUTER_TEMPERATURE debe ser un número válido; recibido: {temperature_raw!r}"
        ) from exc

    app_name = os.getenv("OPENROUTER_APP_NAME", "Excel Agent LangGraph").strip() or "Excel Agent LangGraph"

    return LLMSettings(
        api_key=api_key,
        model=model,
        base_url=base_url,
        temperature=temperature,
        app_name=app_name,
    )


def is_openrouter_configured(load_env_file: bool = True) -> bool:
    """Indica si existe una clave de OpenRouter configurada sin exponer su valor."""
    settings = load_llm_settings(load_env_file=load_env_file)
    return bool(settings.api_key and not settings.api_key.startswith("sk-or-v1-reemplaza"))


def get_openrouter_llm(settings: LLMSettings | None = None) -> ChatOpenAI:
    """Crea una instancia `ChatOpenAI` apuntando a OpenRouter lista para LangGraph."""
    resolved = settings or load_llm_settings()
    if not resolved.api_key or resolved.api_key.startswith("sk-or-v1-reemplaza"):
        raise ValueError(
            "No se encontró una clave válida en OPENROUTER_API_KEY. "
            "Crea un archivo `.env` a partir de `.env.example` y configura tu API key de OpenRouter."
        )

    return ChatOpenAI(
        model=resolved.model,
        api_key=resolved.api_key,
        base_url=resolved.base_url,
        temperature=resolved.temperature,
        default_headers={
            "X-Title": resolved.app_name,
        },
    )
