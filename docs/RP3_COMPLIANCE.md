# Worklet v2 — Official RP-3 Statement Compliance Matrix

> Last updated from automated test execution in this workspace. Incomplete items are marked honestly.

| Requirement | Implementation | Verification / Evidence | Status |
|---|---|---|---|
| Real multi-step task across files/folders/apps on Windows PC | `assignment-submission-assistant` (`detect_context`, `find_candidates`, `check_completeness`, `copy`, rename, `create_zip`, `RECEIPT.txt`, `.eml` draft, optional `os.startfile`) | `tests/test_v2_features.py` | **Implemented & Tested** |
| Windows Known Folders (`SHGetKnownFolderPath` + OneDrive fallback) | `worklet/engine/windows_fs.py` | `test_windows_known_folders_and_edge_cases` | **Implemented & Tested** |
| Reparse point / junction, reserved names, invalid chars, >260 chars, case-insensitive collision, UNC, locked-file retry, OneDrive placeholders | `worklet/engine/windows_fs.py`, `worklet/engine/sandbox.py`, `worklet/engine/plan_checker.py`, `worklet/engine/executor.py` | Parametrized tests in `tests/test_v2_features.py` (mocked `st_file_attributes` where OS blocks creation) | **Implemented & Tested** |
| Adapt to context (3 folder layouts + missing file `NEEDS_INPUT` + duplicate versions) | `worklet/engine/context_detector.py`, `worklet/engine/planner.py`, `worklet/engine/step_runner.py` | `test_three_layout_adaptations_and_needs_input` | **Implemented & Tested** |
| Risk-tiered approvals, per-item approval, high-risk separate confirmation (`NOT UNDOABLE`) | `worklet/engine/plan_checker.py`, `worklet/engine/executor.py`, `frontend/src/pages/RunWorkflowPage.tsx` | `test_high_risk_approval_gating_and_undo_hash_verification` | **Implemented & Tested** |
| First-class `BlockedAction` events & Unsafe Action Demo (injected PDF, `SimulatedAttackerModel`, forbidden package) | `worklet/engine/audit.py`, `worklet/engine/ai_adapter.py`, `worklet/engine/packager.py` | `test_three_unsafe_action_scenarios` | **Implemented & Tested** |
| Same plan object used by dry-run preview and execution | `ExecutionOperation` persisted in `generate_preview`, consumed directly in `approve_and_execute` | `test_three_layout_adaptations_and_needs_input` | **Implemented & Tested** |
| Plain-language bilingual audit log (`en` / `hi`), locale catalogs, Devanagari font, `REVIEW_NEEDED.md` | `locales/en.json`, `locales/hi.json`, `worklet/engine/i18n.py`, `frontend/src/lib/i18n.ts`, `@fontsource/noto-sans-devanagari` | `test_i18n_key_parity_and_bilingual_audit` | **Implemented & Tested** (Native Hindi review pending — see `REVIEW_NEEDED.md`) |
| Voice input (Bhashini) | Intentionally omitted (optional; not wired) | Not implemented | **Omitted (Optional)** |
| Single-file `.worklet` package (`checksums.json`, declarative `tests/cases.json`, zero `.py`/scripts), zip-bomb/symlink/zip-slip/duplicate-entry hardening | `worklet/engine/packager.py` | `test_worklet_package_hardening` | **Implemented & Tested** |
| Permission consent prompt on import & re-prompt on permission change (`ConsentRecord`) | `worklet/engine/packager.py`, `PermissionConsentDialog.tsx`, `worklet/cli.py` | `test_consent_required_and_reprompt_on_permission_change` | **Implemented & Tested** |
| Profiles (`WORKLET_HOME`, `--profile NAME`) isolating DB, workflows, consents, journals, trash | `worklet/config.py`, `worklet/cli.py` | `test_profile_isolation` + Profile B checklist | **Implemented & Tested** |
| Rings readiness boundary (no invented format / no compatibility claim) | `worklet/adapters/rings/adapter.py`, `docs/RINGS_INTEGRATION.md` | `test_rings_adapter_boundary` | **Implemented & Tested** |
| OpenAI-compatible provider adapter (Groq, OpenRouter, LM Studio) + 1 retry + golden cases | `worklet/engine/ai_adapter.py`, `worklet/engine/trust_center.py` | Unit tests + mock fallback; live cloud inference requires user API key | **Implemented (Live key required to probe cloud API)** |
| Offline-first Workflow Gallery (`registry/index.json` + optional GitHub cache, no fake ratings) | `worklet/engine/gallery.py`, `frontend/src/pages/GalleryPage.tsx` | `test_gallery_and_chain_reverse_undo` | **Implemented & Tested** |
| Workflow chaining (`Organize, then Submit`) with stage approvals & reverse undo | `worklet/engine/chainer.py`, `chains/organize-then-submit.json`, `ChainRunnerDialog.tsx` | `test_gallery_and_chain_reverse_undo` | **Implemented & Tested** |
| GitHub release `.worklet` asset-only install (no repo cloning) | `WorkflowPackager.install_from_github` | Code-enforced check; live GitHub release URL not probed without published release | **Implemented (Unit-gated)** |
| Visual UI screenshots / interactive browser click-through | React build passes (`tsc -b && vite build`) | Not automated via headless browser | **Build Verified Only** |
