import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Eye,
  FolderPlus,
  Play,
  RotateCcw,
  ScanSearch,
  ShieldAlert,
  Undo2,
  X,
} from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Input,
  Select,
} from "@/components/ui";
import { api } from "@/lib/api";
import type { ExecutionRun, Workflow, Workspace } from "@/types/worklet";

interface Props {
  workflows: Workflow[];
  workspaces: Workspace[];
  initialWorkflowId: string | null;
  onRefreshAll: () => Promise<void>;
}

export function RunWorkflowPage({
  workflows,
  workspaces,
  initialWorkflowId,
  onRefreshAll,
}: Props) {
  const [workflowId, setWorkflowId] = useState<string>("");
  const [workspaceId, setWorkspaceId] = useState<string>("");
  const [useAi, setUseAi] = useState(true);
  const [run, setRun] = useState<ExecutionRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [undoSummary, setUndoSummary] = useState<string | null>(null);

  // Inline workspace registration
  const [showAddWs, setShowAddWs] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [newWsPath, setNewWsPath] = useState("");

  useEffect(() => {
    if (initialWorkflowId && workflows.some((w) => w.id === initialWorkflowId)) {
      setWorkflowId(initialWorkflowId);
    } else if (!workflowId && workflows.length > 0) {
      const study = workflows.find((w) => w.slug === "study-organizer") || workflows[0];
      setWorkflowId(study.id);
    }
  }, [initialWorkflowId, workflows, workflowId]);

  useEffect(() => {
    if (!workspaceId && workspaces.length > 0) {
      const selectedWf = workflows.find((w) => w.id === workflowId);
      const preferred =
        selectedWf?.template_type === "project_analyzer"
          ? workspaces.find((w) => w.name.includes("Project"))
          : workspaces.find((w) => w.name.includes("Study"));
      setWorkspaceId((preferred || workspaces[0]).id);
    }
  }, [workspaces, workspaceId, workflowId, workflows]);

  const handleRegisterWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const ws = await api.registerWorkspace(newWsName, newWsPath);
      await onRefreshAll();
      setWorkspaceId(ws.id);
      setShowAddWs(false);
      setNewWsName("");
      setNewWsPath("");
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleResetDemo = async () => {
    setBusy(true);
    setError(null);
    setUndoSummary(null);
    setRun(null);
    try {
      await api.resetDemoWorkspaces();
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleScan = async () => {
    if (!workflowId || !workspaceId) return;
    setBusy(true);
    setError(null);
    setUndoSummary(null);
    try {
      const scanned = await api.scanRun(workflowId, workspaceId);
      setRun(scanned);
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    if (!workflowId || !workspaceId) return;
    setBusy(true);
    setError(null);
    setUndoSummary(null);
    try {
      const previewed = await api.previewRun(
        workflowId,
        workspaceId,
        run?.status === "scanned" ? run.id : undefined,
        useAi
      );
      setRun(previewed);
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!run) return;
    setBusy(true);
    setError(null);
    try {
      const completed = await api.approveRun(run.id);
      setRun(completed);
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    if (!run) return;
    setBusy(true);
    setError(null);
    try {
      const rejected = await api.rejectRun(run.id);
      setRun(rejected);
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleUndo = async () => {
    if (!run) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.undoRun(run.id);
      setRun(res.run);
      setUndoSummary(
        `Restored ${res.undo.restored_count} item(s) and cleaned up ${res.undo.removed_folders.length} empty folder(s).`
      );
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const selectedWf = workflows.find((w) => w.id === workflowId);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Run Workflow</h1>
          <p className="text-sm text-[var(--text-muted)]">
            Scan safely without modifying files, inspect AI or fallback plan previews, approve changes, and undo anytime.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={handleResetDemo} disabled={busy}>
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Demo Study Folder
        </Button>
      </div>

      {error && <Alert variant="danger" title="Execution Guard">{error}</Alert>}
      {undoSummary && <Alert variant="info" title="Workspace Restored">{undoSummary}</Alert>}

      {/* Target Selection */}
      <Card>
        <CardHeader>
          <CardTitle>1. Select Workflow & Approved Workspace</CardTitle>
          <Button variant="ghost" size="sm" onClick={() => setShowAddWs((v) => !v)}>
            <FolderPlus className="h-4 w-4" />
            Register Folder
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {showAddWs && (
            <form
              onSubmit={handleRegisterWorkspace}
              className="grid grid-cols-1 gap-3 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3.5 sm:grid-cols-3"
            >
              <Input
                placeholder="Label (e.g. Semester 4 Notes)"
                value={newWsName}
                onChange={(e) => setNewWsName(e.target.value)}
                required
              />
              <Input
                className="font-mono text-xs"
                placeholder="Local folder path (e.g. D:\StudyNotes)"
                value={newWsPath}
                onChange={(e) => setNewWsPath(e.target.value)}
                required
              />
              <Button type="submit" size="sm" disabled={busy}>
                Verify & Register Workspace
              </Button>
            </form>
          )}

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Workflow</label>
              <Select
                value={workflowId}
                onChange={(e) => {
                  setWorkflowId(e.target.value);
                  setRun(null);
                }}
              >
                {workflows.map((wf) => (
                  <option key={wf.id} value={wf.id} disabled={wf.is_quarantined}>
                    {wf.name} (v{wf.current_version}){wf.is_quarantined ? " [QUARANTINED]" : ""}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Approved Workspace</label>
              <Select
                value={workspaceId}
                onChange={(e) => {
                  setWorkspaceId(e.target.value);
                  setRun(null);
                }}
              >
                {workspaces.map((ws) => (
                  <option key={ws.id} value={ws.id}>
                    {ws.name} — {ws.path}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border)] pt-3">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-[var(--text-muted)]">
              <input
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
                className="h-4 w-4 accent-[var(--accent)]"
              />
              <span>
                Use configured AI model (automatically falls back to deterministic rules if offline)
              </span>
            </label>

            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                onClick={handleScan}
                disabled={busy || !workflowId || !workspaceId || selectedWf?.is_quarantined}
              >
                <ScanSearch className="h-4 w-4" />
                Scan Folder
              </Button>
              <Button
                onClick={handlePreview}
                disabled={busy || !workflowId || !workspaceId || selectedWf?.is_quarantined}
              >
                <Eye className="h-4 w-4" />
                Generate Preview
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Security warnings (Prompt injection detection) */}
      {run && run.security_warnings.length > 0 && (
        <Alert variant="warning" title="Untrusted Content Security Notice">
          <p className="mb-2 text-xs">
            Worklet detected suspicious instructions inside scanned document text. Document text is isolated
            inside untrusted data tags and never allowed to control execution.
          </p>
          <ul className="list-disc space-y-1 pl-4 font-mono text-xs">
            {run.security_warnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </Alert>
      )}

      {/* Step 1: Scanned files summary */}
      {run && run.scan_summary.files && (
        <Card>
          <CardHeader>
            <CardTitle>
              2. Scanned Files ({run.scan_summary.total_scanned ?? run.scan_summary.files.length}) — Read-Only
            </CardTitle>
            <Badge variant="info">No files modified</Badge>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">File</th>
                    <th className="px-4 py-2.5">Type</th>
                    <th className="px-4 py-2.5">Extracted Content / Metadata Excerpt</th>
                    <th className="px-4 py-2.5">Guard Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {run.scan_summary.files.map((f) => (
                    <tr key={f.relpath}>
                      <td className="px-4 py-2.5 font-mono font-medium">{f.relpath}</td>
                      <td className="px-4 py-2.5 uppercase">{f.kind}</td>
                      <td className="max-w-md truncate px-4 py-2.5 text-[var(--text-muted)]">
                        {f.excerpt || "Metadata only"}
                      </td>
                      <td className="px-4 py-2.5">
                        {f.security_flags.length > 0 ? (
                          <Badge variant="warning">
                            <ShieldAlert className="h-3 w-3" />
                            Flagged ({f.security_flags.length})
                          </Badge>
                        ) : (
                          <Badge variant="success">Clean</Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Step 2: Execution Preview */}
      {run && run.operations.length > 0 && (
        <Card>
          <CardHeader>
            <div className="space-y-0.5">
              <CardTitle>3. Execution Preview (Run #{run.id})</CardTitle>
              <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
                <span>
                  Planner:{" "}
                  <strong className="text-[var(--text)]">
                    {run.used_fallback
                      ? "Deterministic Rule Fallback (Not AI-generated)"
                      : `${run.model_provider_used} / ${run.model_name_used}`}
                  </strong>
                </span>
                {run.fallback_reason && <span>· {run.fallback_reason}</span>}
              </div>
            </div>
            <Badge
              variant={
                run.status === "completed"
                  ? "success"
                  : run.status === "undone"
                  ? "info"
                  : run.status === "rejected" || run.status === "failed"
                  ? "danger"
                  : "warning"
              }
            >
              {run.status}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-4 p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Operation</th>
                    <th className="px-4 py-2.5">Original File</th>
                    <th className="px-4 py-2.5">Proposed Destination</th>
                    <th className="px-4 py-2.5">Classification / Reason</th>
                    <th className="px-4 py-2.5">Permission</th>
                    <th className="px-4 py-2.5">Validation</th>
                    <th className="px-4 py-2.5">Exec Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {run.operations.map((op) => (
                    <tr key={op.id}>
                      <td className="px-4 py-2.5 font-mono">{op.op_type}</td>
                      <td className="px-4 py-2.5 font-mono">{op.source_relpath || "—"}</td>
                      <td className="px-4 py-2.5 font-mono font-medium">
                        {op.destination_relpath}
                        {op.collision_resolved && (
                          <Badge variant="warning" className="ml-2">
                            Collision Renamed
                          </Badge>
                        )}
                      </td>
                      <td className="max-w-xs px-4 py-2.5 text-[var(--text-muted)]">{op.reason}</td>
                      <td className="px-4 py-2.5">
                        <Badge variant={op.permission_status === "allowed" ? "success" : "danger"}>
                          {op.permission_status}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5">
                        <Badge
                          variant={
                            op.validation_status === "valid"
                              ? "success"
                              : op.validation_status === "skipped"
                              ? "warning"
                              : "danger"
                          }
                        >
                          {op.validation_status}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5 font-mono">{op.execution_status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Preview generated file content if write_file exists (Developer Project Analyzer) */}
            {run.operations.some((o) => o.file_content) && (
              <div className="mx-5 rounded-md border border-[var(--border)] bg-[var(--bg)] p-4">
                <div className="mb-2 text-xs font-semibold">Generated File Content Preview</div>
                {run.operations
                  .filter((o) => o.file_content)
                  .map((o) => (
                    <pre key={o.id} className="max-h-64 overflow-auto whitespace-pre-wrap text-xs">
                      {o.file_content}
                    </pre>
                  ))}
              </div>
            )}

            {/* Approval / Execution Controls */}
            <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border)] px-5 py-4">
              {run.status === "preview_ready" ? (
                <>
                  <span className="text-xs text-[var(--text-muted)]">
                    No files have been modified yet. Backups will be captured automatically before execution.
                  </span>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" onClick={handleReject} disabled={busy}>
                      <X className="h-4 w-4" />
                      Reject / Cancel
                    </Button>
                    <Button onClick={handleApprove} disabled={busy}>
                      <Check className="h-4 w-4" />
                      {busy ? "Executing..." : "Approve & Execute"}
                    </Button>
                  </div>
                </>
              ) : run.status === "completed" || run.status === "failed" ? (
                <>
                  <div className="flex items-center gap-2 text-sm">
                    {run.status === "completed" ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                    ) : (
                      <AlertTriangle className="h-4 w-4 text-red-600 dark:text-red-400" />
                    )}
                    <span>
                      Completed: <strong>{run.execution_report.completed ?? 0}</strong> · Backups:{" "}
                      <strong>{run.execution_report.backups_created ?? 0}</strong> · Failed:{" "}
                      <strong>{run.execution_report.failed ?? 0}</strong>
                    </span>
                  </div>
                  <Button variant="outline" onClick={handleUndo} disabled={busy}>
                    <Undo2 className="h-4 w-4" />
                    Undo Execution
                  </Button>
                </>
              ) : (
                <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
                  <Play className="h-3.5 w-3.5" />
                  Run status is <strong className="font-mono">{run.status}</strong>. Click "Generate Preview" to start a new run.
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
