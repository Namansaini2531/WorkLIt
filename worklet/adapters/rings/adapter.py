"""Placeholder RingsAdapter interface.

Rings has no publicly documented workflow format at the time of this MVP.
Do NOT invent Rings schemas, APIs, or claim Rings compatibility.
"""

from __future__ import annotations

from typing import Any

from worklet.models.schemas import WorkflowSpec


class RingsAdapter:
    """Internal adapter boundary for future Rings integration once official specs exist."""

    @staticmethod
    def import_from_rings(payload: Any) -> WorkflowSpec:
        raise NotImplementedError(
            "Rings format not documented yet. Cannot import from Rings until official documentation is released."
        )

    @staticmethod
    def export_to_rings(spec: WorkflowSpec) -> Any:
        raise NotImplementedError(
            "Rings format not documented yet. Cannot export to Rings until official documentation is released."
        )
