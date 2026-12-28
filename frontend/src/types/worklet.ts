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
  model_provider_used: string;
  model_name_used: string;
  used_fallback: boolean;
  fallback_reason: string | null;
  scan_summary: {
    workspace_name?: string;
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
  execution_report: {
    completed?: number;
    skipped?: number;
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
  provider: "ollama" | "gemini" | "groq" | "fallback";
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
  timeout_seconds: number;
  allow_fallback: boolean;
  fallback_ready: boolean;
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
