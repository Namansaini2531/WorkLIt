"""FastAPI endpoint integration tests and cross-machine clean reinstallation tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from worklet.api.app import create_app
from worklet.config import reset_settings_cache
from worklet.database import init_db, reset_engine, session_scope
from worklet.engine.demo_setup import _create_pdf
from worklet.engine.templates import seed_defaults


def test_full_api_lifecycle_and_trust_center(isolated_worklet_env: Path):
    ws_dir = isolated_worklet_env / "api_study_ws"
    ws_dir.mkdir()
    _create_pdf(ws_dir / "DBMS_Lecture1.pdf", "DBMS", "Relational database SQL tables")
    (ws_dir / "Networks_Notes.txt").write_text("TCP IP routing OSI model", encoding="utf-8")

    with TestClient(create_app()) as client:
        # 1. Health & Overview
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        # 2. List workflows & create custom workflow via builder API
        r_wfs = client.get("/api/workflows")
        assert r_wfs.status_code == 200
        slugs = {w["slug"] for w in r_wfs.json()}
        assert {"study-organizer", "project-analyzer"} <= slugs

        r_create = client.post(
            "/api/workflows",
            json={
                "slug": "custom-notes-sorter",
                "name": "Custom Notes Sorter",
                "description": "Organizes custom lecture notes safely",
                "version": "1.0.0",
                "template_type": "study_organizer",
                "permissions": ["read_files", "create_folders", "move_files"],
            },
        )
        assert r_create.status_code == 201
        custom_wf_id = r_create.json()["id"]

        # 3. Register workspace safely
        r_ws = client.post(
            "/api/workspaces",
            json={"name": "API Study Folder", "path": str(ws_dir)},
        )
        assert r_ws.status_code == 201
        ws_id = r_ws.json()["id"]

        # Reject sensitive path registration via API
        r_bad_ws = client.post(
            "/api/workspaces",
            json={"name": "Home", "path": str(Path.home())},
        )
        assert r_bad_ws.status_code == 400

        # 4. Preview -> Approve -> Verify organized -> Undo -> Verify restored
        r_prev = client.post(
            "/api/runs/preview",
            json={"workflow_id": custom_wf_id, "workspace_id": ws_id, "use_ai": False},
        )
        assert r_prev.status_code == 200
        run_id = r_prev.json()["id"]
        assert r_prev.json()["status"] == "preview_ready"
        assert len(r_prev.json()["operations"]) == 2

        r_app = client.post(f"/api/runs/{run_id}/approve")
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "completed"
        assert (ws_dir / "Database" / "DBMS_Lecture1.pdf").exists()

        # 5. Trust Center live test execution
        r_trust = client.post(f"/api/trust/{custom_wf_id}/test")
        assert r_trust.status_code == 200
        trust_data = r_trust.json()
        assert trust_data["trust_score"] == 100.0
        assert trust_data["summary"]["failed"] == 0
        assert trust_data["undo_verification"]["workspace_restored"] is True

        # 6. Undo via API
        r_undo = client.post(f"/api/runs/{run_id}/undo")
        assert r_undo.status_code == 200
        assert r_undo.json()["undo"]["success"] is True
        assert (ws_dir / "DBMS_Lecture1.pdf").exists()
        assert not (ws_dir / "Database").exists()

        # 7. Export package -> Verify -> Reinstall on a clean machine data dir!
        r_exp = client.post("/api/packages/export", json={"workflow_id": custom_wf_id})
        assert r_exp.status_code == 200
        pkg = r_exp.json()
        zip_bytes = Path(pkg["package_path"]).read_bytes()
        checksum = pkg["sha256_checksum"]

        r_ver = client.post(
            "/api/packages/verify",
            json={"package_id": pkg["id"], "expected_checksum": checksum},
        )
        assert r_ver.status_code == 200
        assert r_ver.json()["verified"] is True

    # Simulate installing exported ZIP on a second clean machine
    machine2_data = isolated_worklet_env / "machine2_data"
    machine2_data.mkdir()
    import os

    os.environ["WORKLET_DATA_DIR"] = str(machine2_data)
    os.environ["WORKLET_DATABASE_URL"] = f"sqlite:///{(machine2_data / 'm2.db').as_posix()}"
    reset_settings_cache()
    reset_engine()
    init_db()
    with session_scope() as db:
        seed_defaults(db)

    with TestClient(create_app()) as client2:
        r_imp = client2.post(
            "/api/packages/import",
            files={"file": ("custom-notes-sorter-1.0.0.zip", zip_bytes, "application/zip")},
            data={"expected_checksum": checksum},
        )
        assert r_imp.status_code == 200
        assert r_imp.json()["imported"] is True
        assert r_imp.json()["workflow"]["slug"] == "custom-notes-sorter"


def test_gemini_and_groq_api_keys_masking_and_validation(
    isolated_worklet_env: Path, monkeypatch
):
    import worklet.config as cfg_mod

    monkeypatch.setattr(cfg_mod, "PROJECT_ROOT", isolated_worklet_env)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    reset_settings_cache()

    with TestClient(create_app()) as client:
        # Initially neither key is configured
        st0 = client.get("/api/models/status").json()
        assert st0["gemini_key_configured"] is False
        assert st0["groq_key_configured"] is False

        # Reject newline injection attempt
        bad = client.put(
            "/api/models/keys",
            json={"groq_api_key": "gsk_good\nWORKLET_ALLOW_DELETE=true"},
        )
        assert bad.status_code == 400

        # Save both keys -> written to temp .env, returned only as masked previews
        r_save = client.put(
            "/api/models/keys",
            json={
                "gemini_api_key": "AIzaSyTestSecretKey1234",
                "groq_api_key": "gsk_TestGroqSecretKey5678",
            },
        )
        assert r_save.status_code == 200
        body = r_save.json()
        assert body["gemini_key_configured"] is True
        assert body["gemini_key_masked"] == "••••1234"
        assert "AIzaSyTestSecretKey1234" not in str(body)
        assert body["groq_key_configured"] is True
        assert body["groq_key_masked"] == "••••5678"
        assert "gsk_TestGroqSecretKey5678" not in str(body)

        # Provider list includes Groq & Gemini as available
        providers = {p["id"]: p for p in client.get("/api/models/providers").json()["providers"]}
        assert providers["gemini"]["available"] is True
        assert providers["groq"]["available"] is True

        # Switch active provider to Groq cleanly
        r_cfg = client.put(
            "/api/models/config",
            json={
                "provider": "groq",
                "model_name": "llama-3.3-70b-versatile",
                "ollama_base_url": "http://127.0.0.1:11434",
                "gemini_model": "gemini-2.5-flash",
                "groq_model": "llama-3.3-70b-versatile",
                "timeout_seconds": 15,
                "allow_fallback": True,
            },
        )
        assert r_cfg.status_code == 200
        assert r_cfg.json()["provider"] == "groq"
        assert r_cfg.json()["available"] is True

        # Clear keys
        r_del_gem = client.delete("/api/models/keys/gemini")
        assert r_del_gem.status_code == 200
        assert r_del_gem.json()["gemini_key_configured"] is False

        r_del_groq = client.delete("/api/models/keys/groq")
        assert r_del_groq.status_code == 200
        assert r_del_groq.json()["groq_key_configured"] is False

        env_text = (isolated_worklet_env / ".env").read_text(encoding="utf-8")
        assert "AIzaSyTestSecretKey1234" not in env_text
        assert "gsk_TestGroqSecretKey5678" not in env_text
