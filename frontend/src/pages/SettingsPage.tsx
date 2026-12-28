import React, { useEffect, useState } from "react";
import { CheckCircle2, Cpu, FolderLock, Save, SunMoon, Trash2 } from "lucide-react";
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
import type { ModelStatus, SystemConfig, Workspace } from "@/types/worklet";

interface Props {
  modelStatus: ModelStatus | null;
  workspaces: Workspace[];
  theme: "dark" | "light";
  onToggleTheme: (theme: "dark" | "light") => void;
  onRefreshAll: () => Promise<void>;
}

export function SettingsPage({
  modelStatus,
  workspaces,
  theme,
  onToggleTheme,
  onRefreshAll,
}: Props) {
  const [provider, setProvider] = useState<"ollama" | "gemini" | "fallback">("ollama");
  const [modelName, setModelName] = useState("llama3.2:3b");
  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [timeoutSec, setTimeoutSec] = useState(20);
  const [allowFallback, setAllowFallback] = useState(true);
  const [sysConfig, setSysConfig] = useState<SystemConfig | null>(null);

  const [wsName, setWsName] = useState("");
  const [wsPath, setWsPath] = useState("");
  const [testOutput, setTestOutput] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "danger"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (modelStatus) {
      setProvider(modelStatus.provider);
      setModelName(modelStatus.model_name);
      setOllamaUrl(modelStatus.ollama_base_url);
      setGeminiModel(modelStatus.gemini_model);
      setTimeoutSec(modelStatus.timeout_seconds);
      setAllowFallback(modelStatus.allow_fallback);
    }
    api.getSystemConfig().then(setSysConfig).catch(() => {});
  }, [modelStatus]);

  const handleSaveModel = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setFeedback(null);
    try {
      await api.updateModelConfig({
        provider,
        model_name: provider === "gemini" ? geminiModel : provider === "fallback" ? "deterministic-rules" : modelName,
        ollama_base_url: ollamaUrl,
        gemini_model: geminiModel,
        timeout_seconds: Number(timeoutSec),
        allow_fallback: allowFallback,
      });
      await onRefreshAll();
      setFeedback({ type: "success", text: "Saved AI provider configuration." });
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleTestModel = async () => {
    setBusy(true);
    setTestOutput(null);
    try {
      const res = await api.testModelAdapter();
      setTestOutput(JSON.stringify(res, null, 2));
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleAddWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setFeedback(null);
    try {
      await api.registerWorkspace(wsName, wsPath);
      setWsName("");
      setWsPath("");
      await onRefreshAll();
      setFeedback({ type: "success", text: "Registered workspace inside sandbox boundaries." });
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveWorkspace = async (id: string) => {
    setBusy(true);
    try {
      await api.unregisterWorkspace(id);
      await onRefreshAll();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Settings</h1>
          <p className="text-sm text-[var(--text-muted)]">
            Configure local Ollama or optional Gemini providers, registered workspaces, and safety limits.
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => onToggleTheme(theme === "dark" ? "light" : "dark")}
        >
          <SunMoon className="h-4 w-4" />
          Switch to {theme === "dark" ? "Light" : "Dark"} Theme
        </Button>
      </div>

      {feedback && <Alert variant={feedback.type}>{feedback.text}</Alert>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* AI Provider Settings */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Cpu className="h-4 w-4" />
              AI Model Configuration
            </CardTitle>
            <Badge variant={modelStatus?.available ? "success" : "warning"}>
              {modelStatus?.available ? "Connected" : "Fallback Active"}
            </Badge>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveModel} className="space-y-4">
              <div>
                <label className="mb-1 block text-xs font-medium">Active Provider</label>
                <Select
                  value={provider}
                  onChange={(e) => setProvider(e.target.value as "ollama" | "gemini" | "fallback")}
                >
                  <option value="ollama">Ollama (Local, Free & Offline)</option>
                  <option value="gemini">Google Gemini (Optional Cloud, requires GEMINI_API_KEY env)</option>
                  <option value="fallback">Deterministic Rules Only (Zero AI dependency)</option>
                </Select>
              </div>

              {provider === "ollama" && (
                <>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Ollama Base URL</label>
                    <Input className="font-mono text-xs" value={ollamaUrl} onChange={(e) => setOllamaUrl(e.target.value)} />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Ollama Model</label>
                    <Input className="font-mono text-xs" value={modelName} onChange={(e) => setModelName(e.target.value)} />
                  </div>
                </>
              )}

              {provider === "gemini" && (
                <>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Gemini Model</label>
                    <Input className="font-mono text-xs" value={geminiModel} onChange={(e) => setGeminiModel(e.target.value)} />
                  </div>
                  <div className="rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span>GEMINI_API_KEY (Environment Variable)</span>
                      <Badge variant={modelStatus?.gemini_key_configured ? "success" : "warning"}>
                        {modelStatus?.gemini_key_configured ? "Detected" : "Not Set"}
                      </Badge>
                    </div>
                    <p className="mt-1 text-[var(--text-muted)]">
                      For security, API keys are never stored in SQLite or exposed via API responses. Set{" "}
                      <code>GEMINI_API_KEY</code> in your <code>.env</code> file.
                    </p>
                  </div>
                </>
              )}

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="mb-1 block text-xs font-medium">Timeout (seconds)</label>
                  <Input
                    type="number"
                    min={2}
                    max={120}
                    value={timeoutSec}
                    onChange={(e) => setTimeoutSec(Number(e.target.value))}
                  />
                </div>
                <label className="flex cursor-pointer items-center gap-2 pt-5 text-xs">
                  <input
                    type="checkbox"
                    checked={allowFallback}
                    onChange={(e) => setAllowFallback(e.target.checked)}
                    className="h-4 w-4 accent-[var(--accent)]"
                  />
                  Enable deterministic fallback
                </label>
              </div>

              <div className="flex items-center gap-2">
                <Button type="submit" disabled={busy}>
                  <Save className="h-4 w-4" />
                  Save Model Settings
                </Button>
                <Button type="button" variant="outline" onClick={handleTestModel} disabled={busy}>
                  Test Structured Output
                </Button>
              </div>

              {testOutput && (
                <pre className="max-h-52 overflow-auto rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-[11px]">
                  {testOutput}
                </pre>
              )}
            </form>
          </CardContent>
        </Card>

        {/* Registered Workspaces & Security Policy */}
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <FolderLock className="h-4 w-4" />
                Approved Workspaces
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <form onSubmit={handleAddWorkspace} className="space-y-2.5">
                <Input
                  placeholder="Workspace label (e.g. Semester Notes)"
                  value={wsName}
                  onChange={(e) => setWsName(e.target.value)}
                  required
                />
                <div className="flex gap-2">
                  <Input
                    className="font-mono text-xs"
                    placeholder="Absolute directory path"
                    value={wsPath}
                    onChange={(e) => setWsPath(e.target.value)}
                    required
                  />
                  <Button type="submit" variant="outline" disabled={busy}>
                    Add
                  </Button>
                </div>
              </form>

              <div className="divide-y divide-[var(--border)] rounded-md border border-[var(--border)]">
                {workspaces.map((ws) => (
                  <div key={ws.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-xs">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 font-medium">
                        <span>{ws.name}</span>
                        {ws.is_demo && <Badge variant="info">Demo</Badge>}
                      </div>
                      <div className="truncate font-mono text-[11px] text-[var(--text-muted)]">{ws.path}</div>
                    </div>
                    {!ws.is_demo && (
                      <Button
                        size="icon"
                        variant="ghost"
                        onClick={() => handleRemoveWorkspace(ws.id)}
                        disabled={busy}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-red-600 dark:text-red-400" />
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Enforced Safety Limits</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Permanent File Deletion</span>
                <Badge variant="danger">Disabled (MVP Policy)</Badge>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Max File Size</span>
                <span className="font-mono">{sysConfig?.max_file_size_mb ?? 25} MB</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Max Files Per Scan</span>
                <span className="font-mono">{sysConfig?.max_files_per_scan ?? 500}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Max Extracted Text Per Doc</span>
                <span className="font-mono">{sysConfig?.max_extract_chars ?? 6000} chars</span>
              </div>
              <div className="flex items-center gap-1.5 border-t border-[var(--border)] pt-2 text-[var(--text-muted)]">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                Arbitrary code execution from imported packages is permanently disabled.
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
