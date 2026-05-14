"""Centralised configuration. All env reads happen here so the rest of the
codebase can take a ``Settings`` instance and stay test-friendly."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment and ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Octo Browser local API --------------------------------------------
    octo_api_url: str = Field(default="http://localhost:58888/api")
    octo_api_token: str | None = None
    octo_profile_uuid: str = Field(default="")

    # --- Facebook fallback credentials -------------------------------------
    # Only used when the profile does not already hold a logged-in session.
    fb_email: str | None = None
    fb_password: str | None = None

    # --- Extraction --------------------------------------------------------
    extraction_timeout_seconds: int = 60

    # --- Persistence -------------------------------------------------------
    database_url: str = "sqlite:///./poc.db"

    # --- Logging -----------------------------------------------------------
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"


@lru_cache
def get_settings() -> Settings:
    """Return a process-wide cached ``Settings`` instance.

    Tests can call ``get_settings.cache_clear()`` to re-read env vars.
    """
    return Settings()
