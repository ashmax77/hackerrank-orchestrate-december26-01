"""Runtime configuration from environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from paths import CODE_ROOT, REPO_ROOT


def _load_env() -> None:
    for candidate in (CODE_ROOT / ".env", REPO_ROOT / ".env"):
        if candidate.exists():
            load_dotenv(candidate)
            return
    load_dotenv()


_load_env()


@dataclass(frozen=True)
class Settings:
    google_api_key: str
    gemini_model: str
    max_tool_rounds: int
    concurrency: int
    temperature: float


def get_settings() -> Settings:
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "GOOGLE_API_KEY is not set. Copy code/.env.example to code/.env "
            "and add your Google AI Studio key."
        )
    return Settings(
        google_api_key=key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip(),
        max_tool_rounds=int(os.getenv("MAX_TOOL_ROUNDS", "12")),
        concurrency=int(os.getenv("CASE_CONCURRENCY", "3")),
        temperature=float(os.getenv("GEMINI_TEMPERATURE", "0.2")),
    )


def env_file_hint() -> Path:
    return CODE_ROOT / ".env.example"
