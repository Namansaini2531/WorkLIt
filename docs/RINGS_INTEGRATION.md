# Rings Integration Readiness

> **Status: Boundary Only — Not Implemented**
>
> Rings has no publicly documented workflow package format at this stage. Worklet does **not** claim Rings compatibility and does **not** invent Rings APIs or schemas.

---

## Internal Boundary

- Neutral workflow specification: `worklet.models.schemas.WorkflowSpec` (alias of `WorkflowManifest`).
- Adapter stub: [`worklet/adapters/rings/adapter.py`](../worklet/adapters/rings/adapter.py) (`RingsAdapter.import_from_rings` and `RingsAdapter.export_to_rings`), both raising `NotImplementedError("Rings format not documented yet.")`.

---

## Questions to Answer Once Rings Access Is Available

1. **Import / Export Format**
   - Is a Rings workflow a JSON/YAML manifest, a ZIP bundle, or a declarative graph?
   - How are workflow IDs, semantic versions, compatibility constraints, and cryptographic checksums represented?
2. **Permission Model**
   - Does Rings distinguish `read_files`, `create_folders`, `copy_files`, `move_files`, `write_files`, `open_external`, and `delete_files`?
   - How does Rings record user consent and trigger re-consent when permissions expand?
3. **Approval Hooks**
   - Does Rings support dry-run preview payloads and per-action approvals grouped by risk tier (`low`, `medium`, `high`)?
   - How should `NEEDS_INPUT` prompts (e.g., missing required assignment file) be surfaced?
4. **Audit & Log Format**
   - Does Rings accept structured audit events (`step`, `action`, `status`, `risk_tier`, `blocked_code`) with localized templates (`en` / `hi`)?
   - How are blocked actions (`PATH_OUTSIDE_WORKSPACE`, `INJECTION_SUSPECTED`, etc.) displayed?
5. **App Control & Capability APIs**
   - How does Rings enumerate installed Windows apps and user folders (including OneDrive redirection)?
   - Does Rings provide mediated app actions (e.g., opening `.eml` drafts or DOCX→PDF conversion) without raw shell execution?

---

## Planned Concept Mapping

| Worklet Concept | Target Rings Role (To Be Mapped After Spec Release) |
|---|---|
| `WorkflowSpec` | Workflow manifest / definition |
| `ContextReport` | Environment & capability discovery hook |
| `ConsentRecord` | Permission prompt & versioned consent state |
| `ExecutionOperation` (risk-tiered) | Previewable, approvable step/action item |
| `AuditEvent` + `BlockedAction` | Plain-language localized execution log |
| `UndoJournal` (SHA-256 verified) | Compensating / rollback hook |
| `.worklet` package (`checksums.json`, `cases.json`) | Packaged workflow artifact |
