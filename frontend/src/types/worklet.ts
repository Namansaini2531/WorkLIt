export interface WorkflowPermission {
  id: string;
  permission: string;
  granted: boolean;
  description: string;
}

export interface Workflow {
  id: string;
  slug: string;
  name: string;
  description: string;
  category: string;
  author: string;
  template_type: string;
  current_version: string;
  is_builtin: boolean;
  is_quarantined: boolean;
  quarantine_reason: string | null;
  manifest_json: {
    id: string;
    name: string;
    version: string;
    description: string;
    author: string;
    category: string;
    template_type: string;
    required_worklet_version: string;
    permissions: string[];
    supported_step_types: string[];
    steps: { step_type: string; name: string; description: string }[];
    input_schema: {
      supported_extensions: string[];
      max_file_size_mb: number;
      max_files: number;
      recursive: boolean;
    };
    model_requirements: {
      preferred_provider: string;
      recommended_model: string;
      requires_structured_json: boolean;
      supports_deterministic_fallback: boolean;
    };
    validation_rules: {
      require_user_approval: boolean;
      prevent_overwrite: boolean;
      allow_delete: boolean;
      restrict_to_workspace: boolean;
      max_category_depth: number;
    };
    prompt_template: string;
    categories: string[];
    test_definitions: string[];
  };
  created_at: string;
  updated_at: string;
  needs_consent?: boolean;
  permissions_hash?: string | null;
  permissions: WorkflowPermission[];
}

export interface WorkflowDetail extends Workflow {
  versions: { id: string; version: string; changelog: string; created_at: string }[];
  packages: {
    id: string;
    version: string;
    sha256_checksum: string;
    source_type: string;
    verified: boolean;
    quarantined: boolean;
    created_at: string;
  }[];
  recent_runs: {
    id: string;
    status: string;
    model_provider_used: string;
    used_fallback: boolean;
    created_at: string;
  }[];
}

export interface WorkflowTemplate {
  template_type: string;
  name: string;
  description: string;
  default_manifest: Workflow["manifest_json"];
}

export interface Workspace {
  id: string;
  name: string;
  path: string;
  is_demo: boolean;
  created_at: string;
}

export interface ExecutionOperation {
  id: string;
  op_type: string;
  risk_tier: "low" | "medium" | "high";
  approved: boolean | null;
  high_risk_confirmed: boolean;
  is_undoable: boolean;
  version_flag: string | null;
  file_sha256: string | null;
  source_relpath: string | null;
  destination_relpath: string;
  category: string;
  reason: string;
  permission_status: string;
  validation_status: string;
  validation_message: string;
  execution_status: string;
  file_content?: string | null;
  collision_resolved: boolean;
}

