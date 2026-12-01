"""Runtime configuration. Every knob is read from environment variables only."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_MIN_CONF = 0.5
DEFAULT_PROMPT_VERSION = "sd-extract-prompt-v3"
DEFAULT_DB_URL = "postgresql+psycopg://sd_extract@db.invalid:5432/sd_extract"


def _as_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:  # pragma: no cover - misconfiguration guard
        raise ValueError(f"{name} must be a float, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    """Resolved settings for one process."""

    database_url: str
    min_conf: float
    prompt_version: str
    gateway_mode: str = "stub"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("SD_DB_URL", DEFAULT_DB_URL),
            min_conf=_as_float("SD_MIN_CONF", DEFAULT_MIN_CONF),
            prompt_version=os.getenv("SD_PROMPT_VERSION", DEFAULT_PROMPT_VERSION),
            gateway_mode=os.getenv("SD_GATEWAY_MODE", "stub"),
        )