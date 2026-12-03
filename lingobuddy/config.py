"""Configuration management for LingoBuddy using Pydantic Settings.

All sensitive values are injected via environment variables or Google Cloud
Secret Manager—never hardcoded in source code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LingoBuddySettings(BaseSettings):
    """Runtime settings for the LingoBuddy multi-agent language companion."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Authentication & GCP configuration
    google_genai_use_vertexai: bool = Field(
        default=True,
        alias="GOOGLE_GENAI_USE_VERTEXAI",
        description="Use Vertex AI / Agent Platform via ADC instead of an API key.",
    )
    google_cloud_project: str | None = Field(
        default=None,
        alias="GOOGLE_CLOUD_PROJECT",
        description="GCP project ID for Vertex AI, Secret Manager, Cloud Trace, and DLP.",
    )
    google_cloud_location: str = Field(
        default="global",
        alias="GOOGLE_CLOUD_LOCATION",
        description=(
            "Vertex AI Gemini model endpoint location ('global' recommended for Gemini 3.x/4.x; "
            "or multi-region 'us' / 'eu')."
        ),
    )

    # Secret Manager configuration
    use_secret_manager: bool = Field(
        default=False,
        alias="LINGOBUDDY_USE_SECRET_MANAGER",
        description="When true, fetch optional external credentials from GCP Secret Manager.",
    )
    gemini_secret_id: str = Field(
        default="lingobuddy-gemini-api-key",
        alias="LINGOBUDDY_GEMINI_SECRET_ID",
        description="Secret Manager ID for optional Gemini API key.",
    )
    tts_secret_id: str = Field(
        default="lingobuddy-audio-partner-token",
        alias="LINGOBUDDY_TTS_SECRET_ID",
        description="Secret Manager ID for optional external pronunciation audio token.",
    )

    # Strategic model routing: Flash-Lite for fast SRS/memory/critique, 3.8 Flash for storytelling
    fast_model: str = Field(
        default="gemini-3.5-flash-lite",
        alias="LINGOBUDDY_FAST_MODEL",
        description="Low-latency Gemini model for SRS triage, memory, rewards, and critique.",
    )
    story_model: str = Field(
        default="gemini-3.8-flash",
        alias="LINGOBUDDY_STORY_MODEL",
        description=(
            "Higher-capability Gemini model for creative bilingual roleplay storytelling "
            "(also supports frontier overrides like gemini-4-argon or gemini-4-neon)."
        ),
    )

    # Learner defaults (switchable per session)
    default_language: Literal["japanese", "spanish", "french"] = Field(
        default="japanese",
        alias="LINGOBUDDY_DEFAULT_LANGUAGE",
    )
    default_level: Literal["sprout", "explorer"] = Field(
        default="sprout",
        alias="LINGOBUDDY_DEFAULT_LEVEL",
        description="Default learner difficulty tier ('sprout' ages 6-8, 'explorer' ages 9-12).",
    )

    # Persistence & context compaction
    db_path: Path = Field(
        default=Path("./data/runtime/lingobuddy.db"),
        alias="LINGOBUDDY_DB_PATH",
        description="Persistent SQLite database path for SRS vocab decks and vector memory.",
    )
    session_db_url: str = Field(
        default="sqlite+aiosqlite:///./data/runtime/adk_sessions.db",
        alias="LINGOBUDDY_SESSION_DB_URL",
        description="SQLAlchemy database URL for ADK DatabaseSessionService.",
    )
    compaction_interval: int = Field(
        default=4,
        ge=1,
        alias="LINGOBUDDY_COMPACTION_INTERVAL",
        description="Number of agent invocations between automatic ADK history compactions.",
    )
    compaction_overlap: int = Field(
        default=1,
        ge=0,
        alias="LINGOBUDDY_COMPACTION_OVERLAP",
        description="Number of recent invocations retained as overlap during compaction.",
    )

    # Observability & child-safety privacy
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        alias="LINGOBUDDY_LOG_LEVEL",
    )
    enable_cloud_trace: bool = Field(
        default=False,
        alias="LINGOBUDDY_ENABLE_CLOUD_TRACE",
        description="Export OpenTelemetry spans to Google Cloud Trace when running on GCP.",
    )
    enable_cloud_dlp: bool = Field(
        default=False,
        alias="LINGOBUDDY_ENABLE_CLOUD_DLP",
        description="Supplement local regex child-PII redaction with Google Cloud DLP API.",
    )


def get_settings() -> LingoBuddySettings:
    """Return a freshly loaded settings instance."""
    return LingoBuddySettings()
