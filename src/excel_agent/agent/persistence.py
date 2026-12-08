"""Persistencia SQLite, Memoria a largo plazo (`Store`) y utilidades de Time-Travel.

Superpoderes de LangGraph cubiertos en este módulo:
1. **Checkpointer persistente (`SqliteSaver`)**: guarda automáticamente una foto
   (`snapshot`) del `State` tras cada nodo en una base SQLite local indexada por
   `thread_id`. Permite pausar (`interrupt`), reiniciar el proceso y reanudar.
2. **Memoria a largo plazo (`LangGraph Store`)**: almacena reglas y preferencias
   del usuario (ej. *"trata siempre numero_predial como texto"*) compartidas
   entre distintas sesiones (`thread_id`), con respaldo opcional en disco JSON.
3. **Time-Travel (`get_state_history` + `update_state` + replay)**: permite
   inspeccionar cualquier estado histórico de una ejecución, retroceder y
   bifurcar un nuevo camino sin perder el historial original.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.memory import InMemoryStore

from excel_agent.config import DATA_DIR

DEFAULT_CHECKPOINTS_DIR: Path = DATA_DIR / "checkpoints"
DEFAULT_SQLITE_PATH: Path = DEFAULT_CHECKPOINTS_DIR / "excel_agent_state.sqlite"
DEFAULT_MEMORY_JSON_PATH: Path = DEFAULT_CHECKPOINTS_DIR / "domain_memory.json"


def make_thread_config(
    thread_id: str,
    user_id: str = "default",
    checkpoint_id: str | None = None,
) -> dict[str, Any]:
    """Construye el diccionario `config` estándar que LangGraph usa para sesiones."""
    configurable: dict[str, Any] = {
        "thread_id": thread_id,
        "user_id": user_id,
    }
    if checkpoint_id:
        configurable["checkpoint_id"] = checkpoint_id
        configurable["checkpoint_ns"] = ""
    return {"configurable": configurable}


@contextmanager
def sqlite_checkpointer(db_path: Path = DEFAULT_SQLITE_PATH) -> Iterator[SqliteSaver]:
    """Abre un `SqliteSaver` listo para compilar con LangGraph y cierra la conexión al salir."""
    target = Path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target), check_same_thread=False)
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        yield saver
    finally:
        conn.close()


class DomainMemoryStore:
    """Wrapper limpio sobre `InMemoryStore` de LangGraph con respaldo opcional en JSON.

    Las reglas se guardan bajo el namespace `("excel_agent", user_id, "domain_rules")`
    y pueden consultarse desde cualquier nodo de LangGraph mediante el parámetro `store`.
    """

    def __init__(self, storage_path: Path | None = None) -> None:
        self.store = InMemoryStore()
        self.storage_path = Path(storage_path) if storage_path else None
        if self.storage_path and self.storage_path.exists():
            self._load_from_disk()

    @staticmethod
    def namespace_for(user_id: str) -> tuple[str, str, str]:
        return ("excel_agent", user_id, "domain_rules")

    def _load_from_disk(self) -> None:
        if not self.storage_path or not self.storage_path.exists():
            return
        raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
        for user_id, entries in raw.items():
            ns = self.namespace_for(user_id)
            for key, payload in entries.items():
                self.store.put(ns, key, payload)

    def _persist_to_disk(self) -> None:
        if not self.storage_path:
            return
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        # Reconstruimos el snapshot desde los namespaces registrados bajo ("excel_agent",)
        serialized: dict[str, dict[str, Any]] = {}
        for ns in self.store.list_namespaces(prefix=("excel_agent",)):
            if len(ns) == 3 and ns[2] == "domain_rules":
                user_id = ns[1]
                items = self.store.search(ns)
                if items:
                    serialized[user_id] = {item.key: item.value for item in items}
        self.storage_path.write_text(
            json.dumps(serialized, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def add_rule(self, user_id: str, key: str, rule_text: str) -> dict[str, Any]:
        """Guarda o actualiza una regla de negocio persistente para `user_id`."""
        payload = {
            "rule": rule_text.strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.store.put(self.namespace_for(user_id), key, payload)
        self._persist_to_disk()
        return {"key": key, **payload}

    def list_rules(self, user_id: str) -> list[dict[str, Any]]:
        """Devuelve todas las reglas almacenadas para `user_id`."""
        items = self.store.search(self.namespace_for(user_id))
        return [
            {
                "key": item.key,
                "rule": item.value.get("rule", ""),
                "updated_at": item.value.get("updated_at", ""),
            }
            for item in sorted(items, key=lambda i: i.key)
        ]

    def delete_rule(self, user_id: str, key: str) -> None:
        """Elimina una regla de negocio del usuario."""
        self.store.delete(self.namespace_for(user_id), key)
        self._persist_to_disk()


def list_thread_checkpoints(compiled_graph, thread_id: str) -> list[dict[str, Any]]:
    """Lista la línea de tiempo de checkpoints guardados para `thread_id` (más antiguo -> más reciente)."""
    snapshots = list(compiled_graph.get_state_history(make_thread_config(thread_id)))
    timeline: list[dict[str, Any]] = []

    for snap in reversed(snapshots):
        cfg = snap.config.get("configurable", {})
        parent_cfg = (snap.parent_config or {}).get("configurable", {})
        values = snap.values or {}
        tasks = snap.tasks or ()
        has_interrupt = any(getattr(t, "interrupts", None) for t in tasks)

        timeline.append(
            {
                "checkpoint_id": cfg.get("checkpoint_id"),
                "parent_checkpoint_id": parent_cfg.get("checkpoint_id"),
                "step": (snap.metadata or {}).get("step"),
                "next": list(snap.next),
                "plan_route": values.get("plan_route"),
                "human_decision": values.get("human_decision"),
                "generated_files": values.get("generated_files", []),
                "interrupted": has_interrupt,
            }
        )
    return timeline


def replay_from_checkpoint(
    compiled_graph,
    thread_id: str,
    checkpoint_id: str,
    state_updates: dict[str, Any] | None = None,
    as_node: str | None = None,
    user_id: str = "default",
) -> dict[str, Any]:
    """Viaja a un checkpoint anterior (Time-Travel) y reanuda o bifurca la ejecución."""
    target_config = make_thread_config(
        thread_id=thread_id,
        user_id=user_id,
        checkpoint_id=checkpoint_id,
    )
    if state_updates is not None:
        # `update_state` crea un nuevo checkpoint bifurcado sobre el pasado sin borrar el original
        forked_config = compiled_graph.update_state(
            target_config,
            values=state_updates,
            as_node=as_node,
        )
        return compiled_graph.invoke(None, config=forked_config)

    return compiled_graph.invoke(None, config=target_config)
