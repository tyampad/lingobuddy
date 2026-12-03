"""Interactive CLI runner for LingoBuddy backed by ADK DatabaseSessionService.

Demonstrates:
- Persistent SQLite session state across restarts via `DatabaseSessionService`.
- Full ADK `App` execution with `EventsCompactionConfig`, `ResumabilityConfig`,
  `ChildSafetyGuardrailPlugin`, and `LingoObservabilityPlugin`.
- Interactive Parent-in-the-Loop approval prompt for rewards, level switches, and deck resets.
- Clean flush of background async memory consolidation tasks on exit.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService
from google.genai import types

from lingobuddy.agent import app
from lingobuddy.config import get_settings
from lingobuddy.storage.memory_store import get_memory_consolidator


def _extract_confirmation_requests(event: object) -> list[dict[str, object]]:
    """Extract ADK `adk_request_confirmation` function calls emitted during Parent HITL pauses."""
    requests: list[dict[str, object]] = []
    content = getattr(event, "content", None)
    if not content or not getattr(content, "parts", None):
        return requests
    for part in content.parts:
        fn_call = getattr(part, "function_call", None)
        if fn_call and fn_call.name == "adk_request_confirmation":
            requests.append({"id": fn_call.id, "args": dict(fn_call.args or {})})
    return requests


async def run_interactive_cli(
    user_id: str = "demo_family_user",
    session_id: str = "lingobuddy_session_01",
) -> None:
    """Start an interactive terminal language adventure with persistent ADK sessions."""
    settings = get_settings()
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)

    session_service = DatabaseSessionService(db_url=settings.session_db_url)
    runner = Runner(
        app=app,
        session_service=session_service,
        auto_create_session=True,
    )

    sys.stdout.write(
        "LingoBuddy — Kid-Safe Bilingual Adventure Companion (Japanese, Spanish, French)\n"
        f"Persistent session: {session_id} | Type 'exit' to quit\n\n"
    )

    try:
        while True:
            try:
                user_text = input("Kid/Parent> ").strip()
            except EOFError:
                break
            if not user_text:
                continue
            if user_text.lower() in {"exit", "quit"}:
                break

            content: types.Content | None = types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_text)],
            )

            while content is not None:
                pending_confirmations: list[dict[str, object]] = []
                async for event in runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=content,
                ):
                    pending_confirmations.extend(_extract_confirmation_requests(event))
                    if getattr(event, "content", None) and getattr(event.content, "parts", None):
                        for part in event.content.parts:
                            if getattr(part, "text", None):
                                author = getattr(event, "author", "lingobuddy")
                                sys.stdout.write(f"\n[{author}] {part.text}\n")

                if not pending_confirmations:
                    break

                response_parts: list[types.Part] = []
                for req in pending_confirmations:
                    sys.stdout.write(
                        "\n=== PARENT-IN-THE-LOOP APPROVAL REQUIRED ===\n"
                        f"{json.dumps(req['args'], indent=2, default=str)}\n"
                    )
                    decision = input("Parent approves this action? [y/N]> ").strip().lower()
                    approved = decision in {"y", "yes"}
                    response_parts.append(
                        types.Part(
                            function_response=types.FunctionResponse(
                                id=str(req["id"]),
                                name="adk_request_confirmation",
                                response={"confirmed": approved},
                            )
                        )
                    )
                content = types.Content(role="user", parts=response_parts)
    finally:
        await get_memory_consolidator().flush()


if __name__ == "__main__":
    asyncio.run(run_interactive_cli())
