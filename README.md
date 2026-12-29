# Worklet v2

Secure, portable, reversible AI-assisted workflow platform for Windows 11.

**Core principle: The model suggests. The code decides.**

> **Rings Integration Note:** Rings has no publicly documented workflow format. Worklet provides an internal `WorkflowSpec` model and a [`RingsAdapter`](backend/worklet/adapters/rings/adapter.py) stub that raises `NotImplementedError`. See [`docs/RINGS_INTEGRATION.md`](docs/RINGS_INTEGRATION.md).

---

## What's New in v2

- **Windows-First Hardening**: Detects `Downloads`, `Documents`, and `Desktop` via Windows `SHGetKnownFolderPath` (supports OneDrive redirection); blocks NTFS junctions/reparse points (`st_file_attributes`), reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`), invalid chars, trailing dots/spaces, paths over 260 chars, UNC paths, case-insensitive collisions, locked-file retry (`WinError 32`), and online-only OneDrive placeholders.
- **Flagship Workflow — Assignment Submission Assistant**: `detect_context` → `find_candidates` (picks newest & flags duplicate versions) → `check_completeness` (`NEEDS_INPUT` prompt when missing) → `copy`, rename, ZIP bundle, `RECEIPT.txt`, `.eml` draft (never sends mail), optional high-risk `open_draft` (`NOT UNDOABLE`, separate confirmation), and hash-verified undo.
- **Risk-Tiered Approvals & `BlockedAction` Audit Log**: Low / Medium / High risk grouping, per-item approval toggles, typed confirmation for high-risk actions, and first-class blocked events (`PATH_OUTSIDE_WORKSPACE`, `INJECTION_SUSPECTED`, `PERMISSION_NOT_DECLARED`, `UNSUPPORTED_OPERATION`, `PACKAGE_REJECTED`).
- **Plain-Language Bilingual UI & Logs (`EN` / `हिं`)**: Deterministic message catalogs in [`locales/en.json`](locales/en.json) and [`locales/hi.json`](locales/hi.json), self-hosted `Noto Sans Devanagari` font, `--lang hi` CLI flag, and [`REVIEW_NEEDED.md`](REVIEW_NEEDED.md).
- **Single-File `.worklet` Packages & Versioned Consent**: `checksums.json`, declarative `tests/cases.json` (zero `.py`/executable scripts), zip-slip/zip-bomb/symlink/duplicate-entry quarantine, `ConsentRecord` permission prompt (re-prompts when permissions change), and `--profile` / `WORKLET_HOME` isolation.
- **OpenAI-Compatible Adapter + Unsafe Action Demo**: Supports Ollama, Gemini, Groq, OpenRouter, LM Studio (`openai_compat`), plus a clearly labelled `SimulatedAttackerModel` test mode.
- **Workflow Gallery & Chaining**: Bundled offline [`registry/index.json`](registry/index.json) (no fake ratings or install counts) and [`chains/organize-then-submit.json`](chains/organize-then-submit.json) with stage approvals and reverse undo.

---

## Quick Start (Windows PowerShell)

### 1. Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -e backend --no-build-isolation --no-deps
Copy-Item .env.example .env
npm --prefix frontend install
```

### 2. Optional AI Configuration

- **Ollama (local, default)**: install Ollama and run `ollama pull llama3.2:3b`.
- **Gemini / Groq / OpenRouter**: configure `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY` in `.env` or via **Settings → Cloud API Keys**.
- Works offline without any AI provider via the labelled deterministic fallback.

### 3. Prepare Demo Layouts & Profiles

```powershell
.\scripts\demo_setup.ps1
```

Reset anytime with `.\scripts\demo_reset.ps1`.

### 4. Start Servers

Terminal 1: `.\start-backend.ps1` (http://127.0.0.1:8000, docs at `/docs`)
Terminal 2: `.\start-frontend.ps1` (http://localhost:5173)

---

## CLI Commands

```powershell
worklet list --profile profileB
worklet context --workspace .\demo_v2\layout_b_nested
worklet pack .\workflows\study-organizer
worklet install .\demo_v2\exports\assignment-submission-assistant-2.0.0.worklet --profile profileB --lang hi
worklet run assignment-submission-assistant --workspace .\demo_v2\layout_a_downloads --dry-run --lang hi
worklet chain run organize-then-submit --workspace .\demo_v2\layout_a_downloads
worklet test assignment-submission-assistant
worklet history
worklet undo <run-id-or-chain-run-id>
```

---

## Tests & Compliance Docs

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```

- Compliance matrix: [`docs/RP3_COMPLIANCE.md`](docs/RP3_COMPLIANCE.md)
- Rings boundary: [`docs/RINGS_INTEGRATION.md`](docs/RINGS_INTEGRATION.md)
- Hindi review list: [`REVIEW_NEEDED.md`](REVIEW_NEEDED.md)
