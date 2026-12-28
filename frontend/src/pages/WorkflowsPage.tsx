import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  Github,
  Package,
  Play,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import { Alert, Badge, Button, Card, CardContent, CardHeader, CardTitle, Input } from "@/components/ui";
import { PermissionConsentDialog } from "@/components/PermissionConsentDialog";
import { api } from "@/lib/api";
import type { Lang } from "@/lib/i18n";
import { formatDateTime } from "@/lib/utils";
import type {
  PermissionPromptPayload,
  Workflow,
  WorkflowDetail,
  WorkflowPackage,
} from "@/types/worklet";

interface Props {
  workflows: Workflow[];
  selectedWorkflowId: string | null;
  lang: Lang;
  onSelectWorkflow: (id: string | null) => void;
  onRefresh: () => Promise<void>;
  onNavigate: (page: string, workflowId?: string) => void;
}

export function WorkflowsPage({
  workflows,
  selectedWorkflowId,
  lang,
  onSelectWorkflow,
  onRefresh,
  onNavigate,
}: Props) {
  const [detail, setDetail] = useState<WorkflowDetail | null>(null);
  const [packages, setPackages] = useState<WorkflowPackage[]>([]);
  const [githubUrl, setGithubUrl] = useState("");
  const [expectedChecksum, setExpectedChecksum] = useState("");
  const [consentPrompt, setConsentPrompt] = useState<PermissionPromptPayload | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "danger"; text: string } | null>(null);

  const loadPackages = async () => {
    try {
      setPackages(await api.listPackages());
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadPackages();
  }, []);

  useEffect(() => {
    if (!selectedWorkflowId) {
      setDetail(null);
      return;
    }
    api
      .getWorkflow(selectedWorkflowId)
      .then(setDetail)
      .catch((err) => setFeedback({ type: "danger", text: err.message }));
  }, [selectedWorkflowId]);

  const handleExport = async (workflowId: string) => {
    setBusy(true);
    setFeedback(null);
    try {
      const pkg = await api.exportPackage(workflowId);
      setFeedback({
        type: "success",
        text: `Exported ${pkg.slug}-${pkg.version}.worklet (SHA-256: ${pkg.sha256_checksum})`,
      });
      await loadPackages();
      if (selectedWorkflowId) {
        setDetail(await api.getWorkflow(selectedWorkflowId));
      }
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleZipImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.importPackage(file, expectedChecksum, lang);
      if (res.requires_consent && res.permission_prompt) {
        setConsentPrompt(res.permission_prompt);
      } else {
        setFeedback({
          type: "success",
          text: `Installed '${res.workflow.name}' (v${res.workflow.current_version}) — SHA-256 verified: ${res.package.sha256_checksum.slice(0, 16)}...`,
        });
      }
      setExpectedChecksum("");
      await onRefresh();
      await loadPackages();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
      await onRefresh();
    } finally {
      e.target.value = "";
      setBusy(false);
    }
  };

  const handleConsentDecision = async (accept: boolean) => {
    if (!consentPrompt) return;
    setBusy(true);
    try {
      await api.consentPackage(consentPrompt.package_id, accept, "ui");
      setFeedback({
        type: accept ? "success" : "danger",
        text: accept
          ? `Consent recorded. '${consentPrompt.workflow_name}' is now enabled.`
          : `Permissions declined. '${consentPrompt.workflow_name}' remains disabled.`,
      });
      setConsentPrompt(null);
      await onRefresh();
      await loadPackages();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleGitHubInstall = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!githubUrl.trim()) return;
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.installFromGitHub(githubUrl.trim());
      setFeedback({
        type: "success",
        text: `Installed '${res.workflow.name}' from GitHub (${res.package.sha256_checksum.slice(0, 16)}...)`,
      });
      setGithubUrl("");
      await onRefresh();
      await loadPackages();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (wf: Workflow) => {
    setBusy(true);
    try {
      await api.deleteWorkflow(wf.id);
      onSelectWorkflow(null);
      await onRefresh();
      setFeedback({ type: "success", text: `Deleted workflow '${wf.name}'.` });
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  if (detail) {
    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Button variant="ghost" size="sm" onClick={() => onSelectWorkflow(null)}>
              <ArrowLeft className="h-4 w-4" />
              Back
            </Button>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-2xl font-semibold leading-tight tracking-[-0.025em]">{detail.name}</h1>
                <Badge>{detail.current_version}</Badge>
                {detail.is_quarantined && <Badge variant="danger">Quarantined</Badge>}
              </div>
              <p className="font-mono text-xs text-[var(--text-muted)]">
                {detail.slug} · {detail.template_type} · by {detail.author}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" onClick={() => onNavigate("trust", detail.id)}>
              <ShieldCheck className="h-4 w-4" />
              Trust Card
            </Button>
            <Button variant="outline" disabled={busy || detail.is_quarantined} onClick={() => handleExport(detail.id)}>
              <Package className="h-4 w-4" />
              Export ZIP
            </Button>
            <Button disabled={detail.is_quarantined} onClick={() => onNavigate("run", detail.id)}>
              <Play className="h-4 w-4" />
              Run Workflow
            </Button>
          </div>
        </div>

        {feedback && <Alert variant={feedback.type}>{feedback.text}</Alert>}

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Workflow Specification & Execution Steps</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-[var(--text-muted)]">{detail.description}</p>
              <div>
                <div className="mb-2 text-xs font-semibold text-[var(--text)]">
                  Registered Pipeline Steps
                </div>
                <div className="space-y-2">
                  {(detail.manifest_json.steps || []).map((step, i) => (
                    <div
                      key={step.step_type + i}
                      className="flex items-start justify-between gap-3 rounded-md border border-[var(--border)] px-3.5 py-2.5"
                    >
                      <div>
                        <div className="text-sm font-medium">
                          {i + 1}. {step.name}
                        </div>
                        <div className="text-xs text-[var(--text-muted)]">{step.description}</div>
                      </div>
                      <Badge className="font-mono">{step.step_type}</Badge>
                    </div>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-1.5 text-xs font-semibold text-[var(--text)]">
                  Prompt Guidance
                </div>
                <pre className="whitespace-pre-wrap rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs">
                  {detail.manifest_json.prompt_template || "Default template guidance"}
                </pre>
              </div>
            </CardContent>
          </Card>

          <div className="space-y-6">
            <Card>
              <CardHeader>
                <CardTitle>Declared Permissions</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {detail.permissions.map((p) => (
                  <div key={p.id} className="text-xs">
                    <div className="flex items-center justify-between font-mono font-medium">
                      <span>{p.permission}</span>
                      <Badge variant="success">Allowed</Badge>
                    </div>
                    <p className="mt-0.5 text-[var(--text-muted)]">{p.description}</p>
                  </div>
                ))}
                <div className="border-t border-[var(--border)] pt-2 text-xs text-[var(--text-muted)]">
                  <span className="font-mono">delete_files</span>: Disabled by default in Worklet MVP.
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Portable Packages ({detail.packages.length})</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {detail.packages.length === 0 ? (
                  <p className="text-xs text-[var(--text-muted)]">
                    Not exported yet. Click "Export ZIP" to build a checksummed portable archive.
                  </p>
                ) : (
                  detail.packages.map((pkg) => (
                    <div key={pkg.id} className="rounded-md border border-[var(--border)] p-3 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">v{pkg.version}</span>
                        <a
                          href={`/api/packages/${pkg.id}/download`}
                          className="inline-flex items-center gap-1 text-[var(--accent)] hover:underline"
                        >
                          <Download className="h-3.5 w-3.5" />
                          Download ZIP
                        </a>
                      </div>
                      <div className="mt-1 truncate font-mono text-[11px] text-[var(--text-muted)]">
                        SHA-256: {pkg.sha256_checksum}
                      </div>
                    </div>
                  ))
                )}
                {!detail.is_builtin && (
                  <Button
                    variant="destructive"
                    size="sm"
                    className="w-full"
                    disabled={busy}
                    onClick={() => handleDelete(detail)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete Custom Workflow
                  </Button>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold leading-tight tracking-[-0.025em]">My Workflows</h1>
        <Button onClick={() => onNavigate("builder")}>New Workflow</Button>
      </div>

      {feedback && <Alert variant={feedback.type}>{feedback.text}</Alert>}

      {/* Install / Import Portable Package */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Upload className="h-4 w-4" />
              Install Local .worklet Package
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Input
              placeholder="Optional expected SHA-256 checksum (for integrity verification)"
              value={expectedChecksum}
              onChange={(e) => setExpectedChecksum(e.target.value)}
            />
            <label className="flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed border-[var(--border)] bg-[var(--bg)] px-4 py-3 text-sm hover:bg-[var(--surface-muted)]">
              <Upload className="h-4 w-4" />
              <span>{busy ? "Verifying & importing..." : "Choose .worklet workflow package"}</span>
              <input type="file" accept=".worklet,.zip" className="hidden" onChange={handleZipImport} disabled={busy} />
            </label>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Github className="h-4 w-4" />
              Install Released .worklet from GitHub
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleGitHubInstall} className="space-y-3">
              <Input
                placeholder="https://github.com/owner/repo/releases/download/.../workflow.worklet"
                value={githubUrl}
                onChange={(e) => setGithubUrl(e.target.value)}
              />
              <Button type="submit" variant="outline" disabled={busy || !githubUrl.trim()}>
                Verify & Install from GitHub
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      {/* Workflows Grid */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {workflows.map((wf) => (
          <Card key={wf.id}>
            <CardContent className="space-y-3 pt-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="font-semibold">{wf.name}</h3>
                    <Badge>v{wf.current_version}</Badge>
                    {wf.is_builtin && <Badge variant="info">Built-in</Badge>}
                    {wf.is_quarantined && <Badge variant="danger">Quarantined</Badge>}
                    {wf.needs_consent && <Badge variant="warning">Needs Consent</Badge>}
                  </div>
                  <p className="mt-0.5 font-mono text-xs text-[var(--text-muted)]">
                    {wf.slug} · {wf.category}
                  </p>
                </div>
                {wf.is_quarantined ? (
                  <ShieldAlert className="h-5 w-5 text-red-600 dark:text-red-400" />
                ) : (
                  <CheckCircle2 className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
                )}
              </div>

              <p className="text-sm text-[var(--text-muted)]">{wf.description}</p>

              <div className="flex flex-wrap gap-1.5">
                {wf.permissions.map((p) => (
                  <Badge key={p.id} className="font-mono text-[11px]">
                    {p.permission}
                  </Badge>
                ))}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3">
                <span className="text-xs text-[var(--text-muted)]">
                  Updated {formatDateTime(wf.updated_at)}
                </span>
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="ghost" onClick={() => onSelectWorkflow(wf.id)}>
                    Details
                  </Button>
                  <Button size="sm" variant="outline" disabled={busy || wf.is_quarantined} onClick={() => handleExport(wf.id)}>
                    Export
                  </Button>
                  <Button size="sm" disabled={wf.is_quarantined || wf.needs_consent} onClick={() => onNavigate("run", wf.id)}>
                    Run
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Recorded Packages */}
      {packages.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Exported & Installed Packages</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Slug</th>
                    <th className="px-4 py-2.5">Version</th>
                    <th className="px-4 py-2.5">Source</th>
                    <th className="px-4 py-2.5">SHA-256 Checksum</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Archive</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {packages.map((p) => (
                    <tr key={p.id}>
                      <td className="px-4 py-2.5 font-mono font-medium">{p.slug}</td>
                      <td className="px-4 py-2.5">{p.version}</td>
                      <td className="px-4 py-2.5">{p.source_type}</td>
                      <td className="px-4 py-2.5 font-mono text-[11px]">{p.sha256_checksum}</td>
                      <td className="px-4 py-2.5">
                        <Badge variant={p.quarantined ? "danger" : p.verified ? "success" : "warning"}>
                          {p.quarantined ? "Quarantined" : p.verified ? "Verified" : "Unverified"}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        {!p.quarantined && (
                          <a
                            href={`/api/packages/${p.id}/download`}
                            className="inline-flex items-center gap-1 text-[var(--accent)] hover:underline"
                          >
                            <Download className="h-3.5 w-3.5" />
                            ZIP
                          </a>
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
      {consentPrompt && (
        <PermissionConsentDialog
          prompt={consentPrompt}
          lang={lang}
          busy={busy}
          onDecision={handleConsentDecision}
          onClose={() => setConsentPrompt(null)}
        />
      )}
    </div>
  );
}
