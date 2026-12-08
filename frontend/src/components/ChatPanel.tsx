import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  Check,
  Edit3,
  FileSpreadsheet,
  Loader2,
  Send,
  ShieldAlert,
  User,
  X,
} from "lucide-react";
import type {
  ChatTurn,
  InterruptPayload,
  NodeUpdateEvent,
  ProgressEvent,
} from "../types";

interface ChatPanelProps {
  messages: ChatTurn[];
  isRunning: boolean;
  progress: ProgressEvent | null;
  nodeTrace: NodeUpdateEvent[];
  pendingInterrupt: InterruptPayload | null;
  hasFiles: boolean;
  onSendMessage: (text: string) => void;
  onResumeDecision: (action: "approve" | "reject" | "modify", feedback: string) => void;
  onOpenOutputFile: (filename: string) => void;
}

const QUICK_PROMPTS = [
  "¿Qué archivos, hojas y columnas tengo cargados y qué duplicados existen?",
  "Depura los registros duplicados prediales de predios_2025 conservando numero_predial como texto.",
  "Compara predios_2025 y avaluos_2026 por numero_predial y genera un reporte Excel de diferencias.",
  "Calcula el avalúo catastral promedio y total por municipio en predios_2025 sin contar duplicados.",
];

export function ChatPanel({
  messages,
  isRunning,
  progress,
  nodeTrace,
  pendingInterrupt,
  hasFiles,
  onSendMessage,
  onResumeDecision,
  onOpenOutputFile,
}: ChatPanelProps) {
  const [input, setInput] = useState("");
  const [feedback, setFeedback] = useState("");
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, nodeTrace, pendingInterrupt]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isRunning || pendingInterrupt) return;
    onSendMessage(input.trim());
    setInput("");
  };

  return (
    <main className="flex h-full flex-col bg-slate-950">
      {/* Monitor en vivo de LangGraph (SSE) */}
      {(isRunning || nodeTrace.length > 0) && (
        <div className="border-b border-slate-800 bg-slate-900/80 px-4 py-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className="flex items-center gap-2 font-medium text-indigo-300">
              {isRunning ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Check className="h-3.5 w-3.5 text-emerald-400" />
              )}
              {progress?.message || "Ejecución del grafo LangGraph"}
            </span>
            {progress && (
              <span className="font-mono text-[11px] text-slate-400">{progress.progress}%</span>
            )}
          </div>

          {progress && (
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-emerald-400 transition-all duration-300"
                style={{ width: `${progress.progress}%` }}
              />
            </div>
          )}

          {nodeTrace.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {nodeTrace.map((item, idx) => (
                <span
                  key={`${item.node}-${idx}`}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-[10px] text-slate-300"
                  title={item.log || item.node}
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  {item.node}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Historial del chat */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 ? (
          <div className="mx-auto mt-8 max-w-xl text-center">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/15 ring-1 ring-indigo-500/30">
              <Bot className="h-6 w-6 text-indigo-400" />
            </div>
            <h2 className="text-lg font-semibold text-slate-100">
              ¿Qué operación quieres automatizar sobre tus Excel?
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              El agente planifica, consulta con DuckDB SQL, compara archivos, valida integridad
              SHA-256 y conserva códigos clave como texto <span className="font-mono">@</span>.
            </p>

            <div className="mt-6 grid gap-2 text-left">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={!hasFiles || isRunning}
                  onClick={() => onSendMessage(prompt)}
                  className="rounded-xl border border-slate-800 bg-slate-900/60 px-3.5 py-2.5 text-xs text-slate-300 transition hover:border-indigo-500/50 hover:bg-slate-900 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
            >
              {msg.role !== "user" && (
                <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-300">
                  {msg.role === "system" ? (
                    <AlertTriangle className="h-4 w-4 text-amber-400" />
                  ) : (
                    <Bot className="h-4 w-4" />
                  )}
                </div>
              )}

              <div
                className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-indigo-600 text-white"
                    : msg.role === "system"
                      ? "border border-amber-500/30 bg-amber-500/10 text-amber-200"
                      : "border border-slate-800 bg-slate-900 text-slate-100"
                }`}
              >
                {msg.planSteps && msg.planSteps.length > 0 && (
                  <div className="mb-2.5 rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 text-xs">
                    <p className="mb-1 font-semibold text-indigo-300">
                      Plan LangGraph ({msg.planRoute})
                    </p>
                    <ol className="list-inside list-decimal space-y-0.5 text-slate-400">
                      {msg.planSteps.map((step, i) => (
                        <li key={i}>{step}</li>
                      ))}
                    </ol>
                  </div>
                )}

                <p className="whitespace-pre-wrap">{msg.content}</p>

                {msg.generatedFiles && msg.generatedFiles.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {msg.generatedFiles.map((file) => (
                      <button
                        key={file}
                        type="button"
                        onClick={() => onOpenOutputFile(file)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/15 px-2.5 py-1 text-xs font-medium text-emerald-300 ring-1 ring-emerald-500/30 hover:bg-emerald-500/25"
                      >
                        <FileSpreadsheet className="h-3.5 w-3.5" />
                        Ver {file}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {msg.role === "user" && (
                <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-slate-800 text-slate-300">
                  <User className="h-4 w-4" />
                </div>
              )}
            </div>
          ))
        )}

        {/* Tarjeta interactiva Human-in-the-Loop (`interrupt()`) */}
        {pendingInterrupt && (
          <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 shadow-lg">
            <div className="flex items-start gap-2.5">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
              <div className="flex-1">
                <h3 className="text-sm font-semibold text-amber-200">
                  Pausa Human-in-the-Loop (LangGraph interrupt)
                </h3>
                <p className="mt-1 text-xs text-amber-100/90">{pendingInterrupt.reason}</p>

                {pendingInterrupt.steps.length > 0 && (
                  <ol className="mt-2.5 list-inside list-decimal space-y-1 rounded-lg bg-slate-950/60 p-2.5 text-xs text-slate-200">
                    {pendingInterrupt.steps.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ol>
                )}

                <input
                  type="text"
                  value={feedback}
                  onChange={(e) => setFeedback(e.target.value)}
                  placeholder="Comentario opcional o ajuste si deseas modificar el plan..."
                  className="mt-3 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-amber-400 focus:outline-none"
                />

                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={isRunning}
                    onClick={() => {
                      onResumeDecision("approve", feedback || "Aprobado por el usuario");
                      setFeedback("");
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Aprobar y ejecutar
                  </button>
                  <button
                    type="button"
                    disabled={isRunning || !feedback.trim()}
                    onClick={() => {
                      onResumeDecision("modify", feedback.trim());
                      setFeedback("");
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
                    title="Escribe primero un ajuste en el campo de texto"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    Solicitar ajuste
                  </button>
                  <button
                    type="button"
                    disabled={isRunning}
                    onClick={() => {
                      onResumeDecision("reject", feedback || "Cancelado por el usuario");
                      setFeedback("");
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600/80 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                  >
                    <X className="h-3.5 w-3.5" />
                    Cancelar
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Caja de entrada de mensajes */}
      <form onSubmit={handleSubmit} className="border-t border-slate-800 bg-slate-900/60 p-3">
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            disabled={isRunning || Boolean(pendingInterrupt)}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              pendingInterrupt
                ? "Responde primero a la solicitud de aprobación arriba..."
                : hasFiles
                  ? "Escribe una instrucción en lenguaje natural sobre tus Excel..."
                  : "Carga primero un archivo Excel o usa 'Cargar Demo Predial'..."
            }
            className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!input.trim() || isRunning || Boolean(pendingInterrupt)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isRunning ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            Enviar
          </button>
        </div>
      </form>
    </main>
  );
}
