"""Workflow Loader: manifest parsing, validation, and version compatibility checking."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from worklet import __version__ as WORKLET_VERSION
from worklet.engine.guard import SecurityGuard
from worklet.models.schemas import WorkflowManifest


class WorkflowLoadError(ValueError):
    """Raised when a workflow manifest is invalid, incompatible, or unsafe."""


def _parse_semver(ver: str) -> tuple[int, int, int]:
    parts = ver.strip().lstrip("v").split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise WorkflowLoadError(f"Invalid semantic version: '{ver}'")
    return int(parts[0]), int(parts[1]), int(parts[2])


def check_worklet_compatibility(required_expr: str) -> tuple[bool, str]:
    """Check if current Worklet engine version satisfies required_worklet_version."""
    expr = (required_expr or ">=0.1.0").strip()
    m = re.match(r"^(>=|==|<=|>|<)?\s*(\d+\.\d+\.\d+)$", expr)
    if not m:
        return False, f"Invalid version constraint '{expr}'"
    op = m.group(1) or ">="
    req = _parse_semver(m.group(2))
    cur = _parse_semver(WORKLET_VERSION)

    ok = (
        (op == ">=" and cur >= req)
        or (op == ">" and cur > req)
        or (op == "==" and cur == req)
        or (op == "<=" and cur <= req)
        or (op == "<" and cur < req)
    )
    if not ok:
        return False, f"Requires Worklet {expr}, current version is {WORKLET_VERSION}"
    return True, f"Compatible with Worklet {WORKLET_VERSION}"


class WorkflowLoader:
    """Loads and validates workflow manifests from dicts or package directories."""

    @staticmethod
    def validate_manifest_dict(raw: dict[str, Any]) -> WorkflowManifest:
        guard_res = SecurityGuard.inspect_manifest_dict(raw)
        if not guard_res.safe:
            raise WorkflowLoadError("; ".join(guard_res.errors))

        manifest = WorkflowManifest.model_validate(raw)
        if manifest.schema_version not in {"1.0", "1.1"}:
            raise WorkflowLoadError(
                f"Unsupported manifest schema_version '{manifest.schema_version}'"
            )

        compat_ok, compat_msg = check_worklet_compatibility(
            manifest.required_worklet_version
        )
        if not compat_ok:
            raise WorkflowLoadError(compat_msg)

        return manifest

    @staticmethod
    def load_from_directory(package_dir: Path) -> WorkflowManifest:
        manifest_path = package_dir / "workflow.json"
        if not manifest_path.exists():
            raise WorkflowLoadError(f"Missing workflow.json in {package_dir}")
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))

        # Load prompt file if referenced and not inline
        prompt_file = package_dir / "prompts" / "classify.txt"
        if not raw.get("prompt_template") and prompt_file.exists():
            raw["prompt_template"] = prompt_file.read_text(encoding="utf-8")

        return WorkflowLoader.validate_manifest_dict(raw)
