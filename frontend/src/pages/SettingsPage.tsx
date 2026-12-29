import React, { useEffect, useState } from "react";
import { CheckCircle2, Cpu, Eye, EyeOff, FolderLock, KeyRound, Save, SunMoon, Trash2 } from "lucide-react";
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
import type { ModelStatus, ProfileSettings, SystemConfig, Workspace } from "@/types/worklet";

interface Props {
  modelStatus: ModelStatus | null;
  profile?: ProfileSettings | null;
  workspaces: Workspace[];
  theme: "dark" | "light";
  lang: Lang;
  onToggleTheme: (theme: "dark" | "light") => void;
  onToggleLang: (lang: Lang) => void;
  onRefreshAll: () => Promise<void>;
}

export function SettingsPage({
  modelStatus,
  profile: initialProfile = null,
  workspaces,
  theme,
  lang,
  onToggleTheme,
  onToggleLang,
  onRefreshAll,
}: Props) {
  const [provider, setProvider] = useState<"ollama" | "gemini" | "groq" | "openai_compat" | "simulated_attacker" | "fallback">(
    () => modelStatus?.provider ?? "ollama"
  );
  const [modelName, setModelName] = useState(() => modelStatus?.model_name ?? "llama3.2:3b");
  const [ollamaUrl, setOllamaUrl] = useState(() => modelStatus?.ollama_base_url ?? "http://127.0.0.1:11434");
  const [geminiModel, setGeminiModel] = useState(() => modelStatus?.gemini_model ?? "gemini-2.5-flash");
  const [groqModel, setGroqModel] = useState(() => modelStatus?.groq_model || "llama-3.3-70b-versatile");
  const [compatBaseUrl, setCompatBaseUrl] = useState(
    () => modelStatus?.openai_compat_base_url || "https://api.groq.com/openai/v1"
  );
  const [compatModel, setCompatModel] = useState(
    () => modelStatus?.openai_compat_model || "llama-3.3-70b-versatile"
  );
  const [compatKeyEnv, setCompatKeyEnv] = useState(
    () => modelStatus?.openai_compat_api_key_env || "GROQ_API_KEY"
  );
  const [profile, setProfile] = useState<ProfileSettings | null>(initialProfile);
  const [geminiKeyInput, setGeminiKeyInput] = useState("");
  const [groqKeyInput, setGroqKeyInput] = useState("");
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [showGroqKey, setShowGroqKey] = useState(false);
  const [timeoutSec, setTimeoutSec] = useState(() => modelStatus?.timeout_seconds ?? 20);
  const [allowFallback, setAllowFallback] = useState(() => modelStatus?.allow_fallback ?? true);
  const [sysConfig, setSysConfig] = useState<SystemConfig | null>(null);

  const [wsName, setWsName] = useState("");
  const [wsPath, setWsPath] = useState("");
  const [testOutput, setTestOutput] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "danger"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (initialProfile) setProfile(initialProfile);
  }, [initialProfile]);

  useEffect(() => {
    if (modelStatus) {
      setProvider(modelStatus.provider);
      setModelName(modelStatus.model_name);
      setOllamaUrl(modelStatus.ollama_base_url);
      setGeminiModel(modelStatus.gemini_model);
      setGroqModel(modelStatus.groq_model || "llama-3.3-70b-versatile");
      setCompatBaseUrl(modelStatus.openai_compat_base_url || "https://api.groq.com/openai/v1");
      setCompatModel(modelStatus.openai_compat_model || "llama-3.3-70b-versatile");
      setCompatKeyEnv(modelStatus.openai_compat_api_key_env || "GROQ_API_KEY");
      setTimeoutSec(modelStatus.timeout_seconds);
      setAllowFallback(modelStatus.allow_fallback);
    }
    api.getSystemConfig().then(setSysConfig).catch(() => {});
    if (!initialProfile) {
      api.getProfile().then(setProfile).catch(() => {});
    }
  }, [modelStatus, initialProfile]);

  const handleSaveModel = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setFeedback(null);
    try {
      await api.updateModelConfig({
        provider,
        model_name:
          provider === "gemini"
            ? geminiModel
            : provider === "groq"
            ? groqModel
            : provider === "openai_compat"
            ? compatModel
            : provider === "simulated_attacker"
            ? "simulated-attacker-demo"
            : provider === "fallback"
            ? "deterministic-rules"
            : modelName,
        ollama_base_url: ollamaUrl,
        gemini_model: geminiModel,
        groq_model: groqModel,
        openai_compat_base_url: compatBaseUrl,
        openai_compat_model: compatModel,
        openai_compat_api_key_env: compatKeyEnv,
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

  const handleSaveApiKey = async (target: "gemini" | "groq") => {
    const value = target === "gemini" ? geminiKeyInput.trim() : groqKeyInput.trim();
    if (!value) return;
    setBusy(true);
    setFeedback(null);
    try {
      await api.updateApiKeys(
        target === "gemini" ? { gemini_api_key: value } : { groq_api_key: value }
      );
      if (target === "gemini") setGeminiKeyInput("");
      else setGroqKeyInput("");
      await onRefreshAll();
      setFeedback({
        type: "success",
        text: `Saved ${target === "gemini" ? "GEMINI_API_KEY" : "GROQ_API_KEY"} to local .env.`,
      });
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const handleClearApiKey = async (target: "gemini" | "groq") => {
    setBusy(true);
    setFeedback(null);
    try {
      await api.deleteApiKey(target);
      await onRefreshAll();
      setFeedback({
        type: "success",
        text: `Cleared ${target === "gemini" ? "GEMINI_API_KEY" : "GROQ_API_KEY"}.`,
      });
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
        <h1 className="text-2xl font-semibold leading-tight tracking-[-0.025em]">
          {tr("nav.settings", lang)}
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={() => onToggleLang(lang === "en" ? "hi" : "en")}
          >
            {tr("settings.language", lang)}: {lang === "en" ? "English" : "हिंदी"}
          </Button>
          <Button
            variant="outline"
            onClick={() => onToggleTheme(theme === "dark" ? "light" : "dark")}
          >
            <SunMoon className="h-4 w-4" />
            Switch to {theme === "dark" ? "Light" : "Dark"} Theme
          </Button>
        </div>
      </div>

      {profile && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--border)] bg-[var(--surface)] px-4 py-2.5 text-xs">
          <span>
            <strong>{tr("settings.profile", lang)}:</strong>{" "}
            <span className="font-mono">{profile.profile_name}</span>
          </span>
          <span className="truncate font-mono text-[var(--text-muted)]">{profile.data_dir}</span>
        </div>
      )}

      {feedback && <Alert variant={feedback.type}>{feedback.text}</Alert>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* AI Provider Settings & API Keys */}
        <div className="space-y-6">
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
                    onChange={(e) =>
                      setProvider(
                        e.target.value as
                          | "ollama"
                          | "gemini"
                          | "groq"
                          | "openai_compat"
                          | "simulated_attacker"
                          | "fallback"
                      )
                    }
                  >
                    <option value="ollama">Ollama (Local, Free & Offline)</option>
                    <option value="gemini">Google Gemini (Optional Cloud, requires GEMINI_API_KEY)</option>
                    <option value="groq">Groq (Optional Cloud, requires GROQ_API_KEY)</option>
                    <option value="openai_compat">OpenAI-Compatible (OpenRouter / LM Studio / Groq)</option>
                    <option value="simulated_attacker">Simulated Attacker Model (Test Demo Only — Not Real AI)</option>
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
                  <div>
                    <label className="mb-1 block text-xs font-medium">Gemini Model</label>
                    <Input className="font-mono text-xs" value={geminiModel} onChange={(e) => setGeminiModel(e.target.value)} />
                  </div>
                )}

                {provider === "groq" && (
                  <div>
                    <label className="mb-1 block text-xs font-medium">Groq Model</label>
                    <Input className="font-mono text-xs" value={groqModel} onChange={(e) => setGroqModel(e.target.value)} />
                  </div>
                )}

                {provider === "openai_compat" && (
                  <div className="space-y-3">
                    <div>
                      <label className="mb-1 block text-xs font-medium">Base URL</label>
                      <Input className="font-mono text-xs" value={compatBaseUrl} onChange={(e) => setCompatBaseUrl(e.target.value)} />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium">Model Name</label>
                      <Input className="font-mono text-xs" value={compatModel} onChange={(e) => setCompatModel(e.target.value)} />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium">API Key Env Variable</label>
                      <Select value={compatKeyEnv} onChange={(e) => setCompatKeyEnv(e.target.value)}>
                        <option value="GROQ_API_KEY">GROQ_API_KEY</option>
                        <option value="OPENROUTER_API_KEY">OPENROUTER_API_KEY</option>
                        <option value="OPENAI_API_KEY">OPENAI_API_KEY</option>
                      </Select>
                    </div>
                  </div>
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

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <KeyRound className="h-4 w-4" />
                Cloud API Keys
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Gemini API Key */}
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <label className="font-medium">
                    Gemini API Key <span className="font-mono text-[var(--text-muted)]">(GEMINI_API_KEY)</span>
                  </label>
                  <Badge variant={modelStatus?.gemini_key_configured ? "success" : "warning"}>
                    {modelStatus?.gemini_key_configured
                      ? `Configured ${modelStatus.gemini_key_masked || ""}`.trim()
                      : "Not Set"}
                  </Badge>
                </div>
                <div className="flex gap-2">
                  <div className="relative flex-1">
                    <Input
                      type={showGeminiKey ? "text" : "password"}
                      className="pr-9 font-mono text-xs"
                      placeholder="Enter Gemini API key (AIza...)"
                      autoComplete="off"
                      value={geminiKeyInput}
                      onChange={(e) => setGeminiKeyInput(e.target.value)}
                    />
                    <button
                      type="button"
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer"
                      onClick={() => setShowGeminiKey((v) => !v)}
                      aria-label={showGeminiKey ? "Hide Gemini API key" : "Show Gemini API key"}
                    >
                      {showGeminiKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy || !geminiKeyInput.trim()}
                    onClick={() => handleSaveApiKey("gemini")}
                  >
                    Save
                  </Button>
                  {modelStatus?.gemini_key_configured && (
                    <Button
                      type="button"
                      variant="destructive"
                      size="icon"
                      disabled={busy}
                      title="Clear Gemini API key"
                      aria-label="Clear Gemini API key"
                      onClick={() => handleClearApiKey("gemini")}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              </div>

              {/* Groq API Key */}
              <div className="space-y-2 border-t border-[var(--border)] pt-4">
                <div className="flex items-center justify-between text-xs">
                  <label className="font-medium">
                    Groq API Key <span className="font-mono text-[var(--text-muted)]">(GROQ_API_KEY)</span>
                  </label>
                  <Badge variant={modelStatus?.groq_key_configured ? "success" : "warning"}>
                    {modelStatus?.groq_key_configured
                      ? `Configured ${modelStatus.groq_key_masked || ""}`.trim()
                      : "Not Set"}
                  </Badge>
                </div>
                <div className="flex gap-2">
                  <div className="relative flex-1">
                    <Input
                      type={showGroqKey ? "text" : "password"}
                      className="pr-9 font-mono text-xs"
                      placeholder="Enter Groq API key (gsk_...)"
                      autoComplete="off"
                      value={groqKeyInput}
                      onChange={(e) => setGroqKeyInput(e.target.value)}
                    />
                    <button
                      type="button"
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer"
                      onClick={() => setShowGroqKey((v) => !v)}
                      aria-label={showGroqKey ? "Hide Groq API key" : "Show Groq API key"}
                    >
                      {showGroqKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy || !groqKeyInput.trim()}
                    onClick={() => handleSaveApiKey("groq")}
                  >
                    Save
                  </Button>
                  {modelStatus?.groq_key_configured && (
                    <Button
                      type="button"
                      variant="destructive"
                      size="icon"
                      disabled={busy}
                      title="Clear Groq API key"
                      aria-label="Clear Groq API key"
                      onClick={() => handleClearApiKey("groq")}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              </div>

              <p className="border-t border-[var(--border)] pt-3 text-xs leading-relaxed text-[var(--text-muted)]">
                Keys are stored in your local gitignored <code>.env</code> file and active process environment — never in SQLite and never returned in full by the API.
              </p>
            </CardContent>
          </Card>
        </div>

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
