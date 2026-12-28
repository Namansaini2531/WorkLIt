import React, { useEffect, useState } from "react";
import { CheckCircle2, Package, Save } from "lucide-react";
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
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import type { WorkflowTemplate } from "@/types/worklet";

interface Props {
  onCreated: () => Promise<void>;
  onNavigate: (page: string, workflowId?: string) => void;
}

const ALL_PERMS = ["read_files", "create_folders", "move_files", "write_files"];

export function BuilderPage({ onCreated, onNavigate }: Props) {
  const [templates, setTemplates] = useState<WorkflowTemplate[]>([]);
  const [templateType, setTemplateType] = useState("study_organizer");
  const [name, setName] = useState("Semester Notes Organizer");
  const [slug, setSlug] = useState("semester-notes-organizer");
  const [version, setVersion] = useState("1.0.0");
  const [category, setCategory] = useState("Education & Study");
  const [author, setAuthor] = useState("Student Club");
  const [description, setDescription] = useState(
    "Organizes semester PDFs, DOCX lecture slides, and TXT notes into subject folders with preview and undo."
  );
  const [permissions, setPermissions] = useState<string[]>([
    "read_files",
    "create_folders",
    "move_files",
  ]);
  const [extensions, setExtensions] = useState(".pdf, .docx, .txt, .png, .jpg");
  const [categories, setCategories] = useState(
    "Database, Computer Networks, Operating Systems, Machine Learning, Mathematics"
  );
  const [promptTemplate, setPromptTemplate] = useState(
    "Classify each study document into a single subject folder based on title and extracted content."
  );
  const [saving, setSaving] = useState(false);
  const [savedWorkflowId, setSavedWorkflowId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "danger"; text: string } | null>(null);

  useEffect(() => {
    api.listTemplates().then(setTemplates).catch(() => {});
  }, []);

  const applyTemplate = (tType: string) => {
    setTemplateType(tType);
    const tpl = templates.find((t) => t.template_type === tType);
    if (!tpl) return;
    const m = tpl.default_manifest;
    setPermissions(m.permissions);
    setExtensions(m.input_schema.supported_extensions.join(", "));
    setCategories(m.categories.join(", "));
    setPromptTemplate(m.prompt_template);
    setCategory(m.category);
  };

  const togglePerm = (perm: string) => {
    setPermissions((prev) =>
      prev.includes(perm) ? prev.filter((p) => p !== perm) : [...prev, perm]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const wf = await api.createWorkflow({
        slug: slug.trim(),
        name: name.trim(),
        description: description.trim(),
        version: version.trim(),
        category: category.trim(),
        author: author.trim(),
        template_type: templateType,
        permissions,
        prompt_template: promptTemplate.trim(),
        categories: categories
          .split(",")
          .map((c) => c.trim())
          .filter(Boolean),
        input_schema: {
          supported_extensions: extensions
            .split(",")
            .map((x) => x.trim())
            .filter(Boolean),
          max_file_size_mb: 25,
          max_files: 500,
          recursive: templateType === "project_analyzer",
        },
        validation_rules: {
          require_user_approval: true,
          prevent_overwrite: true,
          allow_delete: false,
          restrict_to_workspace: true,
          max_category_depth: 2,
        },
      });
      setSavedWorkflowId(wf.id);
      setFeedback({
        type: "success",
        text: `Validated and saved '${wf.name}' (${wf.slug} v${wf.current_version}). Ready to run, test, or export.`,
      });
      await onCreated();
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    } finally {
      setSaving(false);
    }
  };

  const handleExportSaved = async () => {
    if (!savedWorkflowId) return;
    try {
      const pkg = await api.exportPackage(savedWorkflowId);
      setFeedback({
        type: "success",
        text: `Exported portable package ${pkg.slug}-${pkg.version}.zip (SHA-256: ${pkg.sha256_checksum})`,
      });
    } catch (err: unknown) {
      setFeedback({ type: "danger", text: (err as Error).message });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Workflow Builder</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Build reusable, schema-validated workflows from safe templates without arbitrary code execution.
        </p>
      </div>

      {feedback && (
        <Alert variant={feedback.type}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{feedback.text}</span>
            {savedWorkflowId && (
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" onClick={handleExportSaved}>
                  <Package className="h-3.5 w-3.5" />
                  Export ZIP
                </Button>
                <Button size="sm" onClick={() => onNavigate("run", savedWorkflowId)}>
                  Run Workflow
                </Button>
              </div>
            )}
          </div>
        </Alert>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Workflow Definition</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium">Template</label>
                <Select value={templateType} onChange={(e) => applyTemplate(e.target.value)}>
                  <option value="study_organizer">Study Folder Organizer</option>
                  <option value="project_analyzer">Developer Project Analyzer</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Version (semver)</label>
                <Input value={version} onChange={(e) => setVersion(e.target.value)} required />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium">Workflow Name</label>
                <Input
                  value={name}
                  onChange={(e) => {
                    setName(e.target.value);
                    setSlug(
                      e.target.value
                        .toLowerCase()
                        .replace(/[^a-z0-9]+/g, "-")
                        .replace(/^-|-$/g, "")
                    );
                  }}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Unique Identifier (Slug)</label>
                <Input className="font-mono" value={slug} onChange={(e) => setSlug(e.target.value)} required />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium">Category</label>
                <Input value={category} onChange={(e) => setCategory(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Author</label>
                <Input value={author} onChange={(e) => setAuthor(e.target.value)} />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium">Description</label>
              <Textarea value={description} onChange={(e) => setDescription(e.target.value)} required />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium">AI Prompt Guidance</label>
              <Textarea value={promptTemplate} onChange={(e) => setPromptTemplate(e.target.value)} />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium">Supported Extensions</label>
                <Input className="font-mono text-xs" value={extensions} onChange={(e) => setExtensions(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Target Categories</label>
                <Input value={categories} onChange={(e) => setCategories(e.target.value)} />
              </div>
            </div>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Permissions & Safety Rules</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {ALL_PERMS.map((perm) => (
                <label
                  key={perm}
                  className="flex cursor-pointer items-center justify-between rounded-md border border-[var(--border)] px-3 py-2 text-xs"
                >
                  <span className="font-mono">{perm}</span>
                  <input
                    type="checkbox"
                    checked={permissions.includes(perm)}
                    onChange={() => togglePerm(perm)}
                    className="h-4 w-4 accent-[var(--accent)]"
                  />
                </label>
              ))}
              <div className="flex items-center justify-between rounded-md border border-[var(--border)] bg-[var(--surface-muted)] px-3 py-2 text-xs opacity-70">
                <span className="font-mono">delete_files</span>
                <Badge variant="danger">Locked Off</Badge>
              </div>

              <div className="space-y-1.5 border-t border-[var(--border)] pt-3 text-xs text-[var(--text-muted)]">
                <div className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                  Require explicit preview approval
                </div>
                <div className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                  Prevent silent overwrites
                </div>
                <div className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                  Strict workspace sandbox isolation
                </div>
              </div>

              <Button type="submit" className="w-full" disabled={saving}>
                <Save className="h-4 w-4" />
                {saving ? "Validating & Saving..." : "Validate & Save Workflow"}
              </Button>
            </CardContent>
          </Card>
        </div>
      </form>
    </div>
  );
}
