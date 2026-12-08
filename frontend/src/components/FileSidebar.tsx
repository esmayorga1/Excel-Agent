import { useRef, useState } from "react";
import {
  Brain,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import type { MemoryRule, WorkspaceFile } from "../types";
import { getOutputDownloadUrl } from "../api/client";

interface FileSidebarProps {
  workspaceId: string;
  inputs: WorkspaceFile[];
  outputs: WorkspaceFile[];
  inputsUnchanged: boolean;
  selectedFile: { scope: "input" | "output"; filename: string } | null;
  uploading: boolean;
  seeding: boolean;
  memoryRules: MemoryRule[];
  onUpload: (files: FileList) => void;
  onSeedDemo: () => void;
  onSelectFile: (scope: "input" | "output", filename: string) => void;
  onAddRule: (key: string, rule: string) => void;
  onDeleteRule: (key: string) => void;
}

export function FileSidebar({
  workspaceId,
  inputs,
  outputs,
  inputsUnchanged,
  selectedFile,
  uploading,
  seeding,
  memoryRules,
  onUpload,
  onSeedDemo,
  onSelectFile,
  onAddRule,
  onDeleteRule,
}: FileSidebarProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [ruleKey, setRuleKey] = useState("");
  const [ruleText, setRuleText] = useState("");

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      onUpload(e.dataTransfer.files);
    }
  };

  const handleCreateRule = (e: React.FormEvent) => {
    e.preventDefault();
    if (!ruleKey.trim() || !ruleText.trim()) return;
    onAddRule(ruleKey.trim(), ruleText.trim());
    setRuleKey("");
    setRuleText("");
  };

  return (
    <aside className="flex h-full flex-col border-r border-slate-800 bg-slate-900/70">
      {/* Zona de carga Drag & Drop */}
      <div className="border-b border-slate-800 p-4">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          className={`cursor-pointer rounded-xl border-2 border-dashed p-4 text-center transition ${
            dragOver
              ? "border-indigo-400 bg-indigo-500/15"
              : "border-slate-700 bg-slate-950/60 hover:border-indigo-500/70 hover:bg-slate-900"
          }`}
        >
          <Upload className="mx-auto mb-2 h-5 w-5 text-indigo-400" />
          <p className="text-xs font-medium text-slate-200">
            {uploading ? "Subiendo y perfilando..." : "Arrastra archivos .xlsx aquí"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-400">o haz clic para seleccionar varios</p>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".xlsx,.xlsm"
            className="hidden"
            onChange={(e) => {
              if (e.target.files && e.target.files.length > 0) {
                onUpload(e.target.files);
                e.target.value = "";
              }
            }}
          />
        </div>

        <button
          type="button"
          disabled={seeding}
          onClick={onSeedDemo}
          className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600/20 px-3 py-2 text-xs font-medium text-indigo-300 ring-1 ring-indigo-500/30 transition hover:bg-indigo-600/30 disabled:opacity-50"
        >
          <Sparkles className="h-3.5 w-3.5" />
          {seeding ? "Cargando demo..." : "Cargar Demo Predial (2 Excel)"}
        </button>
      </div>

      {/* Listas de archivos y memoria */}
      <div className="flex-1 space-y-5 overflow-y-auto p-4">
        {/* Entradas Inmutables */}
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Entradas ({inputs.length})
            </h2>
            {inputs.length > 0 && (
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  inputsUnchanged
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-rose-500/15 text-rose-300"
                }`}
              >
                <ShieldCheck className="h-3 w-3" />
                {inputsUnchanged ? "SHA-256 intacto" : "Alterado"}
              </span>
            )}
          </div>

          {inputs.length === 0 ? (
            <p className="rounded-lg border border-slate-800/80 bg-slate-950/40 p-3 text-xs text-slate-500">
              Aún no hay archivos cargados. Sube tus Excel o carga la demo predial.
            </p>
          ) : (
            <div className="space-y-2">
              {inputs.map((file) => {
                const isSelected =
                  selectedFile?.scope === "input" && selectedFile.filename === file.filename;
                const totalRows = file.sheets.reduce((acc, s) => acc + s.row_count, 0);
                const protectedCols = Array.from(
                  new Set(file.sheets.flatMap((s) => s.protected_text_columns)),
                );
                return (
                  <button
                    key={file.alias}
                    type="button"
                    onClick={() => onSelectFile("input", file.filename)}
                    className={`w-full rounded-xl border p-2.5 text-left transition ${
                      isSelected
                        ? "border-indigo-500 bg-indigo-500/15"
                        : "border-slate-800 bg-slate-950/50 hover:border-slate-700 hover:bg-slate-900"
                    }`}
                  >
                    <div className="flex items-start gap-2">
                      <FileSpreadsheet className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-semibold text-slate-100">
                          {file.alias}
                        </p>
                        <p className="text-[11px] text-slate-400">
                          {file.sheet_names.length} hoja(s) · {totalRows} filas
                        </p>
                        {protectedCols.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {protectedCols.slice(0, 3).map((col) => (
                              <span
                                key={col}
                                className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-amber-300"
                              >
                                @{col}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        {/* Salidas Generadas */}
        <section>
          <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Salidas generadas ({outputs.length})
          </h2>

          {outputs.length === 0 ? (
            <p className="rounded-lg border border-slate-800/80 bg-slate-950/40 p-3 text-xs text-slate-500">
              Los nuevos Excel generados por el agente aparecerán aquí listos para ver y descargar.
            </p>
          ) : (
            <div className="space-y-2">
              {outputs.map((file) => {
                const isSelected =
                  selectedFile?.scope === "output" && selectedFile.filename === file.filename;
                return (
                  <div
                    key={file.filename}
                    className={`rounded-xl border p-2.5 transition ${
                      isSelected
                        ? "border-emerald-500 bg-emerald-500/10"
                        : "border-slate-800 bg-slate-950/50 hover:border-slate-700"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectFile("output", file.filename)}
                      className="flex w-full items-start gap-2 text-left"
                    >
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-semibold text-slate-100">
                          {file.filename}
                        </p>
                        <p className="text-[11px] text-slate-400">
                          {file.sheet_names.join(", ")}
                        </p>
                      </div>
                    </button>
                    <div className="mt-2 flex justify-end">
                      <a
                        href={getOutputDownloadUrl(workspaceId, file.filename)}
                        className="inline-flex items-center gap-1 rounded-md bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300 transition hover:bg-emerald-500/25"
                      >
                        <Download className="h-3 w-3" />
                        Descargar .xlsx
                      </a>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Memoria a largo plazo (LangGraph Store) */}
        <section className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <div className="mb-2 flex items-center gap-1.5">
            <Brain className="h-3.5 w-3.5 text-purple-400" />
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-purple-300">
              Memoria Store ({memoryRules.length})
            </h2>
          </div>

          <div className="space-y-1.5">
            {memoryRules.map((item) => (
              <div
                key={item.key}
                className="flex items-start justify-between gap-2 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px]"
              >
                <div className="min-w-0">
                  <span className="font-mono text-[10px] text-purple-300">{item.key}: </span>
                  <span className="text-slate-300">{item.rule}</span>
                </div>
                <button
                  type="button"
                  onClick={() => onDeleteRule(item.key)}
                  className="text-slate-500 hover:text-rose-400"
                  title="Eliminar regla"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>

          <form onSubmit={handleCreateRule} className="mt-2.5 space-y-1.5">
            <input
              type="text"
              value={ruleKey}
              onChange={(e) => setRuleKey(e.target.value)}
              placeholder="Clave (ej. moneda_cop)"
              className="w-full rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-[11px] text-slate-200 placeholder-slate-500 focus:border-purple-500 focus:outline-none"
            />
            <div className="flex gap-1.5">
              <input
                type="text"
                value={ruleText}
                onChange={(e) => setRuleText(e.target.value)}
                placeholder="Regla persistente..."
                className="min-w-0 flex-1 rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-[11px] text-slate-200 placeholder-slate-500 focus:border-purple-500 focus:outline-none"
              />
              <button
                type="submit"
                className="inline-flex items-center justify-center rounded-md bg-purple-600/30 px-2 text-purple-200 hover:bg-purple-600/45"
                title="Guardar regla en LangGraph Store"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
          </form>
        </section>
      </div>
    </aside>
  );
}