export interface ExecutionStep {
  id: string;
  step_order: number;
  step_type: string;
  status: string;
  details: Record<string, unknown>;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface UndoEntry {
  id: string;
  operation_id: string;
  op_type: string;
  original_path: string | null;
  destination_path: string;
  backup_path: string | null;
  status: string;
  error_message: string | null;
  created_at: string;
  undone_at: string | null;
}

export interface ExecutionRun {
  id: string;
  workflow_id: string;
  workspace_id: string;
  status: string;
  is_dry_run: boolean;
  language: "en" | "hi";
  model_provider_used: string;
  model_name_used: string;
  used_fallback: boolean;
  fallback_reason: string | null;
  scan_summary: {
    workspace_name?: string;
    layout_type?: string;
    total_scanned?: number;
    skipped_count?: number;
    directory_tree?: string[];
    files?: {
      filename: string;
      relpath: string;
      extension: string;
      size_bytes: number;
      kind: string;
      excerpt: string;
      security_flags: string[];
      extraction_error: string | null;
    }[];
  };
  plan_summary: Record<string, unknown>;
  risk_summary: { low?: number; medium?: number; high?: number; blocked?: number };
  needs_input_json: {
    status: string;
    missing_items: {
      item: string;
      extensions: string[];
      question: string;
      options: string[];
    }[];
    matched_items: Record<string, { filename: string; relpath: string; confidence: number }>;
    available_files: string[];
  } | null;
  context_report_id: string | null;
  chain_run_id: string | null;
  blocked_events_count: number;
  execution_report: {
    completed?: number;
    skipped?: number;
    blocked?: number;
    failed?: number;
    backups_created?: number;
    errors?: string[];
    reversible?: boolean;
  };
  security_warnings: string[];
  error_message: string | null;
  created_at: string;
  approved_at: string | null;
  completed_at: string | null;
  undone_at: string | null;
  operations: ExecutionOperation[];
  steps: ExecutionStep[];
  undo_entries: UndoEntry[];
}

export interface WorkflowPackage {
  id: string;
  workflow_id: string;
  slug: string;
  version: string;
  package_path: string;
  sha256_checksum: string;
  source_type: string;
  source_url: string | null;
  verified: boolean;
  quarantined: boolean;
  verification_notes: string;
  created_at: string;
}

export interface TrustTest {
  id: string;
  workflow_id: string;
  suite_run_id: string;
  category: string;
  test_name: string;
  status: "passed" | "failed" | "skipped";
  details: string;
  duration_ms: number;
  executed_at: string;
}

export interface TrustCard {
  workflow_id: string;
  workflow_name: string;
  workflow_slug: string;
  workflow_version: string;
  is_quarantined: boolean;
  quarantine_reason: string | null;
  last_tested_at: string | null;
  trust_score: number;
  trust_score_explanation: string;
  summary: { total: number; passed: number; failed: number; skipped: number };
  attack_tests: TrustTest[];
  undo_verification: {
    journaled: boolean;
    journal_entries_recorded: number;
    backup_data_exists: boolean;
    rollback_tested: boolean;
    rollback_test_status: string;
    workspace_restored: boolean;
    details: string;
  };
  permission_summary: {
    permission: string;
    enabled: boolean;
    description: string;
    policy_note: string;
  }[];
  model_check: {
    provider: string;
    model_name: string;
    available: boolean;
    message: string;
    structured_output_validation: boolean;
    fallback_status: string;
    golden_cases_status?: string;
    golden_cases_details?: string;
    golden_cases_at?: string | null;
  };
  package_integrity: {
    has_package: boolean;
    checksum: string | null;
    manifest_valid: boolean;
    version: string;
    verification_result: string;
    notes: string;
  };
}

export interface ModelStatus {
  provider: "ollama" | "gemini" | "groq" | "openai_compat" | "simulated_attacker" | "fallback";
  model_name: string;
  available: boolean;
  message: string;
  ollama_base_url: string;
  gemini_model: string;
  gemini_key_configured: boolean;
  gemini_key_masked: string | null;
  groq_model: string;
  groq_key_configured: boolean;
  groq_key_masked: string | null;
  openai_compat_base_url: string;
  openai_compat_model: string;
  openai_compat_api_key_env: string;
  timeout_seconds: number;
  allow_fallback: boolean;
  fallback_ready: boolean;
}

export interface ContextReportData {
  id?: string;
  workspace_path: string;
  layout_type: string;
  known_folders: Record<string, { path: string; exists: boolean; onedrive_redirected: boolean }>;
  candidate_workspaces?: { name: string; path: string }[];
  installed_apps: Record<string, { name: string; detected: boolean; path: string | null; source: string }>;
  summary: {
    layout_type?: string;
    folders_found?: number;
    apps_detected?: number;
    doc_conversion_available?: boolean;
    root_files?: number;
    total_files?: number;
  };
}

export interface AuditEventItem {
  id: string;
  run_id: string | null;
  chain_run_id: string | null;
  step: string;
  action: string;
  status: string;
  risk_tier: string;
  event_key: string;
  blocked_code: string | null;
  is_blocked: boolean;
  message: string;
  message_en: string;
  message_hi: string;
  ai_reason: string;
  reason_source: string;
  created_at: string;
}

export interface PermissionPromptPayload {
  package_id: string;
  workflow_id: string;
  workflow_slug: string;
  workflow_name: string;
  version: string;
  package_checksum: string;
  permissions_hash: string;
  needs_consent: boolean;
  permissions: {
    permission: string;
    risk_level: "low" | "medium" | "high";
    description_en: string;
    description_hi: string;
    description: string;
  }[];
  steps: { step_type: string; name: string; description: string }[];
}

export interface GalleryEntry {
  id: string;
  name: string;
  version: string;
  author: string;
  description: string;
  permission_summary: string[];
  risk_level: string;
  checksum: string;
  download_url: string;
  filename: string;
  platforms: string[];
  trust_summary: Record<string, unknown> | null;
}

export interface WorkflowChainItem {
  id: string;
  slug: string;
  name: string;
  description: string;
  stages: { order: number; workflow_slug: string; label: string }[];
}

export interface ProfileSettings {
  profile_name: string;
  data_dir: string;
  language: "en" | "hi";
  allow_delete_to_trash: boolean;
  theme: "dark" | "light";
}

export interface OverviewData {
  counts: {
    workflows: number;
    quarantined_workflows: number;
    workspaces: number;
    packages: number;
    total_runs: number;
    completed_runs: number;
    failed_runs: number;
    undone_runs: number;
    pending_approval_runs: number;
    recent_tests_passed: number;
    recent_tests_failed: number;
  };
  model_status: {
    provider: string;
    model_name: string;
    available: boolean;
    message: string;
  };
  recent_runs: {
    id: string;
    workflow_id: string;
    workflow_name: string;
    workspace_name: string;
    status: string;
    model_provider_used: string;
    used_fallback: boolean;
    created_at: string;
  }[];
  recent_trust_tests: {
    id: string;
    workflow_id: string;
    category: string;
    test_name: string;
    status: string;
    details: string;
    executed_at: string;
  }[];
}

export interface SystemConfig {
  version: string;
  environment: string;
  default_workspace_id: string | null;
  allow_delete: boolean;
  max_file_size_mb: number;
  max_extract_chars: number;
  max_files_per_scan: number;
  theme: "dark" | "light";
  gemini_key_configured: boolean;
  groq_key_configured: boolean;
}
