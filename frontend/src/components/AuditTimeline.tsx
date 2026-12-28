import { CheckCircle2, Info, ShieldAlert, SkipForward } from "lucide-react";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import { tr, type Lang } from "@/lib/i18n";
import { formatDateTime } from "@/lib/utils";
import type { AuditEventItem } from "@/types/worklet";

interface Props {
  events: AuditEventItem[];
  lang: Lang;
  blockedCount?: number;
}

export function AuditTimeline({ events, lang, blockedCount = 0 }: Props) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{tr("audit.title", lang)}</CardTitle>
        <div className="flex items-center gap-2 text-xs">
          <Badge>{events.length}</Badge>
          {blockedCount > 0 && (
            <Badge variant="danger">
              {blockedCount} {tr("status.blocked", lang)}
            </Badge>
          )}
        </div>
      </CardHeader>
      <CardContent className="p-0">
        {events.length === 0 ? (
          <div className="p-5 text-sm text-[var(--text-muted)]">{tr("audit.empty", lang)}</div>
        ) : (
          <div className="divide-y divide-[var(--border)]">
            {events.map((ev) => (
              <div
                key={ev.id}
                className={
                  ev.is_blocked
                    ? "flex items-start gap-3 bg-red-500/5 px-5 py-3 text-xs"
                    : "flex items-start gap-3 px-5 py-3 text-xs"
                }
              >
                <div className="mt-0.5 shrink-0">
                  {ev.is_blocked ? (
                    <ShieldAlert className="h-4 w-4 text-red-600 dark:text-red-400" />
                  ) : ev.status === "ok" ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                  ) : ev.status === "skipped" ? (
                    <SkipForward className="h-4 w-4 text-amber-600 dark:text-amber-400" />
                  ) : (
                    <Info className="h-4 w-4 text-[var(--text-muted)]" />
                  )}
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-[var(--text)]">
                      {lang === "hi" ? ev.message_hi : ev.message_en}
                    </span>
                    {ev.blocked_code && <Badge variant="danger">{ev.blocked_code}</Badge>}
                    <Badge
                      variant={
                        ev.risk_tier === "high"
                          ? "danger"
                          : ev.risk_tier === "medium"
                          ? "warning"
                          : "default"
                      }
                    >
                      {tr(`risk.${ev.risk_tier}`, lang)}
                    </Badge>
                  </div>
                  {ev.ai_reason && (
                    <div className="rounded border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-[11px] text-[var(--text-muted)]">
                      <span className="font-medium text-[var(--text)]">
                        {ev.reason_source === "ai"
                          ? tr("audit.ai_reason_label", lang)
                          : tr("audit.fallback_label", lang)}
                      </span>{" "}
                      {ev.ai_reason}
                    </div>
                  )}
                  <div className="font-mono text-[11px] text-[var(--text-muted)]">
                    {ev.step} · {ev.action} · {formatDateTime(ev.created_at)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
