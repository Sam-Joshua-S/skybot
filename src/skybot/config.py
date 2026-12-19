"""Configuration for SkyBot."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SkyBotConfig(BaseSettings):
    """Runtime settings for SkyBot."""

    model_config = SettingsConfigDict(env_prefix="SKYBOT_", env_file=".env", extra="ignore")

    db_path: Path = Field(default=Path(".skybot/skybot.db"))
    privacy_lock: bool = Field(
        default=True,
        description="When True, blocks any fallback or routing to remote cloud model endpoints.",
    )
    allow_cloud_open_weights: bool = Field(
        default=False,
        description="Explicit opt-in for open-weight cloud providers (OpenRouter/Together/Fireworks).",
    )
    mock_mode: bool = Field(
        default=False,
        description="Use deterministic zero-key mock provider for local demos and tests.",
    )

    vision_provider: str = Field(default="ollama")
    vision_model: str = Field(default="qwen3-vl:8b")
    vision_base_url: str | None = Field(default=None)

    reasoning_provider: str = Field(default="ollama")
    reasoning_model: str = Field(default="qwen3:32b")
    reasoning_base_url: str | None = Field(default=None)

    api_key: str | None = Field(default=None)

    desktop_driver: Literal["virtual", "system"] = Field(default="virtual")
    desktop_width: int = Field(default=1280, ge=320, le=3840)
    desktop_height: int = Field(default=800, ge=240, le=2160)

    require_approval_for_run: bool = Field(default=False)
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8420)
    web_dist_dir: Path | None = Field(default=None)
