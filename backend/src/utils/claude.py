"""Settings and helpers shared by every call to Claude."""

from enum import Enum

from anthropic import AsyncAnthropic
from anthropic.types.beta import BetaMessage

from src.config import get_settings


# If a safety classifier declines a request, the API re-runs it on the model Anthropic
# recommends for that kind of request instead of failing the briefing.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACKS = "default"


class Effort(str, Enum):
    """How much Claude thinks before answering. Thinking is always on for current models."""

    LOW = "low"
    MEDIUM = "medium"


def get_claude_client() -> AsyncAnthropic:
    """Create a client with the configured API key."""
    return AsyncAnthropic(api_key=get_settings().anthropic_api_key)


def reply_text(message: BetaMessage) -> str:
    """Return the text of a finished reply.

    Replies begin with thinking blocks, so the text is picked out by block type. A reply that
    stopped for any other reason than finishing (a refusal, running out of tokens) raises.
    """
    if message.stop_reason != "end_turn":
        raise RuntimeError(f"Claude stopped with {message.stop_reason!r}: {message.stop_details}")
    return "".join(block.text for block in message.content if block.type == "text")
