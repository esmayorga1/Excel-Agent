export interface HealthInfo {
  status: string;
  openrouter_configured: boolean;
  model: string;
  base_url: string;
  workspaces_count: number;
}

export interface SheetProfile {
  sheet_name: string;
  row_count: number;
  column_count: number;
  protected_text_columns: string[];
  duplicate_counts_on_id_columns: Record<string, number>;
}

export interface WorkspaceFile {
  alias: string;
  filename: string;
  original_filename?: string;
  path: string;
  sha256: string;
  sheet_names: string[];
  sheets: SheetProfile[];
  description?: string;
}

export interface WorkspaceFilesResponse {
  workspace_id: string;
  inputs: WorkspaceFile[];
  outputs: WorkspaceFile[];
  inputs_unchanged: boolean;
  integrity_errors: string[];
}

export interface FilePreviewResponse {
  filename: string;
  scope: "input" | "output";
  sheet_names: string[];
  active_sheet: string;
  total_rows: number;
  preview_count: number;
  columns: string[];
  protected_text_columns: string[];
  numeric_columns: string[];
  rows: Record<string, string | number | boolean | null>[];
}

export interface MemoryRule {
  key: string;
  rule: string;
  updated_at?: string;
}

export interface ProgressEvent {
  stage: string;
  progress: number;
  message: string;
}

export interface NodeUpdateEvent {
  node: string;
  plan_route?: string;
  plan_steps?: string[];
  human_decision?: string;
  generated_files?: string[];
  verification_passed?: boolean;
  verification_errors?: string[];
  retry_count?: number;
  log?: string;
}

export interface InterruptPayload {
  type: string;
  intent: string;
  route: string;
  steps: string[];
  reason: string;
  options: string[];
}

export interface AgentExecutionResponse {
  status: "completed" | "interrupted";
  thread_id: string;
  workspace_id: string;
  final_answer: string;
  plan?: Record<string, unknown> | null;
  plan_route?: string | null;
  plan_steps: string[];
  human_decision?: string | null;
  generated_files: string[];
  verification_passed?: boolean | null;
  verification_errors: string[];
  interrupt_payload?: InterruptPayload | null;
  execution_log: string[];
  checkpoints_count: number;
}

export interface CheckpointItem {
  checkpoint_id: string;
  parent_checkpoint_id: string | null;
  step: number | null;
  next: string[];
  plan_route: string | null;
  human_decision: string | null;
  generated_files: string[];
  interrupted: boolean;
}

export interface ChatTurn {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  planSteps?: string[];
  planRoute?: string | null;
  generatedFiles?: string[];
  verificationPassed?: boolean | null;
  timestamp: string;
}
