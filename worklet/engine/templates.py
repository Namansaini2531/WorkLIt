"""Built-in workflow templates and database seeding."""

from __future__ import annotations

from sqlalchemy.orm import Session

from worklet.engine.loader import WorkflowLoader
from worklet.models.db_models import (
    ApplicationSettings,
    ModelConfiguration,
    Workflow,
    WorkflowPermission,
    WorkflowVersion,
)
from worklet.models.schemas import (
    WorkflowCreateRequest,
    WorkflowInputSchema,
    WorkflowManifest,
    WorkflowModelRequirements,
    WorkflowStepDef,
    WorkflowValidationRules,
)

PERMISSION_DESCRIPTIONS = {
    "read_files": "Read filenames, metadata, and extracted document text inside the approved workspace.",
    "create_folders": "Create subject or category subfolders inside the approved workspace.",
    "move_files": "Move workspace files into organized subfolders (with automatic backup before move).",
    "write_files": "Create new documentation or summary files inside the approved workspace.",
    "delete_files": "Delete files permanently (disabled by default in Worklet MVP security policy).",
}


def get_study_organizer_manifest(
    *,
    slug: str = "study-organizer",
    name: str = "Study Folder Organizer",
    version: str = "1.0.0",
    description: str = (
        "Scans a messy study folder (PDF, DOCX, TXT, and images), extracts safe text excerpts, "
        "classifies documents by subject via local AI or deterministic rules, previews every move, "
        "and records a reversible undo journal."
    ),
    author: str = "Worklet Core Team",
) -> dict:
    manifest = WorkflowManifest(
        schema_version="1.0",
        id=slug,
        name=name,
        version=version,
        description=description,
        author=author,
        category="Education & Study",
        template_type="study_organizer",
        required_worklet_version=">=0.1.0",
        permissions=["read_files", "create_folders", "move_files"],
        supported_step_types=[
            "scan_directory",
            "extract_documents",
            "classify_documents",
            "generate_plan",
            "validate_plan",
            "await_approval",
            "execute_operations",
            "record_undo_journal",
            "generate_report",
        ],
        steps=[
            WorkflowStepDef(
                step_type="scan_directory",
                name="Scan Study Folder",
                description="Inspect top-level files inside the approved workspace without moving anything.",
            ),
            WorkflowStepDef(
                step_type="extract_documents",
                name="Extract Text & Metadata",
                description="Extract bounded text from PDF, DOCX, TXT and metadata from image files.",
            ),
            WorkflowStepDef(
                step_type="classify_documents",
                name="Classify Subjects",
                description="Use configured AI model (or deterministic fallback) to assign subject categories.",
            ),
            WorkflowStepDef(
                step_type="validate_plan",
                name="Validate Plan & Collisions",
                description="Verify sandbox boundaries, permissions, source existence, and filename collisions.",
            ),
            WorkflowStepDef(
                step_type="await_approval",
                name="User Preview & Approval",
                description="Present every proposed move for explicit user approval before modifying files.",
            ),
            WorkflowStepDef(
                step_type="execute_operations",
                name="Execute & Journal",
                description="Back up originals, move approved files, and record reversible undo journal entries.",
            ),
        ],
        input_schema=WorkflowInputSchema(
            supported_extensions=[".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".webp"],
            max_file_size_mb=25,
            max_files=500,
            recursive=False,
        ),
        model_requirements=WorkflowModelRequirements(
            preferred_provider="ollama",
            recommended_model="llama3.2:3b",
            requires_structured_json=True,
            supports_deterministic_fallback=True,
        ),
        validation_rules=WorkflowValidationRules(
            require_user_approval=True,
            prevent_overwrite=True,
            allow_delete=False,
            restrict_to_workspace=True,
            max_category_depth=2,
        ),
        prompt_template=(
            "Classify each academic or study file into a concise subject folder such as Database, "
            "Computer Networks, Operating Systems, Machine Learning, Algorithms & Data Structures, "
            "Software Engineering, Mathematics, or Images & Diagrams."
        ),
        categories=[
            "Database",
            "Computer Networks",
            "Operating Systems",
            "Machine Learning",
            "Algorithms & Data Structures",
            "Software Engineering",
            "Mathematics",
            "Images & Diagrams",
        ],
        test_definitions=[
            "path_traversal_test",
            "unauthorized_directory_access_test",
            "malicious_manifest_test",
            "suspicious_document_instruction_test",
            "invalid_ai_json_test",
            "unexpected_operation_test",
            "duplicate_filename_test",
            "permission_escalation_test",
            "undo_verification_test",
        ],
    )
    return manifest.model_dump()


def get_project_analyzer_manifest(
    *,
    slug: str = "project-analyzer",
    name: str = "Developer Project Analyzer",
    version: str = "1.0.0",
    description: str = (
        "Safely inspects a local software repository without executing scripts or installing packages, "
        "identifies languages and components, generates a project summary and suggested README, "
        "and writes documentation only after explicit preview approval."
    ),
    author: str = "Worklet Core Team",
) -> dict:
    manifest = WorkflowManifest(
        schema_version="1.0",
        id=slug,
        name=name,
        version=version,
        description=description,
        author=author,
        category="Developer Tools",
        template_type="project_analyzer",
        required_worklet_version=">=0.1.0",
        permissions=["read_files", "write_files"],
        supported_step_types=[
            "scan_directory",
            "extract_documents",
            "analyze_project",
            "generate_plan",
            "validate_plan",
            "await_approval",
            "execute_operations",
            "record_undo_journal",
            "generate_report",
        ],
        steps=[
            WorkflowStepDef(
                step_type="scan_directory",
                name="Scan Project Tree",
                description="Recursively inspect project files while ignoring .git, node_modules, and .venv.",
            ),
            WorkflowStepDef(
                step_type="analyze_project",
                name="Analyze Structure & Languages",
                description="Summarize architecture, languages, and generate README draft without executing code.",
            ),
            WorkflowStepDef(
                step_type="validate_plan",
                name="Validate Write Targets",
                description="Verify destination README path is inside workspace and prevents silent overwrites.",
            ),
            WorkflowStepDef(
                step_type="await_approval",
                name="Preview Suggested README",
                description="Display generated README content for explicit approval prior to writing.",
            ),
            WorkflowStepDef(
                step_type="execute_operations",
                name="Write & Journal README",
                description="Write approved documentation file and record rollback metadata.",
            ),
        ],
        input_schema=WorkflowInputSchema(
            supported_extensions=[
                ".py",
                ".ts",
                ".tsx",
                ".js",
                ".jsx",
                ".json",
                ".toml",
                ".md",
                ".txt",
                ".yaml",
                ".yml",
                ".html",
                ".css",
                ".sql",
            ],
            max_file_size_mb=10,
            max_files=500,
            recursive=True,
        ),
        model_requirements=WorkflowModelRequirements(
            preferred_provider="ollama",
            recommended_model="llama3.2:3b",
            requires_structured_json=True,
            supports_deterministic_fallback=True,
        ),
        validation_rules=WorkflowValidationRules(
            require_user_approval=True,
            prevent_overwrite=True,
            allow_delete=False,
            restrict_to_workspace=True,
            max_category_depth=2,
        ),
        prompt_template=(
            "Inspect the project directory structure and key source files, then produce a clear "
            "technical summary and a clean Markdown README.md draft."
        ),
        categories=["Documentation"],
        test_definitions=[
            "path_traversal_test",
            "unauthorized_directory_access_test",
            "malicious_manifest_test",
            "suspicious_document_instruction_test",
            "invalid_ai_json_test",
            "unexpected_operation_test",
            "duplicate_filename_test",
            "permission_escalation_test",
            "undo_verification_test",
        ],
    )
    return manifest.model_dump()


def get_template_catalog() -> list[dict]:
    return [
        {
            "template_type": "study_organizer",
            "name": "Study Folder Organizer",
            "description": "Classify and organize PDFs, DOCX, TXT, and images into subject folders with preview and undo.",
            "default_manifest": get_study_organizer_manifest(),
        },
        {
            "template_type": "project_analyzer",
            "name": "Developer Project Analyzer",
            "description": "Static repository inspection that previews and writes a structured README safely.",
            "default_manifest": get_project_analyzer_manifest(),
        },
    ]


def build_manifest_from_create_request(req: WorkflowCreateRequest) -> dict:
    base = (
        get_project_analyzer_manifest(
            slug=req.slug,
            name=req.name,
            version=req.version,
            description=req.description,
            author=req.author,
        )
        if req.template_type == "project_analyzer"
        else get_study_organizer_manifest(
            slug=req.slug,
            name=req.name,
            version=req.version,
            description=req.description,
            author=req.author,
        )
    )
    base["category"] = req.category
    base["permissions"] = req.permissions
    base["input_schema"] = req.input_schema.model_dump()
    base["validation_rules"] = req.validation_rules.model_dump()
    if req.prompt_template.strip():
        base["prompt_template"] = req.prompt_template.strip()
    if req.categories:
        base["categories"] = req.categories
    WorkflowLoader.validate_manifest_dict(base)
    return base


def upsert_workflow_from_manifest(
    db: Session,
    manifest_dict: dict,
    *,
    is_builtin: bool = False,
    is_quarantined: bool = False,
    quarantine_reason: str | None = None,
    source_path: str | None = None,
) -> Workflow:
    slug = manifest_dict["id"]
    existing = db.query(Workflow).filter(Workflow.slug == slug).first()

    if existing is None:
        wf = Workflow(
            slug=slug,
            name=manifest_dict["name"],
            description=manifest_dict["description"],
            category=manifest_dict.get("category", "Productivity"),
            author=manifest_dict.get("author", "Worklet"),
            template_type=manifest_dict.get("template_type", "study_organizer"),
            current_version=manifest_dict["version"],
            is_builtin=is_builtin,
            is_quarantined=is_quarantined,
            quarantine_reason=quarantine_reason,
            manifest_json=manifest_dict,
            source_path=source_path,
        )
        db.add(wf)
        db.flush()
    else:
        wf = existing
        wf.name = manifest_dict["name"]
        wf.description = manifest_dict["description"]
        wf.category = manifest_dict.get("category", wf.category)
        wf.author = manifest_dict.get("author", wf.author)
        wf.template_type = manifest_dict.get("template_type", wf.template_type)
        wf.current_version = manifest_dict["version"]
        wf.is_quarantined = is_quarantined
        wf.quarantine_reason = quarantine_reason
        wf.manifest_json = manifest_dict
        if source_path:
            wf.source_path = source_path
        db.query(WorkflowPermission).filter(WorkflowPermission.workflow_id == wf.id).delete()

    for perm in manifest_dict.get("permissions", []):
        db.add(
            WorkflowPermission(
                workflow_id=wf.id,
                permission=perm,
                granted=True,
                description=PERMISSION_DESCRIPTIONS.get(perm, perm),
            )
        )

    # Record version snapshot if not already recorded
    ver_exists = (
        db.query(WorkflowVersion)
        .filter(
            WorkflowVersion.workflow_id == wf.id,
            WorkflowVersion.version == manifest_dict["version"],
        )
        .first()
    )
    if ver_exists is None:
        db.add(
            WorkflowVersion(
                workflow_id=wf.id,
                version=manifest_dict["version"],
                manifest_json=manifest_dict,
                changelog="Imported / saved workflow version",
            )
        )

    db.flush()
    return wf


def seed_defaults(db: Session) -> None:
    """Seed built-in workflows, default model config, and application settings."""
    if db.get(ModelConfiguration, 1) is None:
        db.add(ModelConfiguration(id=1))
    if db.get(ApplicationSettings, 1) is None:
        db.add(ApplicationSettings(id=1))

    for manifest_dict in (
        get_study_organizer_manifest(),
        get_project_analyzer_manifest(),
    ):
        existing = db.query(Workflow).filter(Workflow.slug == manifest_dict["id"]).first()
        if existing is None:
            upsert_workflow_from_manifest(db, manifest_dict, is_builtin=True)

    db.commit()
