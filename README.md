# Worklet — Intelligent Workflows, Made Portable

**Build Once → Package → Share → Install → Run Safely → Undo**

Worklet is a secure, portable agentic workflow platform for students, developers, college technical clubs, and small teams.

**Core Philosophy: The model suggests. The code decides.**

AI models never receive unrestricted filesystem, shell, or terminal access. Every proposed file modification is validated against workspace sandbox boundaries, declared workflow permissions, and collision rules, previewed explicitly to the user, journaled with pre-modification backups, and cleanly reversible.

---

## Key Capabilities

- **Template-Based Workflow Builder**: Create and validate workflows from **Study Folder Organizer** and **Developer Project Analyzer** templates.
- **Portable `.zip` Packaging + SHA-256 Integrity**: Export workflows with `workflow.json`, `prompts/`, `configuration/`, `tests/`, and `.sha256` checksums; install from local `.zip` or trusted HTTPS GitHub URLs.
- **Preview-Before-Apply & Undo Journal**: Scan folders read-only, inspect AI (or deterministic offline fallback) classifications, approve or reject changes, and roll back completed runs cleanly.
- **Trust Center**: Run real adversarial attack tests (path traversal, unauthorized directory access, malicious manifest, prompt-injection indicators, malformed AI JSON, unexpected operations, duplicate filename collisions, permission escalation), live undo roundtrip verification, and package checksum checks.
- **Offline-Ready AI Integration**: Supports local **Ollama** (`llama3.2:3b` default), optional **Google Gemini** (`GEMINI_API_KEY` env var), and a transparent deterministic rule-based fallback.
- **pipx-Compatible CLI & React Dashboard**: Full REST API (FastAPI + SQLite), React + Vite + Tailwind CSS UI, and `worklet` CLI.

---

## Quick Start (Windows PowerShell)

### 1. Create virtual environment & install backend dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e . --no-build-isolation --no-deps
Copy-Item .env.example .env
```

### 2. Install frontend dependencies

```powershell
Set-Location frontend
npm install
Set-Location ..
```

### 3. Configure AI (Optional — works offline via deterministic fallback)

**Local Ollama (Recommended):**
```powershell
# Install Ollama from https://ollama.com/download, then pull the default small model:
ollama pull llama3.2:3b
```

**Optional Cloud Gemini:**
Set `GEMINI_API_KEY` and `WORKLET_AI_PROVIDER=gemini` inside `.env` (never commit `.env`).

### 4. Start Backend & Frontend

Terminal 1 (FastAPI):
```powershell
.\start-backend.ps1
```

Terminal 2 (React UI):
```powershell
.\start-frontend.ps1
```

Open `http://localhost:5173` in your browser. API docs are available at `http://127.0.0.1:8000/docs`.

---

## Worklet CLI Commands

```powershell
worklet list
worklet create
worklet package study-organizer
worklet install .\path\to\package.zip
worklet run study-organizer --yes
worklet test study-organizer
worklet history
worklet undo <run-id>
```

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
