"""SQLAlchemy ORM models for Worklet."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from worklet.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class RegisteredWorkspace(Base):
    """Explicitly approved workspace directory that Worklet may access."""

    __tablename__ = "registered_workspaces"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Workflow(Base):
    """A reusable AI-assisted workflow definition."""

    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="Productivity")
    author: Mapped[str] = mapped_column(String(120), default="Worklet")
    template_type: Mapped[str] = mapped_column(String(80), default="study_organizer")
    current_version: Mapped[str] = mapped_column(String(40), default="1.0.0")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_quarantined: Mapped[bool] = mapped_column(Boolean, default=False)
    quarantine_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    manifest_json: Mapped[dict] = mapped_column(JSON, default=dict)
    source_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    needs_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    permissions_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    versions: Mapped[list["WorkflowVersion"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    permissions: Mapped[list["WorkflowPermission"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    packages: Mapped[list["WorkflowPackage"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    runs: Mapped[list["ExecutionRun"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    trust_tests: Mapped[list["TrustTest"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )


class WorkflowVersion(Base):
    """Immutable snapshot of a workflow version."""

    __tablename__ = "workflow_versions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    manifest_json: Mapped[dict] = mapped_column(JSON, default=dict)
    changelog: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workflow: Mapped["Workflow"] = relationship(back_populates="versions")


class WorkflowPermission(Base):
    """Declared permission entry for a workflow."""

    __tablename__ = "workflow_permissions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission: Mapped[str] = mapped_column(String(64), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(String(255), default="")

    workflow: Mapped["Workflow"] = relationship(back_populates="permissions")


class WorkflowPackage(Base):
    """Packaged portable ZIP archive record and integrity metadata."""

    __tablename__ = "workflow_packages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    package_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), default="local_export")
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    package_format: Mapped[str] = mapped_column(String(20), default="worklet")
    permissions_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pending_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    quarantined: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workflow: Mapped["Workflow"] = relationship(back_populates="packages")


class ExecutionRun(Base):
    """A single workflow scan, preview, approval, execution, and optional undo lifecycle."""

    __tablename__ = "execution_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("registered_workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(40), default="scanned", index=True
    )  # scanned, needs_input, preview_ready, approved, rejected, executing, completed, failed, undone
    is_dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(8), default="en")
    model_provider_used: Mapped[str] = mapped_column(String(64), default="fallback")
    model_name_used: Mapped[str] = mapped_column(String(120), default="deterministic-rules")
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    fallback_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    scan_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    plan_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    risk_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    needs_input_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    context_report_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    chain_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    blocked_events_count: Mapped[int] = mapped_column(Integer, default=0)
    execution_report: Mapped[dict] = mapped_column(JSON, default=dict)
    security_warnings: Mapped[list] = mapped_column(JSON, default=list)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    workflow: Mapped["Workflow"] = relationship(back_populates="runs")
    workspace: Mapped["RegisteredWorkspace"] = relationship()
    steps: Mapped[list["ExecutionStep"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    operations: Mapped[list["ExecutionOperation"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    undo_entries: Mapped[list["UndoJournal"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ExecutionStep(Base):
    """Individual step result within an execution run."""

    __tablename__ = "execution_steps"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_order: Mapped[int] = mapped_column(Integer, default=1)
    step_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["ExecutionRun"] = relationship(back_populates="steps")


class ExecutionOperation(Base):
    """A single proposed or executed filesystem operation in a run plan."""

    __tablename__ = "execution_operations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    op_type: Mapped[str] = mapped_column(String(40), nullable=False)  # move, copy, rename, create_folder, write_file, create_zip, open_external, delete
    risk_tier: Mapped[str] = mapped_column(String(16), default="medium")  # low, medium, high
    approved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    high_risk_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_undoable: Mapped[bool] = mapped_column(Boolean, default=True)
    version_flag: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_relpath: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    destination_relpath: Mapped[str] = mapped_column(String(1024), nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="Uncategorized")
    reason: Mapped[str] = mapped_column(Text, default="")
    permission_status: Mapped[str] = mapped_column(String(40), default="allowed")
    validation_status: Mapped[str] = mapped_column(String(40), default="valid")
    validation_message: Mapped[str] = mapped_column(Text, default="")
    execution_status: Mapped[str] = mapped_column(
        String(40), default="pending"
    )  # pending, completed, skipped, failed, rolled_back
    file_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    collision_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped["ExecutionRun"] = relationship(back_populates="operations")


class UndoJournal(Base):
    """Reversible execution journal entry recording every completed file modification."""

    __tablename__ = "undo_journals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    operation_id: Mapped[str] = mapped_column(
        ForeignKey("execution_operations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    op_type: Mapped[str] = mapped_column(String(40), nullable=False)
    original_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    destination_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    backup_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    modified_by_user_warning: Mapped[bool] = mapped_column(Boolean, default=False)
    created_folders: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(
        String(40), default="recorded"
    )  # recorded, undone, undo_failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["ExecutionRun"] = relationship(back_populates="undo_entries")


class TrustTest(Base):
    """Executed security, undo, model, and integrity test result for a workflow."""

    __tablename__ = "trust_tests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    suite_run_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    category: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # attack, undo, permission, model, integrity
    test_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # passed, failed, skipped
    details: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workflow: Mapped["Workflow"] = relationship(back_populates="trust_tests")


class ModelConfiguration(Base):
    """Active AI provider configuration (never stores secret API keys)."""

    __tablename__ = "model_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(40), default="ollama")
    model_name: Mapped[str] = mapped_column(String(120), default="llama3.2:3b")
    ollama_base_url: Mapped[str] = mapped_column(
        String(255), default="http://127.0.0.1:11434"
    )
    gemini_model: Mapped[str] = mapped_column(String(120), default="gemini-2.5-flash")
    groq_model: Mapped[str] = mapped_column(String(120), default="llama-3.3-70b-versatile")
    openai_compat_base_url: Mapped[str] = mapped_column(
        String(255), default="https://api.groq.com/openai/v1"
    )
    openai_compat_model: Mapped[str] = mapped_column(
        String(120), default="llama-3.3-70b-versatile"
    )
    openai_compat_api_key_env: Mapped[str] = mapped_column(
        String(64), default="GROQ_API_KEY"
    )
    timeout_seconds: Mapped[float] = mapped_column(Float, default=20.0)
    allow_fallback: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ApplicationSettings(Base):
    """General application safety and UI preferences."""

    __tablename__ = "application_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    default_workspace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    allow_delete: Mapped[bool] = mapped_column(Boolean, default=False)
    max_file_size_mb: Mapped[int] = mapped_column(Integer, default=25)
    max_extract_chars: Mapped[int] = mapped_column(Integer, default=6000)
    max_files_per_scan: Mapped[int] = mapped_column(Integer, default=500)
    theme: Mapped[str] = mapped_column(String(20), default="dark")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SchemaMeta(Base):
    """Database schema version marker."""

    __tablename__ = "schema_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ProfileSettings(Base):
    """Per-profile preferences and language settings."""

    __tablename__ = "profile_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    profile_name: Mapped[str] = mapped_column(String(80), default="default")
    language: Mapped[str] = mapped_column(String(8), default="en")  # en, hi
    allow_delete_to_trash: Mapped[bool] = mapped_column(Boolean, default=False)
    theme: Mapped[str] = mapped_column(String(20), default="dark")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ConsentRecord(Base):
    """Explicit user consent keyed by workflow id, version, package checksum, and permissions hash."""

    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workflow_slug: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    package_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    permissions_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    permissions_json: Mapped[list] = mapped_column(JSON, default=list)
    source: Mapped[str] = mapped_column(String(40), default="ui")  # ui, cli, flag
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    """Structured, plain-language bilingual audit & blocked-action log entry."""

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    chain_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    step: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # info, ok, skipped, blocked, error
    risk_tier: Mapped[str] = mapped_column(String(16), default="low")
    event_key: Mapped[str] = mapped_column(String(100), nullable=False)
    params_json: Mapped[dict] = mapped_column(JSON, default=dict)
    blocked_code: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    message_en: Mapped[str] = mapped_column(Text, default="")
    message_hi: Mapped[str] = mapped_column(Text, default="")
    ai_reason_escaped: Mapped[str] = mapped_column(Text, default="")
    reason_source: Mapped[str] = mapped_column(String(32), default="deterministic")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContextReport(Base):
    """Read-only snapshot of detected Windows folders, layout, and installed apps."""

    __tablename__ = "context_reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    workspace_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    layout_type: Mapped[str] = mapped_column(String(40), default="flat")  # flat, by-subject, nested
    known_folders_json: Mapped[dict] = mapped_column(JSON, default=dict)
    candidate_workspaces_json: Mapped[list] = mapped_column(JSON, default=list)
    installed_apps_json: Mapped[dict] = mapped_column(JSON, default=dict)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WorkflowChain(Base):
    """Ordered multi-workflow chain definition with explicit output-to-input mappings."""

    __tablename__ = "workflow_chains"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    stages_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChainRun(Base):
    """Execution tracking for a chained workflow sequence (reverse undo supported)."""

    __tablename__ = "chain_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    chain_id: Mapped[str] = mapped_column(
        ForeignKey("workflow_chains.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("registered_workspaces.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40), default="running"
    )  # running, awaiting_stage_approval, completed, failed, undone
    current_stage: Mapped[int] = mapped_column(Integer, default=0)
    stage_run_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    outputs_json: Mapped[dict] = mapped_column(JSON, default=dict)
    inputs_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
