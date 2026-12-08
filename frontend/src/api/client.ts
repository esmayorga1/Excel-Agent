import type {
  AgentExecutionResponse,
  CheckpointItem,
  FilePreviewResponse,
  HealthInfo,
  MemoryRule,
  NodeUpdateEvent,
  ProgressEvent,
  WorkspaceFilesResponse,
} from "../types";

const API_BASE = "/api";

async function jsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Error HTTP ${response.status}`;
    try {
      const err = await response.json();
      detail = err.detail || detail;
    } catch {
      // mantiene el mensaje por defecto
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export async function fetchHealth(): Promise<HealthInfo> {
  return jsonOrThrow(await fetch(`${API_BASE}/health`));
}

export async function fetchWorkspaceFiles(workspaceId: string): Promise<WorkspaceFilesResponse> {
  return jsonOrThrow(await fetch(`${API_BASE}/workspaces/${workspaceId}/files`));
}

export async function seedDemoWorkspace(workspaceId: string): Promise<{ seeded_files: string[] }> {
  return jsonOrThrow(
    await fetch(`${API_BASE}/workspaces/${workspaceId}/seed-demo`, { method: "POST" }),
  );
}

export async function uploadExcelFiles(
  workspaceId: string,
  files: FileList | File[],
): Promise<WorkspaceFilesResponse> {
  const form = new FormData();
  Array.from(files).forEach((file) => form.append("files", file));
  return jsonOrThrow(
    await fetch(`${API_BASE}/workspaces/${workspaceId}/files/upload`, {
      method: "POST",
      body: form,
    }),
  );
}

export async function fetchFilePreview(
  workspaceId: string,
  scope: "input" | "output",
  filename: string,
  sheet?: string,
  limit = 100,
): Promise<FilePreviewResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (sheet) params.set("sheet", sheet);
  return jsonOrThrow(
    await fetch(
      `${API_BASE}/workspaces/${workspaceId}/files/${scope}/${encodeURIComponent(filename)}/preview?${params}`,
    ),
  );
}

export function getOutputDownloadUrl(workspaceId: string, filename: string): string {
  return `${API_BASE}/workspaces/${workspaceId}/files/output/${encodeURIComponent(filename)}/download`;
}

export async function fetchMermaidDiagram(workspaceId: string): Promise<string> {
  const data = await jsonOrThrow<{ mermaid: string }>(
    await fetch(`${API_BASE}/workspaces/${workspaceId}/graph/mermaid`),
  );
  return data.mermaid;
}

export async function fetchThreadHistory(
  workspaceId: string,
  threadId: string,
): Promise<CheckpointItem[]> {
  const data = await jsonOrThrow<{ checkpoints: CheckpointItem[] }>(
    await fetch(`${API_BASE}/workspaces/${workspaceId}/threads/${threadId}/history`),
  );
  return data.checkpoints;
}

export async function triggerTimeTravel(
  workspaceId: string,
  threadId: string,
  checkpointId: string,
  userId: string,
): Promise<AgentExecutionResponse> {
  return jsonOrThrow(
    await fetch(`${API_BASE}/workspaces/${workspaceId}/threads/${threadId}/time-travel`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        checkpoint_id: checkpointId,
        user_id: userId,
        enable_human_in_the_loop: true,
      }),
    }),
  );
}

export async function fetchMemoryRules(userId: string): Promise<MemoryRule[]> {
  const data = await jsonOrThrow<{ rules: MemoryRule[] }>(
    await fetch(`${API_BASE}/memory/${userId}/rules`),
  );
  return data.rules;
}

export async function addMemoryRule(
  userId: string,
  key: string,
  rule: string,
): Promise<MemoryRule[]> {
  const data = await jsonOrThrow<{ rules: MemoryRule[] }>(
    await fetch(`${API_BASE}/memory/${userId}/rules`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key, rule }),
    }),
  );
  return data.rules;
}

export async function deleteMemoryRule(userId: string, key: string): Promise<MemoryRule[]> {
  const data = await jsonOrThrow<{ rules: MemoryRule[] }>(
    await fetch(`${API_BASE}/memory/${userId}/rules/${encodeURIComponent(key)}`, {
      method: "DELETE",
    }),
  );
  return data.rules;
}

export interface StreamHandlers {
  onProgress?: (event: ProgressEvent) => void;
  onNodeUpdate?: (event: NodeUpdateEvent) => void;
  onInterrupt?: (event: AgentExecutionResponse) => void;
  onDone?: (event: AgentExecutionResponse) => void;
  onError?: (detail: string) => void;
}

async function consumeSseStream(response: Response, handlers: StreamHandlers): Promise<void> {
  if (!response.ok) {
    let detail = `Error HTTP ${response.status}`;
    try {
      const err = await response.json();
      detail = err.detail || detail;
    } catch {
      // mantiene el detalle
    }
    handlers.onError?.(detail);
    return;
  }

  const reader = response.body?.getReader();
  if (!reader) {
    handlers.onError?.("El navegador no pudo leer el stream SSE.");
    return;
  }

  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      if (!block.trim()) continue;
      let eventName = "message";
      let dataStr = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataStr += line.slice(5).trim();
        }
      }
      if (!dataStr) continue;
      try {
        const parsed = JSON.parse(dataStr);
        if (eventName === "progress") handlers.onProgress?.(parsed);
        else if (eventName === "node_update") handlers.onNodeUpdate?.(parsed);
        else if (eventName === "interrupt") handlers.onInterrupt?.(parsed);
        else if (eventName === "done") handlers.onDone?.(parsed);
        else if (eventName === "error") handlers.onError?.(parsed.detail || "Error en SSE");
      } catch {
        // ignora tramas incompletas
      }
    }
  }
}

export async function streamChat(
  workspaceId: string,
  payload: {
    message: string;
    thread_id: string;
    user_id: string;
    enable_human_in_the_loop: boolean;
  },
  handlers: StreamHandlers,
): Promise<void> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  await consumeSseStream(response, handlers);
}

export async function streamResume(
  workspaceId: string,
  threadId: string,
  payload: {
    action: "approve" | "reject" | "modify";
    feedback: string;
    user_id: string;
    enable_human_in_the_loop: boolean;
  },
  handlers: StreamHandlers,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/workspaces/${workspaceId}/threads/${threadId}/resume/stream`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  await consumeSseStream(response, handlers);
}
