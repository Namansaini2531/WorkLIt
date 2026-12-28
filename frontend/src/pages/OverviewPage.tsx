import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  FolderKanban,
  Play,
  Plus,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import { formatDateTime } from "@/lib/utils";
import type { OverviewData, Workflow } from "@/types/worklet";

interface Props {
  overview: OverviewData | null;
  workflows: Workflow[];
  onNavigate: (page: string, workflowId?: string) => void;
}

export function OverviewPage({ overview, workflows, onNavigate }: Props) {
  const counts = overview?.counts;
  const model = overview?.model_status;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-[var(--text-muted)]">
            Live workflow execution, security verification, and model readiness from local SQLite state.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" onClick={() => onNavigate("builder")}>
            <Plus className="h-4 w-4" />
            Create Workflow
          </Button>
          <Button onClick={() => onNavigate("run")}>
            <Play className="h-4 w-4" />
            Run Workflow
          </Button>
        </div>
      </div>

      {/* Real backend metrics */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
              <span>Installed Workflows</span>
              <FolderKanban className="h-4 w-4" />
            </div>
            <div className="mt-2 text-2xl font-semibold tabular-nums">
              {counts?.workflows ?? workflows.length}
            </div>
            <div className="mt-1 text-xs text-[var(--text-muted)]">
              {counts?.packages ?? 0} portable packages · {counts?.quarantined_workflows ?? 0} quarantined
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
              <span>Executions</span>
              <Activity className="h-4 w-4" />
            </div>
            <div className="mt-2 text-2xl font-semibold tabular-nums">
              {counts?.total_runs ?? 0}
            </div>
            <div className="mt-1 text-xs text-[var(--text-muted)]">
              {counts?.completed_runs ?? 0} completed · {counts?.undone_runs ?? 0} undone ·{" "}
              {counts?.failed_runs ?? 0} failed
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
              <span>Model Provider</span>
              {model?.available ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
              )}
            </div>
            <div className="mt-2 truncate text-base font-semibold">
              {model ? `${model.provider} / ${model.model_name}` : "Loading..."}
            </div>
            <div className="mt-1 truncate text-xs text-[var(--text-muted)]">
              {model?.available ? "Connected" : "Fallback ready (offline-safe)"}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
              <span>Recent Trust Tests</span>
              <ShieldCheck className="h-4 w-4" />
            </div>
            <div className="mt-2 text-2xl font-semibold tabular-nums">
              {counts ? `${counts.recent_tests_passed}/${counts.recent_tests_passed + counts.recent_tests_failed}` : "0/0"}
            </div>
            <div className="mt-1 text-xs text-[var(--text-muted)]">
              {counts?.recent_tests_failed ? `${counts.recent_tests_failed} failed` : "Run tests in Trust Center"}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Installed Workflows */}
        <Card>
          <CardHeader>
            <CardTitle>Installed Workflows</CardTitle>
            <Button variant="ghost" size="sm" onClick={() => onNavigate("workflows")}>
              View all
            </Button>
          </CardHeader>
          <CardContent className="divide-y divide-[var(--border)] p-0">
            {workflows.length === 0 ? (
              <div className="p-5 text-sm text-[var(--text-muted)]">No workflows installed yet.</div>
            ) : (
              workflows.slice(0, 5).map((wf) => (
                <div key={wf.id} className="flex items-center justify-between gap-4 px-5 py-3.5">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <button
                        className="truncate text-sm font-medium hover:underline cursor-pointer"
                        onClick={() => onNavigate("workflows", wf.id)}
                      >
                        {wf.name}
                      </button>
                      <Badge>{wf.current_version}</Badge>
                      {wf.is_quarantined && <Badge variant="danger">Quarantined</Badge>}
                    </div>
                    <p className="mt-0.5 truncate text-xs text-[var(--text-muted)]">{wf.description}</p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={wf.is_quarantined}
                    onClick={() => onNavigate("run", wf.id)}
                  >
                    Run
                  </Button>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        {/* Recent Executions */}
        <Card>
          <CardHeader>
            <CardTitle>Recent Executions</CardTitle>
            <Button variant="ghost" size="sm" onClick={() => onNavigate("history")}>
              History
            </Button>
          </CardHeader>
          <CardContent className="divide-y divide-[var(--border)] p-0">
            {!overview?.recent_runs.length ? (
              <div className="p-5 text-sm text-[var(--text-muted)]">
                No workflow runs recorded yet. Click "Run Workflow" to scan and preview a folder.
              </div>
            ) : (
              overview.recent_runs.map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-4 px-5 py-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-sm font-medium">
                      <span className="truncate">{r.workflow_name}</span>
                      <span className="font-mono text-xs text-[var(--text-muted)]">#{r.id}</span>
                    </div>
                    <div className="mt-0.5 text-xs text-[var(--text-muted)]">
                      {r.workspace_name} · {r.used_fallback ? "Deterministic fallback" : r.model_provider_used} ·{" "}
                      {formatDateTime(r.created_at)}
                    </div>
                  </div>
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
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent Trust Test Results */}
      <Card>
        <CardHeader>
          <CardTitle>Recent Security & Trust Verification Checks</CardTitle>
          <Button variant="ghost" size="sm" onClick={() => onNavigate("trust")}>
            Open Trust Center
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          {!overview?.recent_trust_tests.length ? (
            <div className="p-5 text-sm text-[var(--text-muted)]">
              No security tests executed yet. Open the Trust Center to run live attack, sandbox, and undo verification checks.
            </div>
          ) : (
            <div className="divide-y divide-[var(--border)]">
              {overview.recent_trust_tests.slice(0, 6).map((t) => (
                <div key={t.id} className="flex items-center justify-between gap-4 px-5 py-2.5 text-sm">
                  <div className="flex items-center gap-2.5 min-w-0">
                    {t.status === "passed" ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                    ) : (
                      <XCircle className="h-4 w-4 shrink-0 text-red-600 dark:text-red-400" />
                    )}
                    <span className="font-mono text-xs">{t.test_name}</span>
                    <span className="truncate text-xs text-[var(--text-muted)]">{t.details}</span>
                  </div>
                  <Badge variant={t.status === "passed" ? "success" : "danger"}>{t.status}</Badge>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
