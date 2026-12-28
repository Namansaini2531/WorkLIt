import { ShieldAlert, ShieldCheck, X } from "lucide-react";
import { Alert, Badge, Button, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import { tr, type Lang } from "@/lib/i18n";
import type { PermissionPromptPayload } from "@/types/worklet";

interface Props {
  prompt: PermissionPromptPayload;
  lang: Lang;
  busy?: boolean;
  onDecision: (accept: boolean) => void;
  onClose: () => void;
}

export function PermissionConsentDialog({
  prompt,
  lang,
  busy = false,
  onDecision,
  onClose,
}: Props) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <Card className="w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-amber-600 dark:text-amber-400" />
            <CardTitle>{tr("consent.title", lang)}</CardTitle>
          </div>
          <Button size="icon" variant="ghost" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-base font-semibold">{prompt.workflow_name}</span>
              <Badge>v{prompt.version}</Badge>
            </div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{tr("consent.subtitle", lang)}</p>
          </div>

          <Alert variant="warning">
            <div className="text-xs font-mono break-all">
              {tr("consent.checksum", lang)}: {prompt.package_checksum}
            </div>
          </Alert>

          <div className="space-y-2">
            <div className="text-xs font-semibold">{tr("consent.permissions", lang)}</div>
            <div className="divide-y divide-[var(--border)] rounded-md border border-[var(--border)]">
              {prompt.permissions.map((p) => (
                <div key={p.permission} className="flex items-start justify-between gap-3 p-3 text-xs">
                  <div>
                    <div className="font-mono font-medium">{p.permission}</div>
                    <div className="mt-0.5 text-[var(--text-muted)]">
                      {lang === "hi" ? p.description_hi : p.description_en}
                    </div>
                  </div>
                  <Badge
                    variant={
                      p.risk_level === "high"
                        ? "danger"
                        : p.risk_level === "medium"
                        ? "warning"
                        : "info"
                    }
                  >
                    {tr(`risk.${p.risk_level}`, lang)}
                  </Badge>
                </div>
              ))}
            </div>
          </div>

          {prompt.steps.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-semibold">{tr("consent.steps", lang)}</div>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {prompt.steps.map((s, idx) => (
                  <div
                    key={`${s.step_type}-${idx}`}
                    className="rounded-md border border-[var(--border)] bg-[var(--bg)] px-2.5 py-2 text-xs"
                  >
                    <span className="font-medium">
                      {idx + 1}. {s.name}
                    </span>
                    <div className="font-mono text-[11px] text-[var(--text-muted)]">{s.step_type}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border)] pt-4">
            <Button variant="outline" disabled={busy} onClick={() => onDecision(false)}>
              {tr("consent.decline", lang)}
            </Button>
            <Button disabled={busy} onClick={() => onDecision(true)}>
              <ShieldCheck className="h-4 w-4" />
              {tr("consent.accept", lang)}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
