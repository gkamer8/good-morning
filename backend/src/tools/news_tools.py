"""News data fetching tools - RSS feed integration."""

import asyncio
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional

import feedparser
import httpx


class NewsSection(str, Enum):
    """News sections/categories available from RSS feeds."""

    TOP = "top"
    WORLD = "world"
    TECHNOLOGY = "technology"
    BUSINESS = "business"
    SCIENCE = "science"
    HEALTH = "health"
    ENTERTAINMENT = "entertainment"


@dataclass
class RSSNewsSource:
    """An RSS news source with feeds for different sections."""

    key: str  # Internal key (e.g., "nyt")
    name: str  # Display name (e.g., "New York Times")
    feeds: dict[NewsSection, str]  # Mapping of section to RSS URL

    def has_section(self, section: NewsSection) -> bool:
        """Check if this source has a feed for the given section."""
        return section in self.feeds

    @property
    def available_sections(self) -> list[NewsSection]:
        """Get list of sections available for this source."""
        return list(self.feeds.keys())


@dataclass
class NewsArticle:
    """A news article."""

    title: str
    summary: str
    source: str
    url: str
    published: datetime
    section: NewsSection
    author: Optional[str]


# =============================================================================
# SINGLE SOURCE OF TRUTH: All RSS news sources defined here
# =============================================================================

BBC = RSSNewsSource(
    key="bbc",
    name="BBC News",
    feeds={
        NewsSection.TOP: "http://feeds.bbci.co.uk/news/rss.xml",
        NewsSection.WORLD: "http://feeds.bbci.co.uk/news/world/rss.xml",
        NewsSection.TECHNOLOGY: "http://feeds.bbci.co.uk/news/technology/rss.xml",
        NewsSection.BUSINESS: "http://feeds.bbci.co.uk/news/business/rss.xml",
        NewsSection.SCIENCE: "http://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        NewsSection.HEALTH: "http://feeds.bbci.co.uk/news/health/rss.xml",
        NewsSection.ENTERTAINMENT: "http://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
    },
)

NPR = RSSNewsSource(
    key="npr",
    name="NPR",
    feeds={
        NewsSection.TOP: "https://feeds.npr.org/1001/rss.xml",
        NewsSection.WORLD: "https://feeds.npr.org/1004/rss.xml",
        NewsSection.TECHNOLOGY: "https://feeds.npr.org/1019/rss.xml",
        NewsSection.BUSINESS: "https://feeds.npr.org/1006/rss.xml",
        NewsSection.SCIENCE: "https://feeds.npr.org/1007/rss.xml",
        NewsSection.HEALTH: "https://feeds.npr.org/1128/rss.xml",
    },
)

NYT = RSSNewsSource(
    key="nyt",
    name="New York Times",
    feeds={
        NewsSection.TOP: "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
        NewsSection.WORLD: "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        NewsSection.TECHNOLOGY: "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",
        NewsSection.BUSINESS: "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
        NewsSection.SCIENCE: "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml",
        NewsSection.HEALTH: "https://rss.nytimes.com/services/xml/rss/nyt/Health.xml",
    },
)

TECHCRUNCH = RSSNewsSource(
    key="techcrunch",
    name="TechCrunch",
    feeds={
        NewsSection.TOP: "https://techcrunch.com/feed/",
        NewsSection.TECHNOLOGY: "https://techcrunch.com/feed/",
    },
)

HACKERNEWS = RSSNewsSource(
    key="hackernews",
    name="Hacker News",
    feeds={
        NewsSection.TOP: "https://hnrss.org/frontpage",
        NewsSection.TECHNOLOGY: "https://hnrss.org/frontpage",
    },
)

ARSTECHNICA = RSSNewsSource(
    key="arstechnica",
    name="Ars Technica",
    feeds={
        NewsSection.TOP: "https://feeds.arstechnica.com/arstechnica/index",
        NewsSection.TECHNOLOGY: "https://feeds.arstechnica.com/arstechnica/technology-lab",
        NewsSection.SCIENCE: "https://feeds.arstechnica.com/arstechnica/science",
    },
)

# All available news sources
RSS_SOURCES: list[RSSNewsSource] = [BBC, NPR, NYT, TECHCRUNCH, HACKERNEWS, ARSTECHNICA]

# Lookup table for source by key
RSS_SOURCES_BY_KEY: dict[str, RSSNewsSource] = {source.key: source for source in RSS_SOURCES}

# Default sources for new users (references to actual source objects)
DEFAULT_SOURCES: list[RSSNewsSource] = [BBC, NPR, NYT]

