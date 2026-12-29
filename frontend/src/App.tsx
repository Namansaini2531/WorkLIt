import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bell,
  Boxes,
  Cpu,
  History,
  LayoutDashboard,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Settings,
  ShieldCheck,
  Store,
  Sun,
  Wrench,
  X,
} from "lucide-react";
import { Badge, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { tr, type Lang } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { BuilderPage } from "@/pages/BuilderPage";
import { GalleryPage } from "@/pages/GalleryPage";
import { HistoryPage } from "@/pages/HistoryPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { RunWorkflowPage } from "@/pages/RunWorkflowPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TrustCenterPage } from "@/pages/TrustCenterPage";
import { WorkflowsPage } from "@/pages/WorkflowsPage";
import type {
  ExecutionRun,
  ModelStatus,
  OverviewData,
  ProfileSettings,
  Workflow,
  Workspace,
} from "@/types/worklet";

const PRIMARY_NAV_ITEMS = [
  { id: "overview", key: "nav.overview", icon: LayoutDashboard },
  { id: "workflows", key: "nav.workflows", icon: Boxes },
  { id: "gallery", key: "nav.gallery", icon: Store },
  { id: "builder", key: "nav.builder", icon: Wrench },
  { id: "run", key: "nav.run", icon: Play },
  { id: "history", key: "nav.history", icon: History },
  { id: "trust", key: "nav.trust", icon: ShieldCheck },
];

const SETTINGS_NAV_ITEM = { id: "settings", key: "nav.settings", icon: Settings };

const NAV_ITEMS = [...PRIMARY_NAV_ITEMS, SETTINGS_NAV_ITEM];

