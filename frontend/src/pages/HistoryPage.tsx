import { useState } from "react";
import { ChevronDown, ChevronRight, Undo2 } from "lucide-react";
import { Alert, Badge, Button, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import type { ExecutionRun, Workflow, Workspace } from "@/types/worklet";

interface Props {
  runs: ExecutionRun[];
  workflows: Workflow[];
  workspaces: Workspace[];
  onRefresh: () => Promise<void>;
}

export function HistoryPage({ runs, workflows, workspaces, onRefresh }: Props) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<{ type: "success" | "danger"; text: string } | null>(null);

  const wfName = (id: string) => workflows.find((w) => w.id === id)?.name || id;
  const wsName = (id: string) => workspaces.find((w) => w.id === id)?.name || id;

  const handleUndo = async (runId: string) => {
    setBusyId(runId);
    setMessage(null);
    try {
      const res = await api.undoRun(runId);
      setMessage({
        type: "success",
        text: `Undone run #${runId}: restored ${res.undo.restored_count} items.`,
      });
      await onRefresh();
    } catch (err: unknown) {
      setMessage({ type: "danger", text: (err as Error).message });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Execution History</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Audit every scan, preview, execution report, and undo journal entry.
        </p>
      </div>

      {message && <Alert variant={message.type}>{message.text}</Alert>}

      <Card>
        <CardHeader>
          <CardTitle>Recorded Runs ({runs.length})</CardTitle>
        </CardHeader>
        <CardContent className="divide-y divide-[var(--border)] p-0">
          {runs.length === 0 ? (
            <div className="p-6 text-sm text-[var(--text-muted)]">
              No execution history yet. Run a workflow to see step logs and undo journals here.
            </div>
          ) : (
            runs.map((r) => {
              const isOpen = expandedId === r.id;
              return (
                <div key={r.id}>
                  <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-3.5">
                    <button
                      className="flex items-center gap-2.5 text-left cursor-pointer"
                      onClick={() => setExpandedId(isOpen ? null : r.id)}
                    >
                      {isOpen ? (
                        <ChevronDown className="h-4 w-4 text-[var(--text-muted)]" />
                      ) : (
                        <ChevronRight className="h-4 w-4 text-[var(--text-muted)]" />
                      )}
                      <div>
                        <div className="flex items-center gap-2 text-sm font-medium">
                          <span>{wfName(r.workflow_id)}</span>
                          <span className="font-mono text-xs text-[var(--text-muted)]">#{r.id}</span>
                        </div>
                        <div className="text-xs text-[var(--text-muted)]">
                          {wsName(r.workspace_id)} · {r.model_provider_used} ({r.model_name_used}) ·{" "}
                          {formatDateTime(r.created_at)}
                        </div>
                      </div>
                    </button>

                    <div className="flex items-center gap-2">
                      <Badge
                        variant={
                          r.status === "completed"
                            ? "success"
                            : r.status === "undone"
                            ? "info"
                            : r.status === "failed" || r.status === "rejected"
                            ? "danger"
                            : "warning"
                        }
                      >
                        {r.status}
                      </Badge>
                      {(r.status === "completed" || r.status === "failed") && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === r.id}
                          onClick={() => handleUndo(r.id)}
                        >
                          <Undo2 className="h-3.5 w-3.5" />
                          Undo
                        </Button>
                      )}
                    </div>
                  </div>

                  {isOpen && (
                    <div className="space-y-3 border-t border-[var(--border)] bg-[var(--bg)] px-5 py-4 text-xs">
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <div>
                          <div className="mb-1.5 font-semibold">Steps ({r.steps.length})</div>
                          <div className="space-y-1">
                            {r.steps.map((s) => (
                              <div key={s.id} className="flex items-center justify-between font-mono">
                                <span>
                                  {s.step_order}. {s.step_type}
                                </span>
                                <Badge variant={s.status === "completed" ? "success" : "danger"}>
                                  {s.status}
                                </Badge>
                              </div>
                            ))}
                          </div>
                        </div>

                        <div>
                          <div className="mb-1.5 font-semibold">
                            Undo Journal Entries ({r.undo_entries.length})
                          </div>
                          {r.undo_entries.length === 0 ? (
                            <div className="text-[var(--text-muted)]">No file modifications journaled.</div>
                          ) : (
                            <div className="space-y-1">
                              {r.undo_entries.map((u) => (
                                <div key={u.id} className="flex items-center justify-between gap-2 font-mono">
                                  <span className="truncate">
                                    {u.original_path || "(new)"} → {u.destination_path}
                                  </span>
                                  <Badge variant={u.status === "undone" ? "info" : "default"}>
                                    {u.status}
                                  </Badge>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </CardContent>
      </Card>
    </div>
  );
}