# Default sections for new users
DEFAULT_SECTIONS: list[NewsSection] = [NewsSection.TOP, NewsSection.TECHNOLOGY, NewsSection.BUSINESS]


# =============================================================================
# RSS Fetching Implementation
# =============================================================================

USER_AGENT = "MorningDrive/1.0 (Personal News Aggregator)"
RSS_ITEM_SUMMARY_LENGTH_LIMIT_CHARS = 500


async def fetch_rss_feed(
    url: str, source: RSSNewsSource, section: NewsSection
) -> list[NewsArticle]:
    """Fetch and parse an RSS feed."""
    headers = {"User-Agent": USER_AGENT}
    async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
        response = await client.get(url, follow_redirects=True)
        response.raise_for_status()

    feed = feedparser.parse(response.text)
    articles = []

    for entry in feed.entries[:10]:  # Limit to 10 per feed
        assert isinstance(entry, feedparser.FeedParserDict)

        published_parsed = entry["published_parsed"]

        # published_parsed is a 9 tuple of (year, month, day, hour, minute, second, weekday, yearday, dst)
        # We only take the date/time of it.
        published = datetime(*published_parsed[:6])

        # The "description" field is guaranteed by the RSS format.
        # Feedparser also maps description to summary
        summary = entry["description"]

        # Strip HTML tags from summary (basic)
        # Feedparser sanitizes but doesn't fully strip.
        summary = re.sub(r"<[^>]+>", "", summary)
        summary = summary[:RSS_ITEM_SUMMARY_LENGTH_LIMIT_CHARS]

        # Author is optional in RSS - check explicitly
        author = entry["author"] if "author" in entry else None

        articles.append(
            NewsArticle(
                title=entry["title"],
                summary=summary,
                source=source.name,
                url=entry["link"],
                published=published,
                section=section,
                author=author,
            )
        )

    return articles


async def fetch_news_from_sources(
    sources: list[RSSNewsSource],
    sections: list[NewsSection],
) -> list[NewsArticle]:
    """Fetch news from multiple RSS sources and sections.

    Only fetches from source/section combinations where the source actually has that section.

    Args:
        sources: List of RSSNewsSource objects
        sections: List of sections to fetch

    Returns:
        List of deduplicated articles sorted by publication date (most recent first)
    """
    tasks = []

    for source in sources:
        for section in sections:
            if source.has_section(section):
                feed_url = source.feeds[section]
                tasks.append(fetch_rss_feed(feed_url, source, section))

    if not tasks:
        return []

    # Fetch all feeds concurrently
    results = await asyncio.gather(*tasks)

    # Flatten and deduplicate by title
    all_articles = []
    seen_titles: set[str] = set()

    for articles in results:
        for article in articles:
            title_key = article.title.lower().strip()
            if title_key not in seen_titles:
                seen_titles.add(title_key)
                all_articles.append(article)

    # Sort by published date (most recent first)
    all_articles.sort(key=lambda a: a.published, reverse=True)

    return all_articles


async def get_top_news(
    sources: list[RSSNewsSource],
    sections: list[NewsSection],
    limit: int,
    stories_per_source: int | None,
) -> list[NewsArticle]:
    """Get top news stories from configured sources.

    This is the main entry point for news fetching.

    Args:
        sources: News sources to fetch from
        sections: Sections to include
        limit: Total limit on articles returned
        stories_per_source: If set, limit to N stories per source (most recent first)

    Returns:
        List of NewsArticle objects
    """
    # Fetch from RSS feeds
    articles = await fetch_news_from_sources(sources, sections)

    # If stories_per_source is set, limit to N stories per source
    if stories_per_source is not None:
        source_counts: Counter[str] = Counter()
        filtered_articles = []
        for article in articles:
            if source_counts[article.source] < stories_per_source:
                filtered_articles.append(article)
                source_counts[article.source] += 1
        articles = filtered_articles

    return articles[:limit]


def format_news_for_agent(articles: list[NewsArticle]) -> str:
    """Format news articles for the Claude agent."""
    if not articles:
        return "No news articles available."

    lines = ["# Top News Stories\n"]

    for i, article in enumerate(articles, 1):
        lines.append(f"## {i}. {article.title}")
        lines.append(f"**Source:** {article.source} | **Section:** {article.section.value.title()}")
        lines.append(f"**Published:** {article.published.strftime('%B %d, %Y at %I:%M %p')}")
        lines.append(f"\n{article.summary}\n")
        lines.append("---\n")

    return "\n".join(lines)
