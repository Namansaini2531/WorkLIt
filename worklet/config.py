"""Application configuration and environment management for Worklet."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    worklet_env: str = Field(default="development", alias="WORKLET_ENV")
    worklet_host: str = Field(default="127.0.0.1", alias="WORKLET_HOST")
    worklet_port: int = Field(default=8000, alias="WORKLET_PORT")

    worklet_data_dir: str = Field(default=".worklet_data", alias="WORKLET_DATA_DIR")
    worklet_database_url: str = Field(
        default="", alias="WORKLET_DATABASE_URL"
    )

    # AI provider settings
    worklet_ai_provider: Literal["ollama", "gemini", "groq", "fallback"] = Field(
        default="ollama", alias="WORKLET_AI_PROVIDER"
    )
    worklet_ollama_base_url: str = Field(
        default="http://127.0.0.1:11434", alias="WORKLET_OLLAMA_BASE_URL"
    )
    worklet_ollama_model: str = Field(
        default="llama3.2:3b", alias="WORKLET_OLLAMA_MODEL"
    )
    worklet_ai_timeout_seconds: float = Field(
        default=20.0, alias="WORKLET_AI_TIMEOUT_SECONDS"
    )

    # Optional Gemini API key — never persisted in plain-text database fields
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    worklet_gemini_model: str = Field(
        default="gemini-2.5-flash", alias="WORKLET_GEMINI_MODEL"
    )

    # Optional Groq API key — never persisted in plain-text database fields
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    worklet_groq_model: str = Field(
        default="llama-3.3-70b-versatile", alias="WORKLET_GROQ_MODEL"
    )

    # Security & resource limits
    worklet_max_file_size_mb: int = Field(default=25, alias="WORKLET_MAX_FILE_SIZE_MB")
    worklet_max_extract_chars: int = Field(
        default=6000, alias="WORKLET_MAX_EXTRACT_CHARS"
    )
    worklet_max_files_per_scan: int = Field(
        default=500, alias="WORKLET_MAX_FILES_PER_SCAN"
    )
    worklet_allow_delete: bool = Field(default=False, alias="WORKLET_ALLOW_DELETE")

    @property
    def data_dir(self) -> Path:
        p = Path(self.worklet_data_dir)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        p.mkdir(parents=True, exist_ok=True)
        return p.resolve()

    @property
    def db_url(self) -> str:
        if self.worklet_database_url:
            return self.worklet_database_url
        db_path = self.data_dir / "worklet.db"
        return f"sqlite:///{db_path.as_posix()}"

    @property
    def backups_dir(self) -> Path:
        p = self.data_dir / "backups"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def packages_dir(self) -> Path:
        p = self.data_dir / "packages"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def installed_workflows_dir(self) -> Path:
        p = self.data_dir / "installed_workflows"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def quarantine_dir(self) -> Path:
        p = self.data_dir / "quarantine"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def builtin_workflows_dir(self) -> Path:
        return PROJECT_ROOT / "workflows"

    @property
    def demo_data_dir(self) -> Path:
        return PROJECT_ROOT / "demo_data"

    def has_gemini_key(self) -> bool:
        return bool(self.get_gemini_key())

    def get_gemini_key(self) -> str:
        return (self.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")).strip()

    def has_groq_key(self) -> bool:
        return bool(self.get_groq_key())

    def get_groq_key(self) -> str:
        return (self.groq_api_key or os.environ.get("GROQ_API_KEY", "")).strip()

    def get_masked_key(self, env_name: str) -> str | None:
        raw = self.get_gemini_key() if env_name == "GEMINI_API_KEY" else self.get_groq_key()
        if not raw:
            return None
        if len(raw) <= 8:
            return "••••"
        return f"••••{raw[-4:]}"


def _write_env_var(env_name: str, value: str, env_path: Path | None = None) -> None:
    """Safely upsert or clear an environment variable in local .env (never in SQLite)."""
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError("API key contains invalid control characters.")

    target = env_path or (PROJECT_ROOT / ".env")
    lines: list[str] = []
    if target.exists():
        lines = target.read_text(encoding="utf-8").splitlines()

    prefix = f"{env_name}="
    updated = False
    new_lines: list[str] = []
    for line in lines:
        if line.strip().startswith(prefix):
            new_lines.append(f"{env_name}={value}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"{env_name}={value}")

    target.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    if value:
        os.environ[env_name] = value
    else:
        os.environ.pop(env_name, None)
    reset_settings_cache()


def set_provider_api_key(provider: Literal["gemini", "groq"], api_key: str) -> None:
    """Persist a provider API key into the local gitignored .env and live process env."""
    env_name = "GEMINI_API_KEY" if provider == "gemini" else "GROQ_API_KEY"
    _write_env_var(env_name, api_key.strip())


def clear_provider_api_key(provider: Literal["gemini", "groq"]) -> None:
    """Clear a provider API key from the local .env and live process env."""
    env_name = "GEMINI_API_KEY" if provider == "gemini" else "GROQ_API_KEY"
    _write_env_var(env_name, "")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime Settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (useful in tests when env vars change)."""
    get_settings.cache_clear()
