"""Secure secret retrieval with Google Cloud Secret Manager and `.env` bootstrap.

Secrets are never hardcoded in source code or logged to stdout/stderr.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Protocol

from dotenv import load_dotenv

from lingobuddy.config import LingoBuddySettings, get_settings

logger = logging.getLogger("lingobuddy.secrets")


class SecretBackend(Protocol):
    """Protocol for pluggable secret backends (facilitates hermetic unit testing)."""

    def access_secret(self, project_id: str, secret_id: str, version: str = "latest") -> str:
        """Retrieve a secret payload string."""


class GoogleSecretManagerBackend:
    """Fetches secret payloads from Google Cloud Secret Manager using ADC."""

    def __init__(self) -> None:
        from google.cloud import secretmanager  # lazy import for fast local startup

        self._client = secretmanager.SecretManagerServiceClient()

    def access_secret(self, project_id: str, secret_id: str, version: str = "latest") -> str:
        name = f"projects/{project_id}/secrets/{secret_id}/versions/{version}"
        response = self._client.access_secret_version(request={"name": name})
        return response.payload.data.decode("utf-8").strip()


class SecretProvider:
    """Resolves credentials safely from Secret Manager or environment variables."""

    def __init__(
        self,
        settings: LingoBuddySettings | None = None,
        backend: SecretBackend | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._backend = backend

    def get_secret(
        self,
        env_var: str,
        secret_id: str,
        version: str = "latest",
        required: bool = False,
    ) -> str | None:
        """Fetch a secret from GCP Secret Manager (when enabled) or environment variable.

        Args:
            env_var: Fallback environment variable name for local development.
            secret_id: Secret ID in Google Cloud Secret Manager.
            version: Secret version identifier (defaults to 'latest').
            required: If True, raise RuntimeError when secret cannot be resolved.

        Returns:
            The resolved secret string, or None if unavailable and not required.
        """
        if self._settings.use_secret_manager and self._settings.google_cloud_project:
            try:
                backend = self._backend or GoogleSecretManagerBackend()
                value = backend.access_secret(
                    project_id=self._settings.google_cloud_project,
                    secret_id=secret_id,
                    version=version,
                )
                if value:
                    logger.info(
                        "Resolved secret from Secret Manager",
                        extra={"event_type": "secret_access", "secret_id": secret_id},
                    )
                    return value
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Secret Manager lookup failed; falling back to environment variable",
                    extra={
                        "event_type": "secret_access_fallback",
                        "secret_id": secret_id,
                        "error_type": type(exc).__name__,
                    },
                )

        env_value = os.environ.get(env_var)
        if env_value:
            return env_value.strip()

        if required:
            raise RuntimeError(
                f"Required secret '{secret_id}' was not found in Secret Manager or env '{env_var}'."
            )
        return None


@lru_cache(maxsize=1)
def get_secret_provider() -> SecretProvider:
    """Return a cached SecretProvider instance."""
    return SecretProvider()


def bootstrap_runtime_credentials(provider: SecretProvider | None = None) -> None:
    """Load local `.env` variables and optionally resolve GOOGLE_API_KEY from Secret Manager.

    When GOOGLE_GENAI_USE_VERTEXAI=TRUE (recommended on GCP), Application Default
    Credentials (ADC) are used and no API key is needed.
    """
    load_dotenv(override=False)
    settings = get_settings()
    if settings.google_genai_use_vertexai:
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        if settings.google_cloud_project:
            os.environ.setdefault("GOOGLE_CLOUD_PROJECT", settings.google_cloud_project)
        os.environ.setdefault("GOOGLE_CLOUD_LOCATION", settings.google_cloud_location)
        return

    resolved_provider = provider or get_secret_provider()
    if not os.environ.get("GOOGLE_API_KEY"):
        api_key = resolved_provider.get_secret(
            env_var="GOOGLE_API_KEY",
            secret_id=settings.gemini_secret_id,
            required=False,
        )
        if api_key:
            os.environ["GOOGLE_API_KEY"] = api_key
