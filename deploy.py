"""Vertex AI Agent Engine deployment helper for LingoBuddy.

Usage:
    export GOOGLE_CLOUD_PROJECT="your-gcp-project-id"
    export GOOGLE_CLOUD_LOCATION="global"
    export LINGOBUDDY_DEPLOY_REGION="us-central1"
    export LINGOBUDDY_STAGING_BUCKET="gs://your-gcp-project-id-lingobuddy-staging"
    python deploy.py

For Cloud Run deployments with the ADK Web UI:
    adk deploy cloud_run \
      --project="$GOOGLE_CLOUD_PROJECT" \
      --region="${LINGOBUDDY_DEPLOY_REGION:-us-central1}" \
      --service_name=lingobuddy \
      --with_ui \
      lingobuddy
"""

from __future__ import annotations

import logging
import os
import sys

from lingobuddy.agent import app
from lingobuddy.observability.logging_utils import configure_structured_logging


def deploy_to_agent_engine() -> None:
    """Deploy the LingoBuddy ADK App to Vertex AI Agent Engine."""
    logger = configure_structured_logging(level="INFO")
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    deploy_region = os.environ.get("LINGOBUDDY_DEPLOY_REGION", "us-central1")
    staging_bucket = os.environ.get("LINGOBUDDY_STAGING_BUCKET")

    if not project_id or not staging_bucket:
        logger.error(
            "Missing required deployment environment variables",
            extra={
                "event_type": "deploy_config_error",
                "required": ["GOOGLE_CLOUD_PROJECT", "LINGOBUDDY_STAGING_BUCKET"],
            },
        )
        sys.exit(1)

    try:
        import vertexai
        from vertexai.preview import reasoning_engines
    except ImportError:
        logger.error(
            "Install google-cloud-aiplatform[adk,agent_engines] to deploy to Agent Engine",
            extra={"event_type": "deploy_missing_dependency"},
        )
        sys.exit(1)

    vertexai.init(project=project_id, location=deploy_region, staging_bucket=staging_bucket)
    adk_app = reasoning_engines.AdkApp(app=app, enable_tracing=True)
    remote_agent = reasoning_engines.ReasoningEngine.create(
        adk_app,
        display_name="lingobuddy-bilingual-kids-agent",
        description="LingoBuddy: Kid-Safe Bilingual Roleplay & Spaced-Repetition Companion (ADK)",
        requirements=[
            "google-adk>=1.15.0",
            "google-genai>=1.20.0",
            "pydantic>=2.9.0",
            "pydantic-settings>=2.6.0",
            "sqlalchemy[asyncio]>=2.0.35",
            "aiosqlite>=0.20.0",
            "greenlet>=3.1.0",
            "python-dotenv>=1.0.1",
            "opentelemetry-api>=1.27.0",
            "opentelemetry-sdk>=1.27.0",
            "google-cloud-secret-manager>=2.20.0",
        ],
    )
    logger.info(
        "Deployed LingoBuddy to Vertex AI Agent Engine",
        extra={
            "event_type": "deploy_success",
            "resource_name": getattr(remote_agent, "resource_name", "unknown"),
            "project_id": project_id,
            "location": deploy_region,
        },
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    deploy_to_agent_engine()
