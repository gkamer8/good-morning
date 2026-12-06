"""Admin health check routes and utilities."""

import asyncio
import time
from datetime import datetime

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from src.api.template_config import templates
from src.config import get_settings
from src.storage.minio_storage import get_minio_storage
from src.tools.finance_tools import YAHOO_CHART_URL
from src.tools.fun_tools import DAD_JOKE_API, WIKIPEDIA_API, ZENQUOTES_API
from src.tools.news_tools import NewsSection, RSS_SOURCES
from src.tools.sports_tools import ESPN_API_BASE
from src.tools.weather_tools import OPEN_METEO_API

from .auth import is_authenticated


settings = get_settings()
router = APIRouter()

# RSS Feeds to check - derived automatically from RSS_SOURCES
# Uses the TOP feed from each source
RSS_FEEDS_TO_CHECK = {
    source.name: source.feeds[NewsSection.TOP]
    for source in RSS_SOURCES
    if NewsSection.TOP in source.feeds
}

# External APIs to check
EXTERNAL_APIS_TO_CHECK = {
    "Wikipedia (This Day in History)": f"{WIKIPEDIA_API}/events/1/1",
    "ZenQuotes (Quote of the Day)": ZENQUOTES_API,
    "icanhazdadjoke (Dad Jokes)": (DAD_JOKE_API, {"Accept": "application/json"}),
    "Open-Meteo (Weather)": f"{OPEN_METEO_API}?latitude=40.7&longitude=-74&current_weather=true",
    "Yahoo Finance (Market Data)": f"{YAHOO_CHART_URL}/%5EGSPC?interval=1d&range=1d",
    "ESPN (Sports)": f"{ESPN_API_BASE}/football/nfl/scoreboard",
}


async def check_url_health(name: str, url: str, headers: dict = None, timeout: float = 10.0) -> dict:
    """Check if a URL is accessible and responding."""
    start_time = time.time()
    default_headers = {"User-Agent": "MorningDrive/1.0 HealthCheck"}
    if headers:
        default_headers.update(headers)
    async with httpx.AsyncClient(timeout=timeout, headers=default_headers) as client:
        response = await client.get(url, follow_redirects=True)
        elapsed = time.time() - start_time
        return {
            "name": name,
            "url": url,
            "status": "ok" if response.status_code < 400 else "error",
            "status_code": response.status_code,
            "response_time_ms": int(elapsed * 1000),
            "error": None if response.status_code < 400 else f"HTTP {response.status_code}",
        }

async def check_minio_health() -> dict:
    """Check MinIO storage connectivity."""
    start_time = time.time()
    storage = get_minio_storage()
    await storage.ensure_bucket_exists()
    await storage.list_files(prefix="")
    elapsed = time.time() - start_time
    return {
        "name": "MinIO Storage",
        "status": "ok",
        "response_time_ms": int(elapsed * 1000),
        "error": None,
    }


async def check_anthropic_health() -> dict:
    """Check Anthropic API key validity (without making a real request)."""
    if not settings.anthropic_api_key:
        return {
            "name": "Anthropic API",
            "status": "not_configured",
            "response_time_ms": 0,
            "error": "API key not configured",
        }
    return {
        "name": "Anthropic API",
        "status": "configured",
        "response_time_ms": 0,
        "error": None,
    }


@router.get("/health")
async def admin_health_page(request: Request):
    """Admin health check page - shows status of all external dependencies."""

    if not is_authenticated(request):
        return RedirectResponse(url="/admin/login", status_code=302)

    # Run all health checks in parallel
    rss_checks = [check_url_health(name, url) for name, url in RSS_FEEDS_TO_CHECK.items()]

    api_checks = []
    for name, config in EXTERNAL_APIS_TO_CHECK.items():
        if isinstance(config, tuple):
            url, headers = config
            api_checks.append(check_url_health(name, url, headers))
        else:
            api_checks.append(check_url_health(name, config))

    internal_checks = [
        check_minio_health(),
        check_anthropic_health(),
        check_url_health("Chatterbox TTS", settings.chatterbox_url),
    ]

    # Execute all checks concurrently
    all_results = await asyncio.gather(
        *rss_checks,
        *api_checks,
        *internal_checks,
        return_exceptions=True
    )

    # Split results back into categories
    rss_results = all_results[:len(rss_checks)]
    api_results = all_results[len(rss_checks):len(rss_checks) + len(api_checks)]
    internal_results = all_results[len(rss_checks) + len(api_checks):]

    def normalize_result(result):
        if isinstance(result, Exception):
            return {
                "name": "Unknown",
                "status": "error",
                "response_time_ms": 0,
                "error": str(result)[:100],
            }
        return result

    rss_results = [normalize_result(r) for r in rss_results]
    api_results = [normalize_result(r) for r in api_results]
    internal_results = [normalize_result(r) for r in internal_results]

    # Calculate overall status
    all_statuses = [r.get("status", "error") for r in rss_results + api_results + internal_results]
    ok_count = sum(1 for s in all_statuses if s in ("ok", "configured"))
    warning_count = sum(1 for s in all_statuses if s in ("not_configured", "timeout"))
    error_count = sum(1 for s in all_statuses if s == "error")
    total = len(all_statuses)

    if error_count > 0:
        overall_status = "error"
        overall_text = f"{error_count} service(s) have errors"
    elif warning_count > 0:
        overall_status = "warning"
        overall_text = f"{warning_count} service(s) need attention"
    else:
        overall_status = "ok"
        overall_text = "All systems operational"

    return templates.TemplateResponse(
        request,
        "admin/health.html",
        {
            "active_page": "admin-health",
            "is_authenticated": True,
            "rss_results": rss_results,
            "api_results": api_results,
            "internal_results": internal_results,
            "overall_status": overall_status,
            "overall_text": overall_text,
            "ok_count": ok_count,
            "total_count": total,
            "last_checked": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        },
    )
