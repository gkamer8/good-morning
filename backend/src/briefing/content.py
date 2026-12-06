"""Content gathering functions for briefing generation."""

import asyncio
from dataclasses import dataclass
from typing import Optional

from src.api.schemas import LengthMode
from src.briefing.generation_errors import catch_async_generation_errors
from src.briefing.length_rules import LENGTH_RULES, LengthRules
from src.storage.database import UserSettings
from src.tools.finance_tools import format_market_for_agent, get_market_summary
from src.tools.fun_tools import format_fun_content_for_agent, get_fun_content
from src.tools.music_tools import MusicPieceInfo, format_music_for_agent, get_music_piece_for_date
from src.tools.news_tools import (
    DEFAULT_SECTIONS,
    DEFAULT_SOURCES,
    NewsSection,
    RSS_SOURCES_BY_KEY,
    format_news_for_agent,
    get_top_news,
)
from src.tools.sports_tools import (
    format_sports_for_agent,
    get_scores_for_leagues,
    get_sports_news,
    get_team_updates,
)
from src.tools.weather_tools import format_weather_for_agent, get_weather_for_locations
from src.utils.timezone import get_user_now


@dataclass
class FormattedContentForScript:
    """All retrieved content needed to write a briefing script."""

    news: str
    sports: str
    weather: str
    fun: str
    market: str
    music: str
    music_piece: Optional[MusicPieceInfo]


@catch_async_generation_errors(fallback_fn=lambda *_, **__: "")
async def fetch_news_content(
    _briefing_id: int,
    settings: UserSettings,
    rules: LengthRules,
) -> str:
    """Fetch and format news articles."""
    # Convert stored source keys to RSSNewsSource objects
    source_keys = settings.news_sources if settings.news_sources else [s.key for s in DEFAULT_SOURCES]
    sources = [RSS_SOURCES_BY_KEY[k] for k in source_keys]

    # Convert stored section strings to NewsSection enums
    section_values = settings.news_sections if settings.news_sections else [s.value for s in DEFAULT_SECTIONS]
    sections = [NewsSection(s) for s in section_values]

    articles = await get_top_news(
        sources=sources,
        sections=sections,
        limit=10,
        stories_per_source=rules.news_stories_per_source,
    )
    return format_news_for_agent(articles)


@catch_async_generation_errors(fallback_fn=lambda *_, **__: "We apologize, but sports information is temporarily unavailable.")
async def fetch_sports_content(
    _briefing_id: int,
    settings: UserSettings,
    rules: LengthRules,
    user_timezone: str,
) -> str:
    """Fetch and format sports information."""
    leagues = settings.sports_leagues or ["nfl", "mlb", "nhl"]
    teams = settings.sports_teams or []

    scores = await get_scores_for_leagues(
        leagues,
        user_timezone=user_timezone,
        favorite_teams_only=rules.sports_favorite_teams_only,
        favorite_teams=teams,
    )
    news = await get_sports_news(leagues, limit_per_league=2)
    team_games = await get_team_updates(teams, user_timezone=user_timezone) if teams else []

    return format_sports_for_agent(
        scores, news, team_games, user_timezone=user_timezone, favorite_teams=teams
    )


@catch_async_generation_errors(fallback_fn=lambda *_, **__: "We apologize, but weather information is temporarily unavailable.")
async def fetch_weather_content(
    _briefing_id: int,
    settings: UserSettings,
) -> str:
    """Fetch and format weather information."""
    locations = settings.weather_locations or [
        {"name": "New York", "lat": 40.7128, "lon": -74.0060}
    ]
    forecasts = await get_weather_for_locations(locations)
    return format_weather_for_agent(forecasts)


@catch_async_generation_errors(fallback_fn=lambda *_, **__: "We apologize, but our fun facts are temporarily unavailable.")
async def fetch_fun_content(
    _briefing_id: int,
    settings: UserSettings,
    rules: LengthRules,
    user_timezone: str,
) -> str:
    """Fetch and format fun content (history, quotes, jokes, etc.)."""
    segments = settings.fun_segments or [
        "this_day_in_history",
        "quote_of_the_day",
    ]
    content = await get_fun_content(
        segments,
        history_limit=rules.history_events,
        user_timezone=user_timezone,
    )
    return format_fun_content_for_agent(content, user_timezone=user_timezone)


@catch_async_generation_errors(fallback_fn=lambda *_, **__: "")
async def fetch_market_content(
    _briefing_id: int,
    settings: UserSettings,
    rules: LengthRules,
    user_timezone: str,
) -> str:
    """Fetch and format market information."""
    if "market_minute" not in (settings.fun_segments or []):
        return ""

    summary = await get_market_summary(
        movers_limit=rules.finance_movers_limit,
    )
    return format_market_for_agent(summary, user_timezone=user_timezone)


@catch_async_generation_errors(fallback_fn=lambda *_, **__: {"text": "", "piece": None})
async def fetch_music_content(
    _briefing_id: int,
    include_music: bool,
    user_timezone: str,
) -> dict:
    """Fetch music piece info (audio download is handled by orchestrator)."""
    if not include_music:
        return {"text": "", "piece": None}

    today = get_user_now(user_timezone).strftime("%Y-%m-%d")
    piece = await get_music_piece_for_date(today)

    return {
        "text": format_music_for_agent(piece),
        "piece": piece,
    }


@catch_async_generation_errors(fallback_fn=None)
async def gather_all_content(
    briefing_id: int,
    settings: UserSettings,
    include_music: bool,
    length_mode: LengthMode,
    user_timezone: str,
) -> FormattedContentForScript:
    """Gather content from all sources in parallel.

    Args:
        briefing_id: ID of the briefing being generated
        settings: User settings
        include_music: Whether to include music segment
        length_mode: LengthMode.SHORT or LengthMode.LONG - controls content limits
        user_timezone: IANA timezone string for date/time operations
    """
    rules = LENGTH_RULES[length_mode]
    print(f"[Content] gather_all_content: length_mode={length_mode!r}, rules.history_events={rules.history_events}")

    # Run all fetches in parallel
    news, sports, weather, fun, market, music = await asyncio.gather(
        fetch_news_content(briefing_id, settings, rules),
        fetch_sports_content(briefing_id, settings, rules, user_timezone),
        fetch_weather_content(briefing_id, settings),
        fetch_fun_content(briefing_id, settings, rules, user_timezone),
        fetch_market_content(briefing_id, settings, rules, user_timezone),
        fetch_music_content(briefing_id, include_music, user_timezone),
    )

    return FormattedContentForScript(
        news=news,
        sports=sports,
        weather=weather,
        fun=fun,
        market=market,
        music=music["text"],
        music_piece=music["piece"],
    )
