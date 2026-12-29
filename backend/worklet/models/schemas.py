"""Pydantic schemas for workflow manifests, AI output, and FastAPI endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_PERMISSIONS = {
    "read_files",
    "create_folders",
    "move_files",
    "copy_files",
    "write_files",
    "open_external",
    "delete_files",
}

ALLOWED_STEP_TYPES = {
    "detect_context",
    "scan_directory",
    "find_candidates",
    "check_completeness",
    "extract_documents",
    "classify_documents",
    "analyze_project",
    "generate_plan",
    "validate_plan",
    "await_approval",
    "create_bundle",
    "create_email_draft",
    "open_draft",
    "execute_operations",
    "record_undo_journal",
    "generate_report",
}

ALLOWED_TEMPLATE_TYPES = {
    "assignment_submission",
    "study_organizer",
    "project_analyzer",
}

ALLOWED_OP_TYPES = {
    "move",
    "copy",
    "rename",
    "create_folder",
    "write_file",
    "create_zip",
    "open_external",
    "delete",
}

RISK_TIER_BY_OP: dict[str, str] = {
    "read": "low",
    "create_folder": "low",
    "copy": "medium",
    "move": "medium",
    "rename": "medium",
    "write_file": "medium",
    "create_zip": "medium",
    "open_external": "high",
    "delete": "high",
}


# ---------------------------------------------------------------------------
# Manifest & Builder Schemas
# ---------------------------------------------------------------------------


class WorkflowStepDef(BaseModel):
    step_type: str
    name: str
    description: str = ""
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("step_type")
    @classmethod
    def check_step_type(cls, v: str) -> str:
        if v not in ALLOWED_STEP_TYPES:
            raise ValueError(f"Unsupported step type: '{v}'. Allowed: {sorted(ALLOWED_STEP_TYPES)}")
        return v


class WorkflowInputSchema(BaseModel):
    supported_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".webp"]
    )
    max_file_size_mb: int = Field(default=25, ge=1, le=200)
    max_files: int = Field(default=500, ge=1, le=5000)
    recursive: bool = False


class WorkflowModelRequirements(BaseModel):
    preferred_provider: str = "ollama"
    recommended_model: str = "llama3.2:3b"
    requires_structured_json: bool = True
    supports_deterministic_fallback: bool = True


class WorkflowValidationRules(BaseModel):
    require_user_approval: bool = True
    prevent_overwrite: bool = True
    allow_delete: bool = False
    restrict_to_workspace: bool = True
    max_category_depth: int = Field(default=2, ge=1, le=4)


class WorkflowManifest(BaseModel):
    """Portable, validated workflow manifest schema (stored in workflow.json)."""

    schema_version: str = "1.0"
    id: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=2, max_length=200)
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(..., min_length=4, max_length=2000)
    author: str = Field(default="Worklet", min_length=1, max_length=120)
    category: str = Field(default="Productivity", min_length=2, max_length=100)
    template_type: str = Field(default="study_organizer")
    required_worklet_version: str = Field(default=">=0.1.0")
    permissions: list[str] = Field(default_factory=list)
    supported_step_types: list[str] = Field(default_factory=list)
    steps: list[WorkflowStepDef] = Field(default_factory=list)
    input_schema: WorkflowInputSchema = Field(default_factory=WorkflowInputSchema)
    model_requirements: WorkflowModelRequirements = Field(
        default_factory=WorkflowModelRequirements
    )
    validation_rules: WorkflowValidationRules = Field(default_factory=WorkflowValidationRules)
    prompt_template: str = ""
    categories: list[str] = Field(default_factory=list)
    test_definitions: list[str] = Field(default_factory=list)

    @field_validator("template_type")
    @classmethod
    def check_template(cls, v: str) -> str:
        if v not in ALLOWED_TEMPLATE_TYPES:
            raise ValueError(f"Unsupported template_type: '{v}'")
        return v

    @field_validator("permissions")
    @classmethod
    def check_permissions(cls, perms: list[str]) -> list[str]:
        for p in perms:
            if p not in ALLOWED_PERMISSIONS:
                raise ValueError(f"Unsupported permission '{p}'")
        return perms

    @field_validator("supported_step_types")
    @classmethod
    def check_supported_steps(cls, step_types: list[str]) -> list[str]:
        for st in step_types:
            if st not in ALLOWED_STEP_TYPES:
                raise ValueError(f"Unsupported step type '{st}'")
        return step_types


# ---------------------------------------------------------------------------
# AI Structured Output Schemas (Strict validation)
# ---------------------------------------------------------------------------


class AIClassifiedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(..., min_length=1, max_length=260)
    category: str = Field(..., min_length=1, max_length=80)
    reason: str = Field(default="Classified by content", max_length=500)


class AIClassificationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[AIClassifiedFile]


class AIProjectSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_name: str = Field(..., min_length=1, max_length=150)
    summary: str = Field(..., min_length=5, max_length=3000)
    primary_languages: list[str] = Field(default_factory=list)
    key_components: list[str] = Field(default_factory=list)
    suggested_readme: str = Field(..., min_length=10, max_length=15000)


class AICandidateMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_item: str = Field(..., min_length=1, max_length=120)
    candidate_filename: str = Field(..., min_length=1, max_length=260)
    confidence: float = Field(..., ge=0.0, le=1.0)
    reason: str = Field(default="Candidate matched", max_length=500)


class AICandidateRankingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidates: list[AICandidateMatch]


# Neutral internal specification alias (for future Rings adapter mapping — no Rings format assumed)
WorkflowSpec = WorkflowManifest


# ---------------------------------------------------------------------------
# API Request / Response Schemas
# ---------------------------------------------------------------------------


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    path: str = Field(..., min_length=1, max_length=1024)


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    path: str
    is_demo: bool
    created_at: datetime


class WorkflowCreateRequest(BaseModel):
    slug: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=2, max_length=200)
    description: str = Field(..., min_length=4, max_length=2000)
    version: str = Field(default="1.0.0", pattern=r"^\d+\.\d+\.\d+$")
    category: str = Field(default="Productivity")
    author: str = Field(default="Worklet User")
    template_type: str = Field(default="study_organizer")
    permissions: list[str] = Field(default_factory=lambda: ["read_files", "create_folders", "move_files"])
    prompt_template: str = ""
    categories: list[str] = Field(default_factory=list)
    input_schema: WorkflowInputSchema = Field(default_factory=WorkflowInputSchema)
    validation_rules: WorkflowValidationRules = Field(default_factory=WorkflowValidationRules)


class WorkflowUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    version: str | None = Field(default=None, pattern=r"^\d+\.\d+\.\d+$")
    category: str | None = None
    permissions: list[str] | None = None
    prompt_template: str | None = None
    categories: list[str] | None = None
    input_schema: WorkflowInputSchema | None = None
    validation_rules: WorkflowValidationRules | None = None


class WorkflowPermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    permission: str
    granted: bool
    description: str


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    description: str
    category: str
    author: str
    template_type: str
    current_version: str
    is_builtin: bool
    is_quarantined: bool
    quarantine_reason: str | None
    manifest_json: dict[str, Any]
    needs_consent: bool = False
    permissions_hash: str | None = None
    created_at: datetime
    updated_at: datetime
    permissions: list[WorkflowPermissionOut] = Field(default_factory=list)


class RunScanRequest(BaseModel):
    workflow_id: str
    workspace_id: str


class RunPreviewRequest(BaseModel):
    workflow_id: str
    workspace_id: str
    run_id: str | None = None
    use_ai: bool = True
    dry_run: bool = False
    lang: Literal["en", "hi"] = "en"
    inputs: dict[str, Any] = Field(default_factory=dict)
    provider_override: str | None = None


class RunApproveItem(BaseModel):
    operation_id: str
    approved: bool
    high_risk_confirmed: bool = False


class RunApproveRequest(BaseModel):
    items: list[RunApproveItem] | None = None
    confirm_high_risk: bool = False
    confirmation_text: str = ""
    lang: Literal["en", "hi"] = "en"


class RunNeedsInputResolution(BaseModel):
    action: Literal["locate", "skip", "stop"]
    missing_item: str
    located_relpath: str | None = None
    lang: Literal["en", "hi"] = "en"


class ExecutionOperationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    op_type: str
    risk_tier: str = "medium"
    approved: bool | None = None
    high_risk_confirmed: bool = False
    is_undoable: bool = True
    version_flag: str | None = None
    file_sha256: str | None = None
    source_relpath: str | None
    destination_relpath: str
    category: str
    reason: str
    permission_status: str
    validation_status: str
    validation_message: str
    execution_status: str
    file_content: str | None = None
    collision_resolved: bool


class ExecutionStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    step_order: int
    step_type: str
    status: str
    details: dict[str, Any]
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


class UndoJournalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    operation_id: str
    op_type: str
    original_path: str | None
    destination_path: str
    backup_path: str | None
    status: str
    error_message: str | None
    created_at: datetime
    undone_at: datetime | None


class ExecutionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    workspace_id: str
    status: str
    is_dry_run: bool = False
    language: str = "en"
    model_provider_used: str
    model_name_used: str
    used_fallback: bool
    fallback_reason: str | None
    scan_summary: dict[str, Any]
    plan_summary: dict[str, Any]
    risk_summary: dict[str, Any] = Field(default_factory=dict)
    needs_input_json: dict[str, Any] | None = None
    context_report_id: str | None = None
    chain_run_id: str | None = None
    blocked_events_count: int = 0
    execution_report: dict[str, Any]
    security_warnings: list[Any]
    error_message: str | None
    created_at: datetime
    approved_at: datetime | None
    completed_at: datetime | None
    undone_at: datetime | None
    operations: list[ExecutionOperationOut] = Field(default_factory=list)
    steps: list[ExecutionStepOut] = Field(default_factory=list)
    undo_entries: list[UndoJournalOut] = Field(default_factory=list)


class PackageExportRequest(BaseModel):
    workflow_id: str


class PackageImportGitHubRequest(BaseModel):
    repo_url: str = Field(..., min_length=10, max_length=500)


class PackageVerifyRequest(BaseModel):
    package_id: str | None = None
    expected_checksum: str | None = None


class WorkflowPackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    slug: str
    version: str
    package_path: str
    sha256_checksum: str
    source_type: str
    source_url: str | None
    package_format: str = "worklet"
    permissions_hash: str | None = None
    pending_consent: bool = False
    verified: bool
    quarantined: bool
    verification_notes: str
    created_at: datetime


class TrustTestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    suite_run_id: str
    category: str
    test_name: str
    status: str
    details: str
    duration_ms: float
    executed_at: datetime


class TrustCardResponse(BaseModel):
    workflow_id: str
    workflow_name: str
    workflow_slug: str
    workflow_version: str
    is_quarantined: bool
    quarantine_reason: str | None
    last_tested_at: datetime | None
    trust_score: float
    trust_score_explanation: str
    summary: dict[str, int]
    attack_tests: list[TrustTestOut]
    undo_verification: dict[str, Any]
    permission_summary: list[dict[str, Any]]
    model_check: dict[str, Any]
    package_integrity: dict[str, Any]


class ConsentRequest(BaseModel):
    accept: bool
    source: Literal["ui", "cli", "flag"] = "ui"


class ContextDetectRequest(BaseModel):
    workspace_id: str | None = None
    workspace_path: str | None = None


class ChainCreateRequest(BaseModel):
    slug: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=2, max_length=200)
    description: str = ""
    stages: list[dict[str, Any]]


class ChainRunRequest(BaseModel):
    workspace_id: str
    use_ai: bool = True
    lang: Literal["en", "hi"] = "en"
    inputs: dict[str, Any] = Field(default_factory=dict)


class ModelConfigUpdate(BaseModel):
    provider: Literal["ollama", "gemini", "groq", "openai_compat", "simulated_attacker", "fallback"]
    model_name: str = Field(..., min_length=1, max_length=120)
    ollama_base_url: str = Field(default="http://127.0.0.1:11434", max_length=255)
    gemini_model: str = Field(default="gemini-2.5-flash", max_length=120)
    groq_model: str = Field(default="llama-3.3-70b-versatile", max_length=120)
    openai_compat_base_url: str = Field(
        default="https://api.groq.com/openai/v1", max_length=255
    )
    openai_compat_model: str = Field(
        default="llama-3.3-70b-versatile", max_length=120
    )
    openai_compat_api_key_env: str = Field(default="GROQ_API_KEY", max_length=64)
    timeout_seconds: float = Field(default=20.0, ge=2.0, le=120.0)
    allow_fallback: bool = True


class ApiKeysUpdate(BaseModel):
    gemini_api_key: str | None = Field(default=None, max_length=512)
    groq_api_key: str | None = Field(default=None, max_length=512)
    openrouter_api_key: str | None = Field(default=None, max_length=512)


class ProfileSettingsUpdate(BaseModel):
    language: Literal["en", "hi"] | None = None
    theme: Literal["dark", "light"] | None = None
    allow_delete_to_trash: bool | None = None


class ApplicationSettingsUpdate(BaseModel):
    default_workspace_id: str | None = None
    max_file_size_mb: int | None = Field(default=None, ge=1, le=200)
    max_extract_chars: int | None = Field(default=None, ge=500, le=50000)
    max_files_per_scan: int | None = Field(default=None, ge=10, le=5000)
    theme: Literal["dark", "light"] | None = None
