"""Load the AI's separate, read-only PostgreSQL connection settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True)
class DatabaseSettings:
    """Connection details for the restricted AI database account."""

    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass(frozen=True)
class OllamaSettings:
    """Local Ollama endpoint and already-downloaded model name."""

    base_url: str
    model: str


def _load_values(repo_root: Path) -> dict[str, str | None]:
    """Load local .env values, with process environment taking precedence."""
    return {**dotenv_values(repo_root / ".env"), **os.environ}


def load_database_settings(repo_root: Path | None = None) -> DatabaseSettings:
    """Read AI_DATABASE_* values without changing pipeline database credentials."""
    root = repo_root or Path(__file__).resolve().parents[1]
    values = _load_values(root)

    def setting(name: str) -> str:
        value = values.get(name)
        if not value:
            raise ValueError(f"{name} is missing; add it to the local .env file")
        return value

    user = setting("AI_DATABASE_USER")
    if user != "ai_reader":
        raise ValueError("AI_DATABASE_USER must be ai_reader to keep the assistant read-only")

    try:
        port = int(setting("AI_DATABASE_PORT"))
    except ValueError as exc:
        raise ValueError("AI_DATABASE_PORT must be a number") from exc

    return DatabaseSettings(
        host=setting("AI_DATABASE_HOST"),
        port=port,
        user=user,
        password=setting("AI_DATABASE_PASSWORD"),
        database=setting("AI_DATABASE_NAME"),
    )


def load_ollama_settings(repo_root: Path | None = None) -> OllamaSettings:
    """Use local defaults unless an Ollama endpoint or model override is configured."""
    root = repo_root or Path(__file__).resolve().parents[1]
    values = _load_values(root)
    return OllamaSettings(
        base_url=values.get("AI_OLLAMA_URL") or "http://127.0.0.1:11434",
        model=values.get("AI_OLLAMA_MODEL") or "qwen3:4b",
    )
