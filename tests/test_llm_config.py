"""Pruebas de configuración segura de OpenRouter sin llamadas de red reales."""

from __future__ import annotations

import pytest

from excel_agent.llm import (
    DEFAULT_OPENROUTER_BASE_URL,
    DEFAULT_OPENROUTER_MODEL,
    LLMSettings,
    get_openrouter_llm,
    is_openrouter_configured,
    load_llm_settings,
)


def test_load_llm_settings_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemini-2.5-flash")
    monkeypatch.setenv("OPENROUTER_TEMPERATURE", "0.2")

    settings = load_llm_settings(load_env_file=False)
    assert settings.api_key == "sk-or-v1-test-key"
    assert settings.model == "google/gemini-2.5-flash"
    assert settings.base_url == DEFAULT_OPENROUTER_BASE_URL
    assert settings.temperature == 0.2
    assert is_openrouter_configured(load_env_file=False) is True


def test_get_openrouter_llm_rejects_missing_or_placeholder_key() -> None:
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        get_openrouter_llm(LLMSettings(api_key=""))

    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        get_openrouter_llm(LLMSettings(api_key="sk-or-v1-reemplaza-con-tu-clave"))


def test_get_openrouter_llm_creates_chat_openai_instance() -> None:
    llm = get_openrouter_llm(
        LLMSettings(
            api_key="sk-or-v1-dummy-key",
            model=DEFAULT_OPENROUTER_MODEL,
            temperature=0.0,
        )
    )
    assert llm.model_name == DEFAULT_OPENROUTER_MODEL
    assert llm.openai_api_base == DEFAULT_OPENROUTER_BASE_URL
    assert llm.temperature == 0.0