export default function App() {
  const [page, setPage] = useState<string>("overview");
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string | null>(null);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [lang, setLang] = useState<Lang>("en");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [runs, setRuns] = useState<ExecutionRun[]>([]);
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null);
  const [profile, setProfile] = useState<ProfileSettings | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const mainScrollRef = useRef<HTMLDivElement | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [ov, wfs, wss, rns, ms] = await Promise.all([
        api.getOverview(),
        api.listWorkflows(),
        api.listWorkspaces(),
        api.listRuns(),
        api.getModelStatus(),
      ]);
      setOverview(ov);
      setWorkflows(wfs);
      setWorkspaces(wss);
      setRuns(rns);
      setModelStatus(ms);
      setApiError(null);
    } catch (err: unknown) {
      setApiError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    refreshAll();
    api
      .getProfile()
      .then((p) => {
        setProfile(p);
        setTheme(p.theme || "dark");
        setLang(p.language === "hi" ? "hi" : "en");
      })
      .catch(() => {
        api
          .getSystemConfig()
          .then((cfg) => setTheme(cfg.theme || "dark"))
          .catch(() => {});
      });
  }, [refreshAll]);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, [theme]);

  const handleToggleTheme = (next: "dark" | "light") => {
    setTheme(next);
    api.updateProfile({ theme: next }).catch(() => {});
  };

  const handleToggleLang = (next: Lang) => {
    setLang(next);
    api.updateProfile({ language: next }).catch(() => {});
  };

  const navigate = (nextPage: string, workflowId?: string) => {
    setPage(nextPage);
    if (workflowId !== undefined) {
      setSelectedWorkflowId(workflowId);
    } else if (nextPage === "workflows") {
      setSelectedWorkflowId(null);
    }
    setMobileNavOpen(false);
    if (mainScrollRef.current && nextPage !== page) {
      mainScrollRef.current.scrollTop = 0;
    }
  };

  const activeNav = NAV_ITEMS.find((n) => n.id === page) || NAV_ITEMS[0];
  const pendingApprovals = runs.filter(
    (r) => r.status === "preview_ready" || r.status === "needs_input"
  ).length;

  return (
    <div className="flex h-screen supports-[height:100dvh]:h-dvh overflow-hidden bg-[var(--bg)] text-[var(--text)]">
      {/* Mobile Backdrop */}
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-20 bg-black/50 lg:hidden"
          onClick={() => setMobileNavOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-30 flex flex-col overflow-hidden border-r border-[var(--border)] bg-[var(--surface)] transition-[width,transform] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none lg:static lg:h-full lg:shrink-0 lg:translate-x-0",
          sidebarCollapsed ? "w-60 lg:w-16" : "w-60",
          mobileNavOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-[var(--border)] px-[18px]">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[var(--accent)] text-xs font-bold text-[var(--accent-foreground)]">
              W
            </div>
            <span
              className={cn(
                "overflow-hidden whitespace-nowrap text-[15px] font-semibold leading-none tracking-[-0.02em] transition-[opacity,max-width] duration-200 ease-out motion-reduce:transition-none",
                sidebarCollapsed ? "lg:max-w-0 lg:opacity-0" : "max-w-[140px] opacity-100"
              )}
            >
              Worklet
            </span>
          </div>
          <button
            className="shrink-0 cursor-pointer lg:hidden"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-hidden p-3">
          {PRIMARY_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = page === item.id;
            const label = tr(item.key, lang);
            return (
              <button
                key={item.id}
                onClick={() => navigate(item.id)}
                title={sidebarCollapsed ? label : undefined}
                aria-label={label}
                className={cn(
                  "flex w-full items-center rounded-md px-3 py-2 text-sm font-medium transition-colors cursor-pointer",
                  active
                    ? "bg-[var(--surface-muted)] text-[var(--text)]"
                    : "text-[var(--text-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--text)]"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span
                  className={cn(
                    "overflow-hidden whitespace-nowrap transition-[opacity,max-width,margin] duration-200 ease-out motion-reduce:transition-none",
                    sidebarCollapsed
                      ? "ml-2.5 lg:ml-0 lg:max-w-0 lg:opacity-0"
                      : "ml-2.5 max-w-[160px] opacity-100"
                  )}
                >
                  {label}
                </span>
              </button>
            );
          })}
        </nav>

        <div className="shrink-0 border-t border-[var(--border)] p-3">
          {(() => {
            const Icon = SETTINGS_NAV_ITEM.icon;
            const active = page === SETTINGS_NAV_ITEM.id;
            const label = tr(SETTINGS_NAV_ITEM.key, lang);
            return (
              <button
                onClick={() => navigate(SETTINGS_NAV_ITEM.id)}
                title={sidebarCollapsed ? label : undefined}
                aria-label={label}
                className={cn(
                  "flex w-full items-center rounded-md px-3 py-2 text-sm font-medium transition-colors cursor-pointer",
                  active
                    ? "bg-[var(--surface-muted)] text-[var(--text)]"
                    : "text-[var(--text-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--text)]"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span
                  className={cn(
                    "overflow-hidden whitespace-nowrap transition-[opacity,max-width,margin] duration-200 ease-out motion-reduce:transition-none",
                    sidebarCollapsed
                      ? "ml-2.5 lg:ml-0 lg:max-w-0 lg:opacity-0"
                      : "ml-2.5 max-w-[160px] opacity-100"
                  )}
                >
                  {label}
                </span>
              </button>
            );
          })()}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Bar */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--surface)] px-5">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden cursor-pointer"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <Button
              size="icon"
              variant="ghost"
              className="hidden lg:inline-flex"
              onClick={() => setSidebarCollapsed((c) => !c)}
              aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </Button>
            <span
              key={activeNav.key}
              className="animate-title-enter text-sm font-medium tracking-[-0.01em] text-[var(--text)]"
            >
              {tr(activeNav.key, lang)}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Language Toggle (EN / हिं) */}
            <Button
              size="sm"
              variant="outline"
              onClick={() => handleToggleLang(lang === "en" ? "hi" : "en")}
              title="Toggle English / Hindi"
            >
              {lang === "en" ? "EN / हिं" : "हिं / EN"}
            </Button>

            {/* Model Connection Status */}
            <button
              onClick={() => navigate("settings")}
              className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-xs cursor-pointer hover:bg-[var(--surface-muted)]"
            >
              <Cpu className="h-3.5 w-3.5" />
              <span className="font-mono">
                {modelStatus ? `${modelStatus.provider}:${modelStatus.model_name}` : "..."}
              </span>
              <Badge variant={modelStatus?.available ? "success" : "warning"}>
                {modelStatus?.available ? tr("status.online", lang) : tr("status.fallback", lang)}
              </Badge>
            </button>

            {/* Pending Approvals Indicator */}
            <button
              onClick={() => navigate("history")}
              className="relative inline-flex h-8 w-8 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--bg)] hover:bg-[var(--surface-muted)] cursor-pointer"
              title="Execution notifications"
            >
              <Bell className="h-4 w-4" />
              {pendingApprovals > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-[var(--accent)] text-[10px] font-bold text-[var(--accent-foreground)]">
                  {pendingApprovals}
                </span>
              )}
            </button>

            {/* Theme Toggle */}
            <Button
              size="icon"
              variant="outline"
              onClick={() => handleToggleTheme(theme === "dark" ? "light" : "dark")}
              title="Toggle light/dark theme"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
          </div>
        </header>

        <div ref={mainScrollRef} className="min-h-0 flex-1 overflow-y-auto">
          <main className="mx-auto w-full max-w-6xl p-6">
            {apiError && (
              <div className="mb-4 rounded-lg border border-red-600/30 bg-red-500/10 px-4 py-3 text-sm text-red-700 dark:border-red-400/30 dark:text-red-400">
                Backend connection error: {apiError}. Ensure FastAPI is running on port 8000.
              </div>
            )}

            <div key={page} className="animate-page-enter">
              {page === "overview" && (
                <OverviewPage overview={overview} workflows={workflows} onNavigate={navigate} />
              )}
              {page === "workflows" && (
                <WorkflowsPage
                  workflows={workflows}
                  selectedWorkflowId={selectedWorkflowId}
                  lang={lang}
                  onSelectWorkflow={setSelectedWorkflowId}
                  onRefresh={refreshAll}
                  onNavigate={navigate}
                />
              )}
              {page === "gallery" && <GalleryPage lang={lang} onRefresh={refreshAll} />}
              {page === "builder" && <BuilderPage onCreated={refreshAll} onNavigate={navigate} />}
              {page === "run" && (
                <RunWorkflowPage
                  workflows={workflows}
                  workspaces={workspaces}
                  initialWorkflowId={selectedWorkflowId}
                  lang={lang}
                  onRefreshAll={refreshAll}
                />
              )}
              {page === "history" && (
                <HistoryPage
                  runs={runs}
                  workflows={workflows}
                  workspaces={workspaces}
                  onRefresh={refreshAll}
                />
              )}
              {page === "trust" && (
                <TrustCenterPage workflows={workflows} initialWorkflowId={selectedWorkflowId} />
              )}
              {page === "settings" && (
                <SettingsPage
                  modelStatus={modelStatus}
                  profile={profile}
                  workspaces={workspaces}
                  theme={theme}
                  lang={lang}
                  onToggleTheme={handleToggleTheme}
                  onToggleLang={handleToggleLang}
                  onRefreshAll={refreshAll}
                />
              )}
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
