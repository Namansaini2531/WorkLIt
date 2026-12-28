import { useEffect, useState } from "react";
import { Download, PackageCheck, ShieldAlert } from "lucide-react";
import { Alert, Badge, Button, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import { PermissionConsentDialog } from "@/components/PermissionConsentDialog";
import { api } from "@/lib/api";
import { tr, type Lang } from "@/lib/i18n";
import type { GalleryEntry, PermissionPromptPayload } from "@/types/worklet";

interface Props {
  lang: Lang;
  onRefresh: () => Promise<void>;
}

export function GalleryPage({ lang, onRefresh }: Props) {
  const [source, setSource] = useState("bundled_offline");
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [consentPrompt, setConsentPrompt] = useState<PermissionPromptPayload | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "danger"; text: string } | null>(null);

  useEffect(() => {
    api
      .getGallery()
      .then((res) => {
        setSource(res.source);
        setEntries(res.workflows);
      })
      .catch((err) => setFeedback({ type: "danger", text: err.message }));
  }, []);

  const handleInstall = async (id: string) => {
    setBusyId(id);
    setFeedback(null);
    try {
      const res = await api.installFromGallery(id, lang);
      if (res.requires_consent) {
        setConsentPrompt(res.permission_prompt);
      } else {
        setFeedback({
          type: "success",
          text: `Verified & installed '${res.workflow.name}' (v${res.workflow.current_version}).`,
        });
      }
      await onRefresh();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusyId(null);
    }
  };

  const handleConsent = async (accept: boolean) => {
    if (!consentPrompt) return;
    setBusyId(consentPrompt.workflow_id);
    try {
      await api.consentPackage(consentPrompt.package_id, accept, "ui");
      setFeedback({
        type: accept ? "success" : "danger",
        text: accept
          ? `Consent recorded and enabled '${consentPrompt.workflow_name}'.`
          : `Declined permissions. '${consentPrompt.workflow_name}' remains disabled.`,
      });
      setConsentPrompt(null);
      await onRefresh();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold leading-tight tracking-[-0.025em]">
          {tr("gallery.title", lang)}
        </h1>
        <Badge variant="info">
          {source === "bundled_offline"
            ? tr("gallery.offline_source", lang)
            : tr("gallery.github_source", lang)}
        </Badge>
      </div>

      {feedback && <Alert variant={feedback.type}>{feedback.text}</Alert>}

      {entries.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-sm text-[var(--text-muted)]">
            {tr("gallery.empty", lang)}
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {entries.map((item) => (
            <Card key={item.id} className="flex flex-col">
              <CardHeader>
                <div className="min-w-0">
                  <CardTitle className="truncate">{item.name}</CardTitle>
                  <div className="mt-0.5 font-mono text-[11px] text-[var(--text-muted)]">
                    v{item.version} · {item.author}
                  </div>
                </div>
                <Badge
                  variant={
                    item.risk_level === "high"
                      ? "danger"
                      : item.risk_level === "medium"
                      ? "warning"
                      : "info"
                  }
                >
                  {tr(`risk.${item.risk_level}`, lang)}
                </Badge>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col justify-between gap-4 text-xs">
                <div className="space-y-3">
                  <p className="leading-relaxed text-[var(--text-muted)]">{item.description}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {item.permission_summary.map((p) => (
                      <Badge key={p} className="font-mono text-[11px]">
                        {p}
                      </Badge>
                    ))}
                  </div>
                  <div className="rounded border border-[var(--border)] bg-[var(--bg)] p-2 font-mono text-[11px] break-all">
                    <div className="mb-0.5 flex items-center gap-1 text-[var(--text)]">
                      <PackageCheck className="h-3.5 w-3.5" />
                      <span>{tr("gallery.checksum_verified", lang)}</span>
                    </div>
                    <span className="text-[var(--text-muted)]">{item.checksum}</span>
                  </div>
                  {!item.trust_summary && (
                    <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
                      <ShieldAlert className="h-3.5 w-3.5" />
                      {tr("gallery.trust_unavailable", lang)}
                    </div>
                  )}
                </div>

                <Button
                  className="w-full"
                  disabled={busyId === item.id}
                  onClick={() => handleInstall(item.id)}
                >
                  <Download className="h-4 w-4" />
                  {busyId === item.id ? "..." : tr("action.install", lang)}
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {consentPrompt && (
        <PermissionConsentDialog
          prompt={consentPrompt}
          lang={lang}
          busy={busyId !== null}
          onDecision={handleConsent}
          onClose={() => setConsentPrompt(null)}
        />
      )}
    </div>
  );
}
