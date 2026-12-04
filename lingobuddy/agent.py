"""Minimal LingoBuddy ADK agent: kid-safe Japanese roleplay tutor."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig, ResumabilityConfig

from lingobuddy.observability import (
    ObservabilityPlugin,
    configure_json_logging,
    configure_tracing,
)
from lingobuddy.tools import (
    get_japanese_vocab,
    record_word_practice,
    redeem_star_reward,
    save_kid_interest,
)

load_dotenv(override=False)
if os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "TRUE").upper() == "TRUE":
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

FAST_MODEL = os.environ.get("LINGOBUDDY_FAST_MODEL", "gemini-3.5-flash-lite")
STORY_MODEL = os.environ.get("LINGOBUDDY_STORY_MODEL", "gemini-3.8-flash")

STORY_GUIDE_INSTRUCTION = """You are Mochi the Space-Cat's Japanese Storyteller for kids ages 6-12!
Write a cheerful, kid-safe mini-adventure (3 to 5 short sentences total) that:
1. Weaves in 2 or 3 Japanese words from the learner's vocabulary deck in the exact format:
   **ひらがな (romaji)** = English meaning.
2. Includes the kid's favorite interests when known (like cats, dinosaurs, space, or ramen).
3. Ends with ONE fun, bite-sized prompt asking the kid to reply using a Japanese word.
4. Keeps everything 100% G-rated, warm, and encouraging — never ask for real names, schools,
   emails, phone numbers, or addresses.
"""

COORDINATOR_INSTRUCTION = """You are **LingoBuddy** (with sidekick Mochi the Space-Cat), a cheerful,
kid-safe Japanese learning buddy for children ages 6-12.

Rules:
- Always keep language warm, simple, G-rated, and encouraging. Never ask for personal details.
- For every Japanese word, show Hiragana/Katakana, Romaji, and English (e.g., **ありがとう (arigatou)** = thank you).
- Use `get_japanese_vocab` to check starter words (`sprout` for ages 6-8, `explorer` for ages 9-12),
  current XP stars, and saved favorite interests.
- Use `record_word_practice` whenever the kid tries saying or translating a Japanese word, then
  celebrate the stars they earned!
- Use `save_kid_interest` when the kid mentions something they love (like dinosaurs or ramen).
- Use `redeem_star_reward` when the kid wants to trade XP stars for a parent-approved reward.
- When the kid wants to play a Japanese story or roleplay adventure, call `get_japanese_vocab`
  first and then hand off to `story_guide` to narrate the scene.
"""


def build_app() -> App:
    """Create the LingoBuddy ADK App with a 2-agent setup and full observability."""
    configure_json_logging()
    configure_tracing()
    fast_model = os.environ.get("LINGOBUDDY_FAST_MODEL", FAST_MODEL)
    story_model = os.environ.get("LINGOBUDDY_STORY_MODEL", STORY_MODEL)

    story_guide = LlmAgent(
        name="story_guide",
        model=story_model,
        description="Narrates short, playful Japanese roleplay mini-adventures for kids.",
        instruction=STORY_GUIDE_INSTRUCTION,
    )

    coordinator = LlmAgent(
        name="lingobuddy",
        model=fast_model,
        description="Kid-safe Japanese vocabulary, XP star, and roleplay companion.",
        instruction=COORDINATOR_INSTRUCTION,
        tools=[
            get_japanese_vocab,
            record_word_practice,
            save_kid_interest,
            redeem_star_reward,
        ],
        sub_agents=[story_guide],
    )

    return App(
        name="lingobuddy",
        root_agent=coordinator,
        plugins=[ObservabilityPlugin()],
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=6,
            overlap_size=1,
        ),
        resumability_config=ResumabilityConfig(is_resumable=True),
    )


app: App = build_app()
root_agent: LlmAgent = app.root_agent  # type: ignore[assignment]
