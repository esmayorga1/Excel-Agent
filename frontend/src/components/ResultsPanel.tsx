import { useEffect, useMemo, useRef, useState } from "react";
import {
  BarChart3,
  GitBranch,
  History,
  RotateCcw,
  Search,
  Table2,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import mermaid from "mermaid";
import type { CheckpointItem, FilePreviewResponse } from "../types";

interface ResultsPanelProps {
  preview: FilePreviewResponse | null;
  loadingPreview: boolean;
  mermaidCode: string;
  checkpoints: CheckpointItem[];
  onChangeSheet: (sheetName: string) => void;
  onTimeTravel: (checkpointId: string) => void;
}

mermaid.initialize({
  startOnLoad: false,
  theme: "dark",
  securityLevel: "loose",
});

export function ResultsPanel({
  preview,
  loadingPreview,
  mermaidCode,
  checkpoints,
  onChangeSheet,
  onTimeTravel,
}: ResultsPanelProps) {
  const [activeTab, setActiveTab] = useState<"table" | "chart" | "graph">("table");
  const [search, setSearch] = useState("");
  const [selectedMetric, setSelectedMetric] = useState<string>("");
  const mermaidContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (preview?.numeric_columns.length) {
      setSelectedMetric((prev) =>
        preview.numeric_columns.includes(prev) ? prev : preview.numeric_columns[0],
      );
    } else {
      setSelectedMetric("");
    }
  }, [preview]);

  useEffect(() => {
    if (activeTab !== "graph" || !mermaidCode || !mermaidContainerRef.current) return;
    let cancelled = false;
    const renderDiagram = async () => {
      try {
        const id = `lg-mermaid-${Date.now()}`;
        const { svg } = await mermaid.render(id, mermaidCode);
        if (!cancelled && mermaidContainerRef.current) {
          mermaidContainerRef.current.innerHTML = svg;
        }
      } catch {
        if (!cancelled && mermaidContainerRef.current) {
          mermaidContainerRef.current.innerText = mermaidCode;
        }
      }
    };
    renderDiagram();
    return () => {
      cancelled = true;
    };
  }, [activeTab, mermaidCode]);

  const filteredRows = useMemo(() => {
    if (!preview) return [];
    const term = search.trim().toLowerCase();
    if (!term) return preview.rows;
    return preview.rows.filter((row) =>
      Object.values(row).some((val) => String(val ?? "").toLowerCase().includes(term)),
    );
  }, [preview, search]);

  const chartData = useMemo(() => {
    if (!preview || !selectedMetric) return [];
    const labelCol =
      preview.columns.find((c) => c === "municipio") ||
      preview.columns.find((c) => !preview.numeric_columns.includes(c)) ||
      preview.columns[0];
    return preview.rows.slice(0, 20).map((row, i) => ({
      label: String(row[labelCol] ?? `Fila ${i + 1}`).slice(0, 18),
      value: Number(row[selectedMetric] ?? 0),
    }));
  }, [preview, selectedMetric]);

  return (
    <section className="flex h-full flex-col border-l border-slate-800 bg-slate-900/60">
      {/* Pestañas superiores */}
      <div className="flex items-center gap-1 border-b border-slate-800 px-3 py-2">
        <button
          type="button"
          onClick={() => setActiveTab("table")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
            activeTab === "table"
              ? "bg-indigo-600/25 text-indigo-300"
              : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          }`}
        >
          <Table2 className="h-3.5 w-3.5" />
          Datos / Diff
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("chart")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
            activeTab === "chart"
              ? "bg-indigo-600/25 text-indigo-300"
              : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          }`}
        >
          <BarChart3 className="h-3.5 w-3.5" />
          Gráfico
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("graph")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
            activeTab === "graph"
              ? "bg-indigo-600/25 text-indigo-300"
              : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          }`}
        >
          <GitBranch className="h-3.5 w-3.5" />
          Inspector LangGraph ({checkpoints.length})
        </button>
      </div>

      {/* Contenido de la pestaña */}
      <div className="flex-1 overflow-y-auto p-4">
        {activeTab === "table" && (
          <>
            {loadingPreview ? (
              <p className="text-xs text-slate-400">Cargando vista previa...</p>
            ) : !preview ? (
              <p className="rounded-xl border border-slate-800 bg-slate-950/40 p-4 text-xs text-slate-500">
                Selecciona cualquier archivo de entrada o salida en el panel izquierdo para
                inspeccionar sus hojas, columnas protegidas y diferencias.
              </p>
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-xs font-semibold text-slate-100">{preview.filename}</h3>
                    <p className="text-[11px] text-slate-400">
                      Mostrando {filteredRows.length} de {preview.total_rows} filas ·{" "}
                      {preview.scope === "input" ? "Entrada inmutable" : "Salida generada"}
                    </p>
                  </div>
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                    <input
                      type="text"
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder="Filtrar..."
                      className="w-40 rounded-lg border border-slate-700 bg-slate-950 py-1 pl-8 pr-2.5 text-xs text-slate-200 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                </div>

                {/* Selector de hojas */}
                {preview.sheet_names.length > 1 && (
                  <div className="flex flex-wrap gap-1.5">
                    {preview.sheet_names.map((sheet) => (
                      <button
                        key={sheet}
                        type="button"
                        onClick={() => onChangeSheet(sheet)}
                        className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                          sheet === preview.active_sheet
                            ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                            : "bg-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {sheet}
                      </button>
                    ))}
                  </div>
                )}

                {/* Tabla responsiva con resaltado Diff y formato texto @ */}
                <div className="overflow-x-auto rounded-xl border border-slate-800">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead className="bg-slate-950 text-[11px] text-slate-300">
                      <tr>
                        {preview.columns.map((col) => {
                          const isProtected = preview.protected_text_columns.includes(col);
                          return (
                            <th
                              key={col}
                              className="whitespace-nowrap border-b border-slate-800 px-3 py-2 font-semibold"
                            >
                              {col}
                              {isProtected && (
                                <span
                                  className="ml-1 rounded bg-amber-500/15 px-1 font-mono text-[10px] text-amber-300"
                                  title="Protegido como texto (@)"
                                >
                                  @
                                </span>
                              )}
                            </th>
                          );
                        })}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/80 bg-slate-900/40">
                      {filteredRows.map((row, idx) => (
                        <tr key={idx} className="hover:bg-slate-800/40">
                          {preview.columns.map((col) => {
                            const val = row[col];
                            const isProtected = preview.protected_text_columns.includes(col);
                            const isDiffOld = col === "valor_base";
                            const isDiffNew = col === "valor_comparado";
                            return (
                              <td
                                key={col}
                                className={`whitespace-nowrap px-3 py-1.5 ${
                                  isProtected ? "font-mono text-[11px] text-amber-200" : "text-slate-200"
                                } ${isDiffOld ? "bg-rose-500/10 text-rose-300" : ""} ${
                                  isDiffNew ? "bg-emerald-500/10 text-emerald-300" : ""
                                }`}
                              >
                                {val === null || val === undefined ? "—" : String(val)}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}

        {activeTab === "chart" && (
          <div className="space-y-3">
            {!preview || preview.numeric_columns.length === 0 ? (
              <p className="rounded-xl border border-slate-800 bg-slate-950/40 p-4 text-xs text-slate-500">
                Selecciona una hoja con columnas numéricas (como avalúos o áreas) para visualizar
                un gráfico interactivo automáticamente.
              </p>
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-300">Métrica numérica:</span>
                  <select
                    value={selectedMetric}
                    onChange={(e) => setSelectedMetric(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
                  >
                    {preview.numeric_columns.map((col) => (
                      <option key={col} value={col}>
                        {col}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="h-72 w-full rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="label" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                      <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0f172a",
                          borderColor: "#334155",
                          fontSize: "12px",
                        }}
                      />
                      <Bar dataKey="value" fill="#6366f1" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </>
            )}
          </div>
        )}

        {activeTab === "graph" && (
          <div className="space-y-4">
            <div>
              <h3 className="mb-2 text-xs font-semibold text-slate-200">
                Topología viva del grafo (LangGraph draw_mermaid)
              </h3>
              <div
                ref={mermaidContainerRef}
                className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300"
              />
            </div>

            <div>
              <div className="mb-2 flex items-center gap-1.5">
                <History className="h-3.5 w-3.5 text-indigo-400" />
                <h3 className="text-xs font-semibold text-slate-200">
                  Historial SQLite & Time-Travel ({checkpoints.length} checkpoints)
                </h3>
              </div>

              {checkpoints.length === 0 ? (
                <p className="rounded-lg border border-slate-800 bg-slate-950/40 p-3 text-xs text-slate-500">
                  Envía una instrucción en el chat para observar los checkpoints guardados por
                  SqliteSaver y probar Time-Travel.
                </p>
              ) : (
                <div className="space-y-2">
                  {checkpoints.map((cp, idx) => (
                    <div
                      key={cp.checkpoint_id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[11px] font-semibold text-indigo-300">
                            CP {idx + 1}
                          </span>
                          <span className="text-[11px] text-slate-400">
                            next: {cp.next.length ? cp.next.join(", ") : "END"}
                          </span>
                          {cp.interrupted && (
                            <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                              interrupt
                            </span>
                          )}
                        </div>
                        <p className="truncate font-mono text-[10px] text-slate-500">
                          {cp.checkpoint_id}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => onTimeTravel(cp.checkpoint_id)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-md bg-slate-800 px-2 py-1 text-[11px] text-slate-300 hover:bg-indigo-600/30 hover:text-indigo-200"
                        title="Reejecutar desde este checkpoint"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Replay
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
