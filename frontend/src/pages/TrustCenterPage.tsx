import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  Lock,
  PackageCheck,
  Play,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Select,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import type { TrustCard, Workflow } from "@/types/worklet";

interface Props {
  workflows: Workflow[];
  initialWorkflowId: string | null;
}

export function TrustCenterPage({ workflows, initialWorkflowId }: Props) {
  const [workflowId, setWorkflowId] = useState<string>("");
  const [card, setCard] = useState<TrustCard | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialWorkflowId && workflows.some((w) => w.id === initialWorkflowId)) {
      setWorkflowId(initialWorkflowId);
    } else if (!workflowId && workflows.length > 0) {
      const study = workflows.find((w) => w.slug === "study-organizer") || workflows[0];
      setWorkflowId(study.id);
    }
  }, [initialWorkflowId, workflows, workflowId]);

  useEffect(() => {
    if (!workflowId) return;
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getTrustCard(workflowId)
      .then((res) => {
        if (active) setCard(res);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [workflowId]);

  const handleRunSuite = async () => {
    if (!workflowId) return;
    setRunning(true);
    setError(null);
    try {
      const updated = await api.runTrustSuite(workflowId);
      setCard(updated);
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold leading-tight tracking-[-0.025em]">Trust Center</h1>
        <div className="flex items-center gap-3">
          <div className="w-64">
            <Select value={workflowId} onChange={(e) => setWorkflowId(e.target.value)}>
              {workflows.map((wf) => (
                <option key={wf.id} value={wf.id}>
                  {wf.name} (v{wf.current_version})
                </option>
              ))}
            </Select>
          </div>
          <Button onClick={handleRunSuite} disabled={running || !workflowId}>
            <Play className="h-4 w-4" />
            {running ? "Running Attack & Undo Suite..." : "Run Security Tests"}
          </Button>
        </div>
      </div>

      {error && <Alert variant="danger">{error}</Alert>}

      {loading && !card && (
        <div className="space-y-4" aria-busy="true" aria-label="Loading trust card">
          <div className="h-24 animate-pulse rounded-lg border border-[var(--border)] bg-[var(--surface-muted)]" />
          <div className="h-56 animate-pulse rounded-lg border border-[var(--border)] bg-[var(--surface-muted)]" />
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="h-40 animate-pulse rounded-lg border border-[var(--border)] bg-[var(--surface-muted)]" />
            <div className="h-40 animate-pulse rounded-lg border border-[var(--border)] bg-[var(--surface-muted)]" />
          </div>
        </div>
      )}

      {card && (
        <>
          {card.is_quarantined && (
            <Alert variant="danger" title="Workflow Quarantined">
              {card.quarantine_reason}
            </Alert>
          )}

          {/* Trust Card Summary */}
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-6 pt-5">
              <div className="space-y-1 max-w-2xl">
                <div className="flex items-center gap-2.5">
                  {card.is_quarantined ? (
                    <ShieldAlert className="h-5 w-5 text-red-600 dark:text-red-400" />
                  ) : (
                    <ShieldCheck className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
                  )}
                  <h2 className="text-[17px] font-semibold leading-snug tracking-[-0.02em]">
                    Trust Card: {card.workflow_name} (v{card.workflow_version})
                  </h2>
                  <Badge>
                    {card.summary.passed}/{card.summary.total} passed
                  </Badge>
                </div>
                <p className="text-xs text-[var(--text-muted)]">{card.trust_score_explanation}</p>
                <p className="text-xs text-[var(--text-muted)]">
                  Last tested: {formatDateTime(card.last_tested_at)}
                </p>
              </div>
              <div className="text-right">
                <div className="text-xs text-[var(--text-muted)]">Calculated Trust Score</div>
                <div className="text-3xl font-semibold leading-none tracking-[-0.03em] tabular-nums">{card.trust_score}%</div>
              </div>
            </CardContent>
          </Card>

          {/* A. Attack Tests */}
          <Card>
            <CardHeader>
              <CardTitle>A. Adversarial & Sandbox Attack Tests</CardTitle>
              <div className="flex items-center gap-2 text-xs">
                <Badge variant="success">{card.summary.passed} passed</Badge>
                <Badge variant={card.summary.failed > 0 ? "danger" : "default"}>
                  {card.summary.failed} failed
                </Badge>
                <Badge>{card.summary.skipped} skipped</Badge>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              {card.attack_tests.length === 0 ? (
                <div className="p-5 text-sm text-[var(--text-muted)]">
                  No attack tests run yet. Click "Run Security Tests" to execute live sandbox and guard checks.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--text-muted)]">
                      <tr>
                        <th className="px-4 py-2.5">Test</th>
                        <th className="px-4 py-2.5">Result</th>
                        <th className="px-4 py-2.5">Measured Verification Details</th>
                        <th className="px-4 py-2.5 text-right">Duration</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]">
                      {card.attack_tests.map((t) => (
                        <tr key={t.id}>
                          <td className="px-4 py-2.5 font-mono font-medium">{t.test_name}</td>
                          <td className="px-4 py-2.5">
                            <span className="inline-flex items-center gap-1.5">
                              {t.status === "passed" ? (
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                              ) : (
                                <XCircle className="h-3.5 w-3.5 text-red-600 dark:text-red-400" />
                              )}
                              <Badge variant={t.status === "passed" ? "success" : "danger"}>
                                {t.status}
                              </Badge>
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-[var(--text-muted)]">{t.details}</td>
                          <td className="px-4 py-2.5 text-right font-mono">{t.duration_ms} ms</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* B. Undo Verification */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <RotateCcw className="h-4 w-4" />
                  B. Undo & Rollback Verification
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Operations Journaled</span>
                  <Badge variant={card.undo_verification.journaled ? "success" : "warning"}>
                    {card.undo_verification.journaled ? "Verified" : "Not yet"} (
                    {card.undo_verification.journal_entries_recorded} run entries)
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Pre-Modification Backups</span>
                  <Badge variant={card.undo_verification.backup_data_exists ? "success" : "warning"}>
                    {card.undo_verification.backup_data_exists ? "Verified" : "Pending"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Rollback Test Status</span>
                  <Badge
                    variant={
                      card.undo_verification.rollback_test_status === "passed"
                        ? "success"
                        : "warning"
                    }
                  >
                    {card.undo_verification.rollback_test_status}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Workspace Restored Cleanly</span>
                  <Badge variant={card.undo_verification.workspace_restored ? "success" : "warning"}>
                    {card.undo_verification.workspace_restored ? "Yes" : "Unverified"}
                  </Badge>
                </div>
                <p className="border-t border-[var(--border)] pt-2 text-[var(--text-muted)]">
                  {card.undo_verification.details}
                </p>
              </CardContent>
            </Card>

            {/* C. Permission Summary */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Lock className="h-4 w-4" />
                  C. Permission Summary
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {card.permission_summary.map((p) => (
                  <div key={p.permission} className="flex items-center justify-between gap-2">
                    <div>
                      <span className="font-mono font-medium">{p.permission}</span>
                      <div className="text-xs leading-relaxed text-[var(--text-muted)]">{p.description}</div>
                    </div>
                    <Badge
                      variant={
                        p.permission === "delete_files"
                          ? "danger"
                          : p.enabled
                          ? "success"
                          : "default"
                      }
                    >
                      {p.permission === "delete_files"
                        ? "Disabled (Policy)"
                        : p.enabled
                        ? "Granted"
                        : "Not Requested"}
                    </Badge>
                  </div>
                ))}
              </CardContent>
            </Card>

            {/* D. Model Check */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Cpu className="h-4 w-4" />
                  D. Model & Structured-Output Check
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Configured Provider</span>
                  <span className="font-mono font-medium">
                    {card.model_check.provider} / {card.model_check.model_name}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Live Availability</span>
                  <Badge variant={card.model_check.available ? "success" : "warning"}>
                    {card.model_check.available ? "Available" : "Offline (Fallback Active)"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Strict JSON Schema Validation</span>
                  <Badge variant={card.model_check.structured_output_validation ? "success" : "danger"}>
                    {card.model_check.structured_output_validation ? "Enforced" : "Failed"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Deterministic Fallback</span>
                  <span className="font-medium text-emerald-700 dark:text-emerald-400">{card.model_check.fallback_status}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Golden Cases Check</span>
                  <Badge
                    variant={
                      card.model_check.golden_cases_status === "passed"
                        ? "success"
                        : card.model_check.golden_cases_status === "failed"
                        ? "danger"
                        : "default"
                    }
                  >
                    {card.model_check.golden_cases_status || "not_run"}
                  </Badge>
                </div>
                {card.model_check.golden_cases_details && (
                  <p className="text-[11px] font-mono text-[var(--text-muted)]">
                    {card.model_check.golden_cases_details}
                  </p>
                )}
                <p className="border-t border-[var(--border)] pt-2 text-[var(--text-muted)]">
                  {card.model_check.message}
                </p>
              </CardContent>
            </Card>

            {/* E. Package Integrity */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <PackageCheck className="h-4 w-4" />
                  E. Package Integrity
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Manifest Validity</span>
                  <Badge variant={card.package_integrity.manifest_valid ? "success" : "danger"}>
                    {card.package_integrity.manifest_valid ? "Valid" : "Invalid"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Version</span>
                  <span className="font-mono">v{card.package_integrity.version}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">ZIP Archive Verification</span>
                  <Badge
                    variant={
                      card.package_integrity.verification_result === "verified"
                        ? "success"
                        : "warning"
                    }
                  >
                    {card.package_integrity.verification_result}
                  </Badge>
                </div>
                <div>
                  <span className="text-[var(--text-muted)]">SHA-256 Checksum</span>
                  <div className="mt-1 break-all rounded border border-[var(--border)] bg-[var(--bg)] p-2 font-mono text-[11px]">
                    {card.package_integrity.checksum || "Export ZIP package to generate SHA-256 checksum."}
                  </div>
                </div>
                <p className="text-[var(--text-muted)]">{card.package_integrity.notes}</p>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
