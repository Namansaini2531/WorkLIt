import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Eye,
  FolderPlus,
  Laptop,
  Link2,
  Play,
  RotateCcw,
  ScanSearch,
  ShieldAlert,
  Undo2,
  X,
} from "lucide-react";
import { AuditTimeline } from "@/components/AuditTimeline";
import { ChainRunnerDialog } from "@/components/ChainRunnerDialog";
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
import { tr, type Lang } from "@/lib/i18n";
import type {
  AuditEventItem,
  ContextReportData,
  ExecutionRun,
  Workflow,
  Workspace,
} from "@/types/worklet";

interface Props {
  workflows: Workflow[];
  workspaces: Workspace[];
  initialWorkflowId: string | null;
  lang: Lang;
  onRefreshAll: () => Promise<void>;
}

export function RunWorkflowPage({
  workflows,
  workspaces,
  initialWorkflowId,
  lang,
  onRefreshAll,
}: Props) {
  const [workflowId, setWorkflowId] = useState<string>("");
  const [workspaceId, setWorkspaceId] = useState<string>("");
  const [useAi, setUseAi] = useState(true);
  const [unsafeDemo, setUnsafeDemo] = useState(false);

  // Assignment Submission Assistant inputs
  const [assignmentName, setAssignmentName] = useState("Assign3");
  const [subject, setSubject] = useState("OS");
  const [rollNumber, setRollNumber] = useState("CS2027_042");
  const [namingPattern, setNamingPattern] = useState("{roll}_{subject}_{assignment}");
  const [instructions, setInstructions] = useState("");

  const [contextReport, setContextReport] = useState<ContextReportData | null>(null);
  const [run, setRun] = useState<ExecutionRun | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [blockedCount, setBlockedCount] = useState(0);

  // Per-item approvals & high-risk confirmation
  const [itemApprovals, setItemApprovals] = useState<Record<string, boolean>>({});
  const [highRiskConfirmText, setHighRiskConfirmText] = useState("");
  const [locateChoices, setLocateChoices] = useState<Record<string, string>>({});

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [undoSummary, setUndoSummary] = useState<string | null>(null);
  const [showChainDialog, setShowChainDialog] = useState(false);

  // Inline workspace registration
  const [showAddWs, setShowAddWs] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [newWsPath, setNewWsPath] = useState("");

  useEffect(() => {
    if (initialWorkflowId && workflows.some((w) => w.id === initialWorkflowId)) {
      setWorkflowId(initialWorkflowId);
    } else if (!workflowId && workflows.length > 0) {
      const flagship =
        workflows.find((w) => w.slug === "assignment-submission-assistant") ||
        workflows.find((w) => w.slug === "study-organizer") ||
        workflows[0];
      setWorkflowId(flagship.id);
    }
  }, [initialWorkflowId, workflows, workflowId]);

  useEffect(() => {
    if (!workspaceId && workspaces.length > 0) {
      setWorkspaceId(workspaces[0].id);
    }
  }, [workspaces, workspaceId]);

  const loadAudit = async (runId: string) => {
    try {
      const res = await api.getRunAudit(runId, lang);
      setAuditEvents(res.events);
      setBlockedCount(res.blocked_count);
      if (res.context_report) {
        setContextReport(res.context_report);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (run?.id) {
      loadAudit(run.id);
    }
  }, [lang, run?.id]);

  const syncItemDefaults = (r: ExecutionRun) => {
    const map: Record<string, boolean> = {};
    for (const op of r.operations) {
      map[op.id] = op.validation_status === "valid" && op.permission_status === "allowed" && op.risk_tier !== "high";
    }
    setItemApprovals(map);
    setHighRiskConfirmText("");
  };

  const handleDetectContext = async () => {
    if (!workspaceId) return;
    setBusy(true);
    setError(null);
    try {
      setContextReport(await api.detectContext(workspaceId));
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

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
    setAuditEvents([]);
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
      await loadAudit(scanned.id);
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async (dryRun = false) => {
    if (!workflowId || !workspaceId) return;
    setBusy(true);
    setError(null);
    setUndoSummary(null);
    try {
      const previewed = await api.previewRun(
        workflowId,
        workspaceId,
        run?.status === "scanned" ? run.id : undefined,
        useAi,
        {
          dry_run: dryRun,
          lang,
          inputs: {
            assignment_name: assignmentName,
            subject,
            roll_number: rollNumber,
            naming_pattern: namingPattern,
            instructions,
            open_draft: true,
          },
          provider_override: unsafeDemo ? "simulated_attacker" : undefined,
        }
      );
      setRun(previewed);
      syncItemDefaults(previewed);
      await loadAudit(previewed.id);
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleResolveMissing = async (action: "locate" | "skip" | "stop", missingItem: string) => {
    if (!run) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.resolveNeedsInput(
        run.id,
        action,
        missingItem,
        locateChoices[missingItem],
        lang
      );
      setRun(updated);
      syncItemDefaults(updated);
      await loadAudit(updated.id);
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
      const hasConfirmedHighRisk =
        highRiskConfirmText.trim().toUpperCase() === "OPEN" ||
        highRiskConfirmText.trim().toUpperCase() === "CONFIRM";
      const items = run.operations.map((op) => ({
        operation_id: op.id,
        approved: Boolean(itemApprovals[op.id]),
        high_risk_confirmed: op.risk_tier === "high" && Boolean(itemApprovals[op.id]) && hasConfirmedHighRisk,
      }));
      const completed = await api.approveRun(run.id, {
        items,
        confirm_high_risk: hasConfirmedHighRisk,
        confirmation_text: highRiskConfirmText,
        lang,
      });
      setRun(completed);
      await loadAudit(completed.id);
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
      await loadAudit(rejected.id);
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
      const skippedMod = (res.undo as { skipped_modified_count?: number }).skipped_modified_count ?? 0;
      setUndoSummary(
        `Restored/removed ${res.undo.restored_count} item(s), pruned ${res.undo.removed_folders.length} empty folder(s)` +
          (skippedMod > 0 ? `, kept ${skippedMod} user-modified file(s).` : ".")
      );
      await loadAudit(run.id);
      await onRefreshAll();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const selectedWf = workflows.find((w) => w.id === workflowId);
  const isAssignment = selectedWf?.template_type === "assignment_submission";
  const highRiskSelected = Boolean(
    run?.operations.some((op) => op.risk_tier === "high" && itemApprovals[op.id] && op.validation_status === "valid")
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold leading-tight tracking-[-0.025em]">
          {tr("nav.run", lang)}
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setShowChainDialog(true)}>
            <Link2 className="h-3.5 w-3.5" />
            {tr("chain.organize_submit", lang)}
          </Button>
          <Button variant="outline" size="sm" onClick={handleResetDemo} disabled={busy}>
            <RotateCcw className="h-3.5 w-3.5" />
            {tr("action.reset_demo", lang)}
          </Button>
        </div>
      </div>

      {error && <Alert variant="danger">{error}</Alert>}
      {undoSummary && <Alert variant="info">{undoSummary}</Alert>}

      {/* Workflow & Workspace Selection */}
      <Card>
        <CardHeader>
          <CardTitle>1. {tr("nav.workflows", lang)} & {tr("settings.workspaces", lang)}</CardTitle>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={handleDetectContext} disabled={busy || !workspaceId}>
              <Laptop className="h-4 w-4" />
              {tr("action.detect_context", lang)}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setShowAddWs((v) => !v)}>
              <FolderPlus className="h-4 w-4" />
              {tr("action.register_folder", lang)}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {showAddWs && (
            <form
              onSubmit={handleRegisterWorkspace}
              className="grid grid-cols-1 gap-3 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3.5 sm:grid-cols-3"
            >
              <Input
                placeholder="Label (e.g. OS Assign3)"
                value={newWsName}
                onChange={(e) => setNewWsName(e.target.value)}
                required
              />
              <Input
                className="font-mono text-xs"
                placeholder="Folder path"
                value={newWsPath}
                onChange={(e) => setNewWsPath(e.target.value)}
                required
              />
              <Button type="submit" size="sm" disabled={busy}>
                {tr("action.register_folder", lang)}
              </Button>
            </form>
          )}

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">{tr("nav.workflows", lang)}</label>
              <Select
                value={workflowId}
                onChange={(e) => {
                  setWorkflowId(e.target.value);
                  setRun(null);
                  setAuditEvents([]);
                }}
              >
                {workflows.map((wf) => (
                  <option key={wf.id} value={wf.id} disabled={wf.is_quarantined || wf.needs_consent}>
                    {wf.name} (v{wf.current_version})
                    {wf.is_quarantined ? " [QUARANTINED]" : wf.needs_consent ? " [NEEDS CONSENT]" : ""}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">{tr("settings.workspaces", lang)}</label>
              <Select
                value={workspaceId}
                onChange={(e) => {
                  setWorkspaceId(e.target.value);
                  setRun(null);
                  setAuditEvents([]);
                  setContextReport(null);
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

          {isAssignment && (
            <div className="grid grid-cols-1 gap-3 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3.5 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1 block text-xs font-medium">Subject</label>
                <Input value={subject} onChange={(e) => setSubject(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Assignment</label>
                <Input value={assignmentName} onChange={(e) => setAssignmentName(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Roll Number (Synthetic)</label>
                <Input className="font-mono text-xs" value={rollNumber} onChange={(e) => setRollNumber(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Naming Pattern</label>
                <Input className="font-mono text-xs" value={namingPattern} onChange={(e) => setNamingPattern(e.target.value)} />
              </div>
              <div className="sm:col-span-2 lg:col-span-4">
                <label className="mb-1 block text-xs font-medium">Instructions (English or हिंदी)</label>
                <Input
                  placeholder="e.g. Find latest OS report, Python code, and screenshot / नवीनतम OS रिपोर्ट ढूंढें"
                  value={instructions}
                  onChange={(e) => setInstructions(e.target.value)}
                />
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border)] pt-3">
            <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--text-muted)]">
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={useAi}
                  onChange={(e) => setUseAi(e.target.checked)}
                  className="h-4 w-4 accent-[var(--accent)]"
                />
                <span>Use configured AI model (fallback if offline)</span>
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-red-700 dark:text-red-400">
                <input
                  type="checkbox"
                  checked={unsafeDemo}
                  onChange={(e) => setUnsafeDemo(e.target.checked)}
                  className="h-4 w-4 accent-[var(--accent)]"
                />
                <span>{tr("unsafe_demo.attacker_model", lang)}</span>
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" onClick={handleScan} disabled={busy || !workflowId || !workspaceId}>
                <ScanSearch className="h-4 w-4" />
                {tr("action.scan_folder", lang)}
              </Button>
              <Button variant="outline" onClick={() => handlePreview(true)} disabled={busy || !workflowId || !workspaceId}>
                <Eye className="h-4 w-4" />
                {tr("action.dry_run", lang)}
              </Button>
              <Button onClick={() => handlePreview(false)} disabled={busy || !workflowId || !workspaceId}>
                <Play className="h-4 w-4" />
                {tr("action.preview", lang)}
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* ContextReport Panel */}
      {contextReport && (
        <Card>
          <CardHeader>
            <CardTitle>{tr("context.title", lang)}</CardTitle>
            <Badge variant="info">{tr("context.layout", lang)}: {contextReport.layout_type}</Badge>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-4 text-xs md:grid-cols-2">
            <div>
              <div className="mb-1.5 font-semibold">{tr("context.folders", lang)}</div>
              <div className="space-y-1">
                {Object.entries(contextReport.known_folders).map(([k, v]) => (
                  <div key={k} className="flex items-center justify-between gap-2 font-mono">
                    <span>{k}</span>
                    <span className="truncate text-[var(--text-muted)]">
                      {v.path} {v.onedrive_redirected ? "(OneDrive)" : ""}
                    </span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <div className="mb-1.5 font-semibold">{tr("context.apps", lang)}</div>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(contextReport.installed_apps).map(([k, v]) => (
                  <Badge key={k} variant={v.detected ? "success" : "default"}>
                    {k}: {v.detected ? v.source : "not found"}
                  </Badge>
                ))}
              </div>
              <p className="mt-2 text-[var(--text-muted)]">{tr("context.no_apps_launched", lang)}</p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* NEEDS_INPUT Panel */}
      {run?.status === "needs_input" && run.needs_input_json && (
        <Card className="border-amber-600/40">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
              {tr("status.needs_input", lang)}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            {run.needs_input_json.missing_items.map((miss) => (
              <div key={miss.item} className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3">
                <div className="text-sm font-medium">{miss.question}</div>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="min-w-[200px] flex-1">
                    <Select
                      value={locateChoices[miss.item] || ""}
                      onChange={(e) =>
                        setLocateChoices((prev) => ({ ...prev, [miss.item]: e.target.value }))
                      }
                    >
                      <option value="">Choose file inside workspace...</option>
                      {run.needs_input_json?.available_files.map((fp) => (
                        <option key={fp} value={fp}>
                          {fp}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <Button
                    size="sm"
                    disabled={busy || !locateChoices[miss.item]}
                    onClick={() => handleResolveMissing("locate", miss.item)}
                  >
                    {tr("action.locate_file", lang)}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => handleResolveMissing("skip", miss.item)}
                  >
                    {tr("action.skip_item", lang)}
                  </Button>
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={busy}
                    onClick={() => handleResolveMissing("stop", miss.item)}
                  >
                    {tr("action.stop_run", lang)}
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Risk-Tiered Preview Table */}
      {run && run.operations.length > 0 && (
        <Card>
          <CardHeader>
            <div className="space-y-1">
              <CardTitle>
                Run #{run.id} — {run.is_dry_run ? tr("action.dry_run", lang) : "Execution Preview"}
              </CardTitle>
              <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
                <span>
                  {run.model_provider_used === "simulated_attacker" ? (
                    <Badge variant="danger">{tr("audit.simulated_attacker_label", lang)}</Badge>
                  ) : run.used_fallback ? (
                    tr("audit.fallback_label", lang)
                  ) : (
                    `${run.model_provider_used} / ${run.model_name_used}`
                  )}
                </span>
                <Badge variant="info">
                  {tr("risk.low", lang)}: {run.risk_summary?.low ?? 0}
                </Badge>
                <Badge variant="warning">
                  {tr("risk.medium", lang)}: {run.risk_summary?.medium ?? 0}
                </Badge>
                <Badge variant="danger">
                  {tr("risk.high", lang)}: {run.risk_summary?.high ?? 0}
                </Badge>
              </div>
            </div>
            <Badge
              variant={
                run.status === "completed"
                  ? "success"
                  : run.status === "undone"
                  ? "info"
                  : run.status === "failed" || run.status === "rejected"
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
                    <th className="px-3 py-2.5">Allow</th>
                    <th className="px-3 py-2.5">Risk</th>
                    <th className="px-3 py-2.5">Op</th>
                    <th className="px-3 py-2.5">Source → Destination</th>
                    <th className="px-3 py-2.5">Reason / Flags</th>
                    <th className="px-3 py-2.5">Validation</th>
                    <th className="px-3 py-2.5">Exec</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {run.operations.map((op) => {
                    const blocked = op.validation_status === "invalid" || op.permission_status === "denied";
                    return (
                      <tr key={op.id} className={blocked ? "bg-red-500/5" : ""}>
                        <td className="px-3 py-2.5">
                          <input
                            type="checkbox"
                            disabled={blocked || run.status !== "preview_ready"}
                            checked={Boolean(itemApprovals[op.id])}
                            onChange={(e) =>
                              setItemApprovals((prev) => ({ ...prev, [op.id]: e.target.checked }))
                            }
                            className="h-4 w-4 accent-[var(--accent)]"
                          />
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge
                            variant={
                              op.risk_tier === "high"
                                ? "danger"
                                : op.risk_tier === "medium"
                                ? "warning"
                                : "info"
                            }
                          >
                            {tr(`risk.${op.risk_tier}`, lang)}
                          </Badge>
                          {!op.is_undoable && (
                            <div className="mt-1">
                              <Badge variant="danger">{tr("status.not_undoable", lang)}</Badge>
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5 font-mono">{op.op_type}</td>
                        <td className="px-3 py-2.5 font-mono">
                          <div className="text-[var(--text-muted)]">{op.source_relpath || "(new)"}</div>
                          <div className="font-medium">→ {op.destination_relpath}</div>
                          {op.version_flag && (
                            <div className="mt-1">
                              <Badge variant="warning">{op.version_flag}</Badge>
                            </div>
                          )}
                          {op.collision_resolved && (
                            <Badge variant="warning" className="mt-1">
                              Collision Renamed
                            </Badge>
                          )}
                        </td>
                        <td className="max-w-xs px-3 py-2.5 text-[var(--text-muted)]">
                          <div>{op.reason}</div>
                          {op.validation_message && blocked && (
                            <div className="mt-1 font-medium text-red-700 dark:text-red-400">
                              <ShieldAlert className="mr-1 inline h-3 w-3" />
                              {op.validation_message}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge
                            variant={
                              op.validation_status === "valid"
                                ? "success"
                                : op.validation_status === "skipped"
                                ? "warning"
                                : "danger"
                            }
                          >
                            {blocked ? tr("status.blocked", lang) : op.validation_status}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5 font-mono">{op.execution_status}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {highRiskSelected && run.status === "preview_ready" && (
              <div className="mx-5 rounded-md border border-red-600/40 bg-red-500/5 p-3.5 text-xs space-y-2">
                <div className="font-semibold text-red-700 dark:text-red-400">
                  {tr("risk.confirm_title", lang)}
                </div>
                <p className="text-[var(--text-muted)]">{tr("risk.open_draft_warning", lang)}</p>
                <Input
                  className="max-w-xs font-mono text-xs"
                  placeholder={tr("risk.confirm_body", lang, { token: "OPEN" })}
                  value={highRiskConfirmText}
                  onChange={(e) => setHighRiskConfirmText(e.target.value)}
                />
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border)] px-5 py-4">
              {run.status === "preview_ready" ? (
                <>
                  <span className="text-xs text-[var(--text-muted)]">
                    Same plan object is used for dry-run preview and execution.
                  </span>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" onClick={handleReject} disabled={busy}>
                      <X className="h-4 w-4" />
                      {tr("action.reject_cancel", lang)}
                    </Button>
                    <Button onClick={handleApprove} disabled={busy}>
                      <Check className="h-4 w-4" />
                      {tr("action.approve_execute", lang)}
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
                      Completed: <strong>{run.execution_report.completed ?? 0}</strong> · Blocked:{" "}
                      <strong>{run.execution_report.blocked ?? 0}</strong> · Skipped:{" "}
                      <strong>{run.execution_report.skipped ?? 0}</strong> · Failed:{" "}
                      <strong>{run.execution_report.failed ?? 0}</strong>
                    </span>
                  </div>
                  <Button variant="outline" onClick={handleUndo} disabled={busy}>
                    <Undo2 className="h-4 w-4" />
                    {tr("action.undo", lang)}
                  </Button>
                </>
              ) : null}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Plain-Language Bilingual Audit Timeline */}
      {auditEvents.length > 0 && (
        <AuditTimeline events={auditEvents} lang={lang} blockedCount={blockedCount} />
      )}

      {showChainDialog && (
        <ChainRunnerDialog
          workspaces={workspaces}
          lang={lang}
          onClose={() => setShowChainDialog(false)}
          onRefresh={onRefreshAll}
        />
      )}
    </div>
  );
}
