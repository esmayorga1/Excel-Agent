"""Construcción y compilación del Grafo Agéntico (Fases 2 y 3) en LangGraph.

Arquitectura completa de nodos y superpoderes de LangGraph integrados:
1. `profile_workspace`: perfila archivos del workspace y carga reglas del usuario
   desde `LangGraph Store` (memoria a largo plazo entre sesiones).
2. `planner`: genera `ExecutionPlan` (*Structured Output*) y decide la ruta.
3. `human_approval` (*Human-in-the-Loop*): cuando `enable_human_in_the_loop=True`
   y el plan requiere confirmación, pausa el grafo con `interrupt()` y reanuda
   con `Command(resume={"action": "approve" | "reject" | "modify", ...})`.
4. `predial_cleaning_subgraph`: compone y ejecuta el grafo compilado de Fase 1.
5. `executor` <-> `tools` (`ToolNode`): ejecución autónoma de herramientas seguras.
6. `verifier`: auditoría determinista (`SHA-256`, formato texto `@`) + ciclo de
   autocorrección hacia `executor` hasta `max_retries`.
7. `responder`: síntesis final en español.
8. `checkpointer` (`SqliteSaver`): persistencia por `thread_id` y *Time-Travel*.
9. `get_stream_writer()`: eventos personalizados de progreso (`stream_mode="custom"`).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from excel_agent.agent.persistence import DomainMemoryStore
from excel_agent.agent.state import AgentGraphState, ExecutionPlan
from excel_agent.config import DOCS_DIR
from excel_agent.graph import build_excel_graph
from excel_agent.llm import get_openrouter_llm
from excel_agent.services import (
    ExcelWorkspace,
    list_sql_table_names,
    verify_key_column_is_text,
)
from excel_agent.state import build_initial_state as build_phase1_state
from excel_agent.tools import create_workspace_tools

logger = logging.getLogger("excel_agent.agent")
DEFAULT_AGENT_MERMAID_FILE: Path = DOCS_DIR / "agent_graph_v2.mmd"
DEFAULT_AGENT_V3_MERMAID_FILE: Path = DOCS_DIR / "agent_graph_v3.mmd"


def _emit_progress(stage: str, progress: int, message: str) -> None:
    """Emite un evento de progreso personalizado (`stream_mode='custom'`) si hay stream activo."""
    try:
        writer = get_stream_writer()
        if writer:
            writer({"stage": stage, "progress": progress, "message": message})
    except Exception:
        # En invoke() o pruebas sin stream custom, get_stream_writer puede no aplicar
        pass


def _extract_last_user_request(state: AgentGraphState) -> str:
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            return str(msg.content)
    return ""


def _parse_tool_error(message: ToolMessage) -> str | None:
    content = message.content
    if isinstance(content, str):
        try:
            payload = json.loads(content)
            if isinstance(payload, dict) and payload.get("ok") is False:
                return str(payload.get("error", "Error en herramienta sin detalle."))
        except json.JSONDecodeError:
            if "error" in content.lower():
                return content
    return None


def _collect_recent_tool_errors(messages: list[Any]) -> list[str]:
    """Revisa si el último bloque de ToolMessages produjo errores aún sin corregir."""
    errors: list[str] = []
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            err = _parse_tool_error(msg)
            if err:
                errors.append(f"Herramienta '{msg.name}': {err}")
        elif isinstance(msg, AIMessage):
            if getattr(msg, "tool_calls", None):
                break
            continue
        elif isinstance(msg, HumanMessage):
            break
    errors.reverse()
    return errors


def _load_rules_from_store(store: BaseStore | None, config: RunnableConfig) -> list[str]:
    if store is None:
        return []
    user_id = (config.get("configurable") or {}).get("user_id", "default")
    items = store.search(DomainMemoryStore.namespace_for(user_id))
    return [
        str(item.value.get("rule", "")).strip()
        for item in sorted(items, key=lambda i: i.key)
        if item.value.get("rule")
    ]


def build_agent_graph(
    workspace: ExcelWorkspace,
    llm: Any | None = None,
    planner_llm: Any | None = None,
    checkpointer: Any | None = None,
    store: BaseStore | None = None,
    enable_human_in_the_loop: bool = False,
):
    """Construye y compila el grafo agéntico vinculado a `workspace`, `checkpointer` y `store`."""
    resolved_llm = llm or get_openrouter_llm()
    resolved_planner_llm = planner_llm or resolved_llm

    tools = create_workspace_tools(workspace)
    tool_node = ToolNode(tools)
    llm_with_tools = resolved_llm.bind_tools(tools)

    # Reutilizamos el grafo de la Fase 1 como Subgrafo compilado
    phase1_subgraph = build_excel_graph()

    # ------------------------------------------------------------------
    # Nodo 1: profile_workspace (contexto Excel + reglas del Store)
    # ------------------------------------------------------------------
    def profile_workspace(
        state: AgentGraphState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        _emit_progress("profile_workspace", 15, "Perfilando archivos Excel y cargando memoria...")
        context_summary = workspace.get_llm_context_summary()
        sql_tables = list_sql_table_names(workspace)
        existing_outputs = [o["filename"] for o in workspace.list_output_files()]
        domain_rules = _load_rules_from_store(store, config)

        logger.info(
            "[Agente:profile_workspace] Workspace='%s' | tablas_sql=%s | reglas_memoria=%d",
            workspace.workspace_id,
            list(sql_tables.keys()),
            len(domain_rules),
        )
        return {
            "workspace_id": workspace.workspace_id,
            "workspace_context": context_summary,
            "sql_tables": sql_tables,
            "initial_output_filenames": existing_outputs,
            "domain_rules": domain_rules,
            "human_decision": "not_required",
            "human_feedback": "",
            "execution_log": [
                f"[profile_workspace] archivos={len(workspace.list_input_files())}, "
                f"tablas_sql={list(sql_tables.keys())}, reglas={len(domain_rules)}"
            ],
        }

    # ------------------------------------------------------------------
    # Nodo 2: planner (Structured Output -> ExecutionPlan)
    # ------------------------------------------------------------------
    def planner(state: AgentGraphState) -> dict[str, Any]:
        _emit_progress("planner", 30, "Planificando pasos de análisis sobre Excel...")
        user_request = _extract_last_user_request(state)
        rules_block = ""
        if state.get("domain_rules"):
            formatted_rules = "\n".join(f"- {r}" for r in state["domain_rules"])
            rules_block = f"\n\nReglas persistentes del usuario (Memoria Store):\n{formatted_rules}"

        system_prompt = (
            "Eres el planificador de Excel Agent, un sistema profesional sobre archivos Excel.\n"
            "Analiza la solicitud del usuario y el esquema del workspace, y devuelve un ExecutionPlan.\n\n"
            "Reglas de enrutamiento:\n"
            "- Usa route='direct' únicamente si la pregunta se responde por completo mirando "
            "el esquema actual (ej. cuántas columnas o qué archivos hay) sin ejecutar cálculos ni generar archivos.\n"
            "- Usa route='subgraph' si el usuario solicita exclusivamente depurar/eliminar duplicados "
            "prediales estándar en un solo archivo del workspace.\n"
            "- Usa route='execute' para cualquier consulta analítica SQL, filtro, cruce (JOIN), "
            "comparación/diff entre archivos, agrupación o exportación de nuevos archivos Excel.\n"
            "- Marca requires_human_approval=True si la operación genera archivos Excel oficiales, "
            "elimina registros duplicados o cruza/modifica volúmenes relevantes de información.\n\n"
            f"Contexto del workspace:\n{state.get('workspace_context', '')}\n\n"
            f"Tablas SQL disponibles en DuckDB: {state.get('sql_tables', {})}"
            f"{rules_block}"
        )

        try:
            structured_planner = resolved_planner_llm.with_structured_output(ExecutionPlan)
            plan_obj: ExecutionPlan = structured_planner.invoke(
                [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=user_request),
                ]
            )
        except Exception as exc:
            logger.warning(
                "[Agente:planner] Structured output no disponible (%s); usando ruta 'execute'.",
                exc,
            )
            plan_obj = ExecutionPlan(
                intent=user_request[:120],
                route="execute",
                steps=["Analizar la solicitud con herramientas seguras del workspace."],
            )

        plan_dict = plan_obj.model_dump()
        logger.info(
            "[Agente:planner] Ruta=%r | requiere_aprobacion=%s | pasos=%s",
            plan_obj.route,
            plan_obj.requires_human_approval,
            plan_obj.steps,
        )
        return {
            "plan": plan_dict,
            "plan_route": plan_obj.route,
            "plan_steps": plan_obj.steps,
            "execution_log": [
                f"[planner] route={plan_obj.route}, approval={plan_obj.requires_human_approval}, steps={len(plan_obj.steps)}"
            ],
        }

    # ------------------------------------------------------------------
    # Nodo 2B: human_approval (Human-in-the-Loop con `interrupt()`)
    # ------------------------------------------------------------------
    def human_approval(state: AgentGraphState) -> dict[str, Any]:
        plan = state.get("plan") or {}
        _emit_progress(
            "human_approval",
            45,
            "Esperando confirmación humana antes de ejecutar el plan...",
        )

        # `interrupt()` pausa el grafo y guarda el snapshot en el Checkpointer (SQLite).
        # Al reanudar con `Command(resume=...)`, `decision_payload` recibe la respuesta humana.
        decision_payload = interrupt(
            {
                "type": "approval_request",
                "intent": plan.get("intent", ""),
                "route": state.get("plan_route", "execute"),
                "steps": state.get("plan_steps", []),
                "reason": plan.get("approval_reason")
                or "La operación generará o transformará archivos Excel en el workspace.",
                "options": ["approve", "reject", "modify"],
            }
        )

        if isinstance(decision_payload, str):
            action = decision_payload.strip().lower()
            feedback = ""
        elif isinstance(decision_payload, dict):
            action = str(decision_payload.get("action", "reject")).strip().lower()
            feedback = str(decision_payload.get("feedback", "")).strip()
        else:
            action = "reject"
            feedback = ""

        if action == "approve":
            logger.info("[Agente:human_approval] Plan APROBADO por el usuario.")
            return {
                "human_decision": "approved",
                "human_feedback": feedback,
                "execution_log": ["[human_approval] decision=approved"],
            }

        if action == "modify":
            logger.info("[Agente:human_approval] Usuario solicitó MODIFICAR el plan: %s", feedback)
            return {
                "human_decision": "modified",
                "human_feedback": feedback,
                "messages": [
                    HumanMessage(
                        content=f"Ajusta el plan anterior teniendo en cuenta esta instrucción del usuario: {feedback}"
                    )
                ],
                "execution_log": [f"[human_approval] decision=modified | {feedback}"],
            }

        logger.warning("[Agente:human_approval] Plan RECHAZADO por el usuario.")
        return {
            "human_decision": "rejected",
            "human_feedback": feedback or "Operación cancelada por el usuario.",
            "verification_passed": True,
            "execution_log": ["[human_approval] decision=rejected"],
        }

    # ------------------------------------------------------------------
    # Nodo 3A: predial_cleaning_subgraph (Subgrafo compilado de Fase 1)
    # ------------------------------------------------------------------
    def predial_cleaning_subgraph(state: AgentGraphState) -> dict[str, Any]:
        _emit_progress(
            "predial_cleaning_subgraph",
            65,
            "Ejecutando subgrafo determinista de depuración predial (Fase 1)...",
        )
        plan = state.get("plan", {})
        inputs = workspace.list_input_files()
        if not inputs:
            return {
                "verification_passed": False,
                "verification_errors": ["No hay archivos cargados en el workspace para depurar."],
                "execution_log": ["[predial_cleaning_subgraph] Sin archivos cargados"],
            }

        target_alias = plan.get("target_file_alias") or inputs[0]["alias"]
        file_info = workspace.get_input_file(target_alias)
        sheet_name = file_info["sheets"][0]["sheet_name"]
        key_column = plan.get("target_key_column") or "numero_predial"

        output_path = workspace.allocate_output_path(f"{file_info['alias']}_depurado.xlsx")
        p1_initial = build_phase1_state(
            input_path=file_info["path"],
            output_path=output_path,
            sheet_name=sheet_name,
            key_column=key_column,
        )

        logger.info(
            "[Agente:predial_cleaning_subgraph] Invocando subgrafo Fase 1 sobre '%s' (llave='%s')",
            file_info["alias"],
            key_column,
        )
        p1_result = phase1_subgraph.invoke(p1_initial)

        generated: list[str] = []
        if p1_result.get("output_created") and output_path.exists():
            workspace.register_output_file(
                output_path,
                description=f"Depuración predial ejecutada mediante subgrafo Fase 1 sobre {file_info['alias']}",
            )
            generated.append(output_path.name)

        summary_msg = p1_result.get("summary", "Subgrafo Fase 1 ejecutado.")
        return {
            "subgraph_result": dict(p1_result),
            "generated_files": generated,
            "messages": [AIMessage(content=summary_msg)],
            "execution_log": [
                f"[predial_cleaning_subgraph] status={p1_result.get('status')}, output={generated}"
            ],
        }

    # ------------------------------------------------------------------
    # Nodo 3B: executor (LLM con herramientas enlazadas -> ToolNode)
    # ------------------------------------------------------------------
    def executor(state: AgentGraphState) -> dict[str, Any]:
        _emit_progress("executor", 65, "Ejecutando herramientas especializadas sobre Excel...")
        plan_steps = "\n".join(f"- {s}" for s in state.get("plan_steps", []))
        rules_block = ""
        if state.get("domain_rules"):
            formatted_rules = "\n".join(f"- {r}" for r in state["domain_rules"])
            rules_block = f"\n\nReglas obligatorias del usuario (Memoria Store):\n{formatted_rules}"

        system_prompt = (
            "Eres el ejecutor experto de Excel Agent. Responde siempre en español.\n"
            "Dispones de herramientas seguras para consultar SQL (DuckDB solo lectura), "
            "cruzar archivos, comparar/diff, depurar duplicados y exportar nuevos Excel.\n"
            "Reglas estrictas:\n"
            "1. NUNCA inventes datos ni números: usa las herramientas para calcular.\n"
            "2. NUNCA intentes modificar los archivos originales.\n"
            "3. Si una herramienta devuelve `ok: false`, lee el error exacto, corrige "
            "el nombre de columna/tabla o la consulta SQL y vuelve a intentarlo.\n"
            "4. Cuando ya tengas toda la información y los archivos solicitados, entrega "
            "una respuesta clara y concisa al usuario.\n\n"
            f"Plan sugerido:\n{plan_steps}\n\n"
            f"Contexto del workspace:\n{state.get('workspace_context', '')}\n\n"
            f"Tablas SQL disponibles: {state.get('sql_tables', {})}"
            f"{rules_block}"
        )

        response = llm_with_tools.invoke(
            [SystemMessage(content=system_prompt), *state.get("messages", [])]
        )

        tool_calls = getattr(response, "tool_calls", None) or []
        called_names = [tc.get("name", "?") for tc in tool_calls]
        logger.info(
            "[Agente:executor] Respuesta generada | tool_calls=%s",
            called_names,
        )
        return {
            "messages": [response],
            "execution_log": [
                f"[executor] tool_calls={called_names if called_names else 'ninguna (respuesta lista)'}"
            ],
        }

    # ------------------------------------------------------------------
    # Nodo 4: verifier (auditoría determinista + gatillo de autocorrección)
    # ------------------------------------------------------------------
    def verifier(state: AgentGraphState) -> dict[str, Any]:
        _emit_progress("verifier", 85, "Verificando integridad SHA-256 y formato texto @...")
        errors: list[str] = []
        retry_count = state.get("retry_count", 0)
        max_retries = state.get("max_retries", 2)

        inputs_ok, input_errors = workspace.verify_all_inputs_unchanged()
        if not inputs_ok:
            errors.extend(input_errors)

        initial_outputs = set(state.get("initial_output_filenames", []))
        current_outputs = workspace.list_output_files()
        new_outputs = [o for o in current_outputs if o["filename"] not in initial_outputs]
        generated_names = [o["filename"] for o in new_outputs]

        for out_info in new_outputs:
            out_path = Path(out_info["path"])
            if not out_path.exists():
                errors.append(f"El archivo generado '{out_info['filename']}' no existe en disco.")
                continue
            for sheet in out_info.get("sheets", []):
                for protected_col in sheet.get("protected_text_columns", []):
                    if sheet.get("row_count", 0) > 0:
                        is_text, text_errs = verify_key_column_is_text(
                            out_path,
                            sheet_name=sheet["sheet_name"],
                            key_column=protected_col,
                        )
                        if not is_text:
                            errors.extend(text_errs)

        tool_errors = _collect_recent_tool_errors(state.get("messages", []))
        errors.extend(tool_errors)

        subgraph_res = state.get("subgraph_result")
        if subgraph_res and subgraph_res.get("validation_passed") is False:
            errors.extend(subgraph_res.get("validation_errors", ["Falló la validación del subgrafo."]))

        validation_passed = len(errors) == 0
        can_retry = (
            not validation_passed
            and state.get("plan_route") == "execute"
            and retry_count < max_retries
        )

        logger.info(
            "[Agente:verifier] passed=%s | outputs=%s | retry=%d/%d | errors=%s",
            validation_passed,
            generated_names,
            retry_count,
            max_retries,
            errors,
        )

        updates: dict[str, Any] = {
            "generated_files": generated_names,
            "verification_passed": validation_passed,
            "verification_errors": errors,
            "needs_retry": can_retry,
            "execution_log": [
                f"[verifier] passed={validation_passed}, outputs={generated_names}, retry={can_retry}"
            ],
        }

        if can_retry:
            diagnostic = (
                "La verificación automática detectó los siguientes errores. "
                "Corrige la consulta o los parámetros y vuelve a ejecutar la herramienta:\n- "
                + "\n- ".join(errors)
            )
            updates["retry_count"] = retry_count + 1
            updates["messages"] = [HumanMessage(content=diagnostic)]

        return updates

    # ------------------------------------------------------------------
    # Nodo 5: responder (síntesis final limpia)
    # ------------------------------------------------------------------
    def responder(state: AgentGraphState) -> dict[str, Any]:
        _emit_progress("responder", 100, "Preparando respuesta final...")
        route = state.get("plan_route", "execute")

        if state.get("human_decision") == "rejected":
            feedback = state.get("human_feedback") or "Operación cancelada por el usuario."
            answer = f"Operación cancelada antes de ejecutar cambios. Motivo: {feedback}"
        elif route == "direct":
            direct = (state.get("plan") or {}).get("direct_answer") or "Consulta atendida."
            answer = direct
        else:
            last_ai_text = ""
            for msg in reversed(state.get("messages", [])):
                if isinstance(msg, AIMessage) and msg.content:
                    last_ai_text = str(msg.content)
                    break

            parts = [last_ai_text or "Operación completada."]
            generated = state.get("generated_files", [])
            if generated:
                parts.append(f"Archivos Excel generados: {', '.join(generated)}.")
            if state.get("verification_passed") is True:
                parts.append("Verificación: archivos originales intactos y formato texto verificado.")
            elif state.get("verification_errors"):
                parts.append(
                    "Advertencias de verificación: " + "; ".join(state["verification_errors"])
                )
            answer = "\n".join(parts)

        logger.info("[Agente:responder] Respuesta final preparada (%d caracteres)", len(answer))
        return {
            "final_answer": answer,
            "execution_log": [f"[responder] route={route}, ok={state.get('verification_passed', True)}"],
        }

    # ------------------------------------------------------------------
    # Funciones de enrutamiento (Conditional Edges)
    # ------------------------------------------------------------------
    def route_after_planner(
        state: AgentGraphState,
    ) -> Literal["direct", "approval", "subgraph", "execute"]:
        route = state.get("plan_route", "execute")
        if route == "direct":
            return "direct"

        requires_approval = bool((state.get("plan") or {}).get("requires_human_approval", False))
        if enable_human_in_the_loop and requires_approval:
            return "approval"

        if route == "subgraph":
            return "subgraph"
        return "execute"

    def route_after_human_approval(
        state: AgentGraphState,
    ) -> Literal["subgraph", "execute", "replan", "reject"]:
        decision = state.get("human_decision", "rejected")
        if decision == "modified":
            return "replan"
        if decision == "approved":
            return "subgraph" if state.get("plan_route") == "subgraph" else "execute"
        return "reject"

    def route_after_executor(state: AgentGraphState) -> Literal["tools", "verify"]:
        messages = state.get("messages", [])
        if messages:
            last = messages[-1]
            if isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
                return "tools"
        return "verify"

    def route_after_verifier(state: AgentGraphState) -> Literal["retry", "respond"]:
        if state.get("needs_retry", False):
            return "retry"
        return "respond"

    # ------------------------------------------------------------------
    # Ensamblaje del StateGraph
    # ------------------------------------------------------------------
    workflow = StateGraph(AgentGraphState)

    workflow.add_node("profile_workspace", profile_workspace)
    workflow.add_node("planner", planner)
    workflow.add_node("human_approval", human_approval)
    workflow.add_node("predial_cleaning_subgraph", predial_cleaning_subgraph)
    workflow.add_node("executor", executor)
    workflow.add_node("tools", tool_node)
    workflow.add_node("verifier", verifier)
    workflow.add_node("responder", responder)

    workflow.add_edge(START, "profile_workspace")
    workflow.add_edge("profile_workspace", "planner")

    workflow.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "direct": "responder",
            "approval": "human_approval",
            "subgraph": "predial_cleaning_subgraph",
            "execute": "executor",
        },
    )

    workflow.add_conditional_edges(
        "human_approval",
        route_after_human_approval,
        {
            "subgraph": "predial_cleaning_subgraph",
            "execute": "executor",
            "replan": "planner",
            "reject": "responder",
        },
    )

    workflow.add_edge("predial_cleaning_subgraph", "verifier")

    workflow.add_conditional_edges(
        "executor",
        route_after_executor,
        {
            "tools": "tools",
            "verify": "verifier",
        },
    )
    workflow.add_edge("tools", "executor")

    workflow.add_conditional_edges(
        "verifier",
        route_after_verifier,
        {
            "retry": "executor",
            "respond": "responder",
        },
    )

    workflow.add_edge("responder", END)

    return workflow.compile(checkpointer=checkpointer, store=store)


def export_agent_mermaid(
    compiled_graph,
    output_path: Path = DEFAULT_AGENT_MERMAID_FILE,
) -> str:
    """Exporta el diagrama Mermaid del grafo agéntico."""
    mermaid_code: str = compiled_graph.get_graph().draw_mermaid()
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(mermaid_code, encoding="utf-8")
    return mermaid_code
