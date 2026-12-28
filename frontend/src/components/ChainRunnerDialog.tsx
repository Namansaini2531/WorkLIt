import { useEffect, useState } from "react";
import { Check, Link2, Undo2, X } from "lucide-react";
import { Alert, Badge, Button, Card, CardContent, CardHeader, CardTitle, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { tr, type Lang } from "@/lib/i18n";
import type { ExecutionRun, WorkflowChainItem, Workspace } from "@/types/worklet";

interface Props {
  workspaces: Workspace[];
  lang: Lang;
  onClose: () => void;
  onRefresh: () => Promise<void>;
}

export function ChainRunnerDialog({ workspaces, lang, onClose, onRefresh }: Props) {
  const [chains, setChains] = useState<WorkflowChainItem[]>([]);
  const [chainId, setChainId] = useState("");
  const [workspaceId, setWorkspaceId] = useState(workspaces[0]?.id || "");
  const [chainRunId, setChainRunId] = useState<string | null>(null);
  const [chainStatus, setChainStatus] = useState<string>("");
  const [stageIndex, setStageIndex] = useState<number>(0);
  const [currentRun, setCurrentRun] = useState<ExecutionRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listChains().then((list) => {
      setChains(list);
      if (list[0]) setChainId(list[0].id);
    });
  }, []);

  const handleStart = async () => {
    if (!chainId || !workspaceId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.startChain(chainId, workspaceId, true, lang);
      setChainRunId(res.chain_run.id);
      setChainStatus(res.chain_run.status);
      setStageIndex(res.chain_run.current_stage);
      setCurrentRun(res.current_run);
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleAdvance = async (approve: boolean) => {
    if (!chainRunId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.advanceChain(chainRunId, approve, false, "", lang);
      setChainStatus(res.chain_run.status);
      setStageIndex(res.chain_run.current_stage);
      setCurrentRun(res.current_run);
      await onRefresh();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleUndoChain = async () => {
    if (!chainRunId) return;
    setBusy(true);
    setError(null);
    try {
      await api.undoChain(chainRunId);
      setChainStatus("undone");
      await onRefresh();
    } catch (err: unknown) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <Card className="w-full max-w-3xl max-h-[90vh] overflow-y-auto">
        <CardHeader>
          <div className="flex items-center gap-2">
            <Link2 className="h-4 w-4" />
            <CardTitle>{tr("chain.title", lang)}</CardTitle>
          </div>
          <Button size="icon" variant="ghost" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-xs text-[var(--text-muted)]">{tr("chain.stage_preview", lang)}</p>
          {error && <Alert variant="danger">{error}</Alert>}

          {!chainRunId ? (
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium">{tr("chain.title", lang)}</label>
                <Select value={chainId} onChange={(e) => setChainId(e.target.value)}>
                  {chains.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">{tr("settings.workspaces", lang)}</label>
                <Select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}>
                  {workspaces.map((ws) => (
                    <option key={ws.id} value={ws.id}>
                      {ws.name} — {ws.path}
                    </option>
                  ))}
                </Select>
              </div>
              <Button disabled={busy || !chainId || !workspaceId} onClick={handleStart}>
                {tr("action.run_chain", lang)}
              </Button>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center justify-between text-xs">
                <span className="font-mono">
                  ChainRun #{chainRunId} · Stage {stageIndex + 1}
                </span>
                <Badge variant={chainStatus === "completed" ? "success" : chainStatus === "undone" ? "info" : "warning"}>
                  {chainStatus}
                </Badge>
              </div>

              {currentRun && (
                <div className="rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs space-y-2">
                  <div className="font-medium">
                    Stage Run #{currentRun.id} ({currentRun.status}) — {currentRun.operations.length} ops
                  </div>
                  <div className="max-h-48 overflow-y-auto divide-y divide-[var(--border)]">
                    {currentRun.operations.map((op) => (
                      <div key={op.id} className="flex items-center justify-between py-1.5 font-mono">
                        <span className="truncate">
                          {op.op_type}: {op.source_relpath || "(new)"} → {op.destination_relpath}
                        </span>
                        <Badge>{op.risk_tier}</Badge>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-end gap-2">
                {chainStatus === "awaiting_stage_approval" && (
                  <>
                    <Button variant="outline" disabled={busy} onClick={() => handleAdvance(false)}>
                      {tr("action.reject_cancel", lang)}
                    </Button>
                    <Button disabled={busy} onClick={() => handleAdvance(true)}>
                      <Check className="h-4 w-4" />
                      {tr("action.approve_execute", lang)}
                    </Button>
                  </>
                )}
                {(chainStatus === "completed" || chainStatus === "awaiting_stage_approval") && (
                  <Button variant="outline" disabled={busy} onClick={handleUndoChain}>
                    <Undo2 className="h-4 w-4" />
                    {tr("chain.reverse_undo", lang)}
                  </Button>
                )}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
