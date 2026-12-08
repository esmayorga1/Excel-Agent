import { useCallback, useEffect, useState } from "react";
import { Cpu, Layers, RefreshCw, ShieldCheck } from "lucide-react";
import {
  addMemoryRule,
  deleteMemoryRule,
  fetchFilePreview,
  fetchHealth,
  fetchMemoryRules,
  fetchMermaidDiagram,
  fetchThreadHistory,
  fetchWorkspaceFiles,
  seedDemoWorkspace,
  streamChat,
  streamResume,
  triggerTimeTravel,
  uploadExcelFiles,
} from "./api/client";
import { ChatPanel } from "./components/ChatPanel";
import { FileSidebar } from "./components/FileSidebar";
import { ResultsPanel } from "./components/ResultsPanel";
import type {
  AgentExecutionResponse,
  ChatTurn,
  CheckpointItem,
  FilePreviewResponse,
  HealthInfo,
  InterruptPayload,
  MemoryRule,
  NodeUpdateEvent,
  ProgressEvent,
  WorkspaceFile,
} from "./types";

const DEFAULT_WORKSPACE_ID = "espacio_principal";
const DEFAULT_USER_ID = "default";

export default function App() {
  const [workspaceId] = useState(DEFAULT_WORKSPACE_ID);
  const [threadId, setThreadId] = useState(() => `hilo_${Date.now()}`);
  const [hitlEnabled, setHitlEnabled] = useState(true);

  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [inputs, setInputs] = useState<WorkspaceFile[]>([]);
  const [outputs, setOutputs] = useState<WorkspaceFile[]>([]);
  const [inputsUnchanged, setInputsUnchanged] = useState(true);
  const [memoryRules, setMemoryRules] = useState<MemoryRule[]>([]);

  const [selectedFile, setSelectedFile] = useState<{
    scope: "input" | "output";
    filename: string;
  } | null>(null);
  const [preview, setPreview] = useState<FilePreviewResponse | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [seeding, setSeeding] = useState(false);

  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [isRunning, setIsRunning] = useState(false);
  const [progress, setProgress] = useState<ProgressEvent | null>(null);
  const [nodeTrace, setNodeTrace] = useState<NodeUpdateEvent[]>([]);
  const [pendingInterrupt, setPendingInterrupt] = useState<InterruptPayload | null>(null);

  const [mermaidCode, setMermaidCode] = useState("");
  const [checkpoints, setCheckpoints] = useState<CheckpointItem[]>([]);

  const refreshWorkspace = useCallback(async () => {
    const [filesData, rulesData] = await Promise.all([
      fetchWorkspaceFiles(workspaceId),
      fetchMemoryRules(DEFAULT_USER_ID),
    ]);
    setInputs(filesData.inputs);
    setOutputs(filesData.outputs);
    setInputsUnchanged(filesData.inputs_unchanged);
    setMemoryRules(rulesData);
  }, [workspaceId]);

  const refreshHistory = useCallback(
    async (tid: string) => {
      try {
        const list = await fetchThreadHistory(workspaceId, tid);
        setCheckpoints(list);
      } catch {
        // aún sin checkpoints para este hilo
      }
    },
    [workspaceId],
  );

  useEffect(() => {
    const bootstrap = async () => {
      try {
        const [h, m] = await Promise.all([
          fetchHealth(),
          fetchMermaidDiagram(workspaceId),
        ]);
        setHealth(h);
        setMermaidCode(m);
        await refreshWorkspace();
      } catch (err) {
        setMessages([
          {
            id: "boot-err",
            role: "system",
            content:
              err instanceof Error
                ? `No se pudo conectar al backend FastAPI (${err.message}). Verifica que Uvicorn esté activo en http://127.0.0.1:8000.`
                : "No se pudo conectar al backend FastAPI.",
            timestamp: new Date().toLocaleTimeString(),
          },
        ]);
      }
    };
    bootstrap();
  }, [workspaceId, refreshWorkspace]);

  const openPreview = async (
    scope: "input" | "output",
    filename: string,
    sheet?: string,
  ) => {
    setSelectedFile({ scope, filename });
    setLoadingPreview(true);
    try {
      const data = await fetchFilePreview(workspaceId, scope, filename, sheet);
      setPreview(data);
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleUpload = async (files: FileList) => {
    setUploading(true);
    try {
      await uploadExcelFiles(workspaceId, files);
      await refreshWorkspace();
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `up-err-${Date.now()}`,
          role: "system",
          content: err instanceof Error ? err.message : "Error al subir archivos.",
          timestamp: new Date().toLocaleTimeString(),
        },
      ]);
    } finally {
      setUploading(false);
    }
  };

  const handleSeedDemo = async () => {
    setSeeding(true);
    try {
      await seedDemoWorkspace(workspaceId);
      await refreshWorkspace();
      await openPreview("input", "predios_2025.xlsx");
    } finally {
      setSeeding(false);
    }
  };

  const handleStreamCompletion = async (res: AgentExecutionResponse) => {
    setPendingInterrupt(null);
    setMessages((prev) => [
      ...prev,
      {
        id: `ai-${Date.now()}`,
        role: "assistant",
        content: res.final_answer || "Operación finalizada.",
        planSteps: res.plan_steps,
        planRoute: res.plan_route,
        generatedFiles: res.generated_files,
        verificationPassed: res.verification_passed,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);
    await refreshWorkspace();
    await refreshHistory(threadId);
    if (res.generated_files.length > 0) {
      await openPreview("output", res.generated_files[0]);
    }
  };

  const handleSendMessage = async (text: string) => {
    setMessages((prev) => [
      ...prev,
      {
        id: `usr-${Date.now()}`,
        role: "user",
        content: text,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);
    setIsRunning(true);
    setProgress({ stage: "start", progress: 5, message: "Iniciando grafo LangGraph..." });
    setNodeTrace([]);
    setPendingInterrupt(null);

    try {
      await streamChat(
        workspaceId,
        {
          message: text,
          thread_id: threadId,
          user_id: DEFAULT_USER_ID,
          enable_human_in_the_loop: hitlEnabled,
        },
        {
          onProgress: (ev) => setProgress(ev),
          onNodeUpdate: (ev) => setNodeTrace((prev) => [...prev, ev]),
          onInterrupt: async (res) => {
            setPendingInterrupt(res.interrupt_payload ?? null);
            await refreshHistory(threadId);
          },
          onDone: handleStreamCompletion,
          onError: (detail) => {
            setMessages((prev) => [
              ...prev,
              {
                id: `err-${Date.now()}`,
                role: "system",
                content: detail,
                timestamp: new Date().toLocaleTimeString(),
              },
            ]);
          },
        },
      );
    } finally {
      setIsRunning(false);
    }
  };

  const handleResumeDecision = async (
    action: "approve" | "reject" | "modify",
    feedback: string,
  ) => {
    setIsRunning(true);
    setProgress({
      stage: "resume",
      progress: 50,
      message: `Reanudando grafo con decisión '${action}'...`,
    });

    try {
      await streamResume(
        workspaceId,
        threadId,
        {
          action,
          feedback,
          user_id: DEFAULT_USER_ID,
          enable_human_in_the_loop: hitlEnabled,
        },
        {
          onProgress: (ev) => setProgress(ev),
          onNodeUpdate: (ev) => setNodeTrace((prev) => [...prev, ev]),
          onInterrupt: async (res) => {
            setPendingInterrupt(res.interrupt_payload ?? null);
            await refreshHistory(threadId);
          },
          onDone: handleStreamCompletion,
          onError: (detail) => {
            setMessages((prev) => [
              ...prev,
              {
                id: `res-err-${Date.now()}`,
                role: "system",
                content: detail,
                timestamp: new Date().toLocaleTimeString(),
              },
            ]);
          },
        },
      );
    } finally {
      setIsRunning(false);
    }
  };

  const handleTimeTravel = async (checkpointId: string) => {
    setIsRunning(true);
    try {
      const res = await triggerTimeTravel(workspaceId, threadId, checkpointId, DEFAULT_USER_ID);
      if (res.status === "interrupted") {
        setPendingInterrupt(res.interrupt_payload ?? null);
      } else {
        await handleStreamCompletion(res);
      }
      await refreshHistory(threadId);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `tt-err-${Date.now()}`,
          role: "system",
          content: err instanceof Error ? err.message : "Error al ejecutar Time-Travel.",
          timestamp: new Date().toLocaleTimeString(),
        },
      ]);
    } finally {
      setIsRunning(false);
    }
  };

  return (
    <div className="flex h-screen flex-col bg-slate-950 text-slate-100">
      {/* Barra superior */}
      <header className="flex items-center justify-between border-b border-slate-800 bg-slate-900/90 px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-emerald-500 text-white shadow">
            <Layers className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-white">
              Excel Agent <span className="font-normal text-indigo-400">· LangGraph</span>
            </h1>
            <p className="text-[11px] text-slate-400">
              Workspace: <span className="font-mono text-slate-300">{workspaceId}</span> · Hilo:{" "}
              <span className="font-mono text-slate-300">{threadId}</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {/* Toggle Human-in-the-Loop */}
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={hitlEnabled}
              onChange={(e) => setHitlEnabled(e.target.checked)}
              className="accent-indigo-500"
            />
            <ShieldCheck className="h-3.5 w-3.5 text-amber-400" />
            <span>Aprobación Humana</span>
          </label>

          {/* Estado OpenRouter */}
          <div
            className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium ${
              health?.openrouter_configured
                ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                : "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30"
            }`}
          >
            <Cpu className="h-3.5 w-3.5" />
            <span>
              {health?.openrouter_configured
                ? `OpenRouter: ${health.model}`
                : "Configura OPENROUTER_API_KEY en .env"}
            </span>
          </div>

          <button
            type="button"
            onClick={() => {
              setThreadId(`hilo_${Date.now()}`);
              setMessages([]);
              setNodeTrace([]);
              setProgress(null);
              setPendingInterrupt(null);
              setCheckpoints([]);
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Nuevo hilo
          </button>
        </div>
      </header>

      {/* Workspace de 3 paneles */}
      <div className="grid min-h-0 flex-1 grid-cols-[290px_minmax(0,1fr)_430px]">
        <FileSidebar
          workspaceId={workspaceId}
          inputs={inputs}
          outputs={outputs}
          inputsUnchanged={inputsUnchanged}
          selectedFile={selectedFile}
          uploading={uploading}
          seeding={seeding}
          memoryRules={memoryRules}
          onUpload={handleUpload}
          onSeedDemo={handleSeedDemo}
          onSelectFile={(scope, filename) => openPreview(scope, filename)}
          onAddRule={async (key, rule) => {
            const updated = await addMemoryRule(DEFAULT_USER_ID, key, rule);
            setMemoryRules(updated);
          }}
          onDeleteRule={async (key) => {
            const updated = await deleteMemoryRule(DEFAULT_USER_ID, key);
            setMemoryRules(updated);
          }}
        />

        <ChatPanel
          messages={messages}
          isRunning={isRunning}
          progress={progress}
          nodeTrace={nodeTrace}
          pendingInterrupt={pendingInterrupt}
          hasFiles={inputs.length > 0}
          onSendMessage={handleSendMessage}
          onResumeDecision={handleResumeDecision}
          onOpenOutputFile={(filename) => openPreview("output", filename)}
        />

        <ResultsPanel
          preview={preview}
          loadingPreview={loadingPreview}
          mermaidCode={mermaidCode}
          checkpoints={checkpoints}
          onChangeSheet={(sheet) => {
            if (selectedFile) openPreview(selectedFile.scope, selectedFile.filename, sheet);
          }}
          onTimeTravel={handleTimeTravel}
        />
      </div>
    </div>
  );
}
