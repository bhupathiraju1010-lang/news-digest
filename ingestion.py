"""
ingestion.py – Fetches articles from NewsAPI and RSS feeds.

Flow
────
1. Query NewsAPI for each category using the configured search terms.
2. Parse all RSS feeds concurrently with feedparser.
3. For each new URL, use newspaper3k to extract the full body text.
4. Return a flat list of article dicts ready for the processor.
"""

import logging
import time
import hashlib
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import httpx
import feedparser

from config import (
    NEWSAPI_KEY,
    NEWSAPI_PAGE_SIZE,
    MAX_ARTICLES_PER_SOURCE,
    RSS_FEEDS,
    NEWSAPI_QUERIES,
    CATEGORIES,
    SOURCE_REPUTATION,
)
from database import is_url_seen

logger = logging.getLogger(__name__)

# newspaper3k is optional – gracefully degrade if not installed
try:
    from newspaper import Article as NewspaperArticle
    NEWSPAPER_AVAILABLE = True
except ImportError:
    NEWSPAPER_AVAILABLE = False
    logger.warning("newspaper3k not installed – body text will not be extracted")


# ─────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────

def _source_from_url(url: str) -> str:
    """Extract a short source name from a URL for reputation scoring."""
    try:
        host = urlparse(url).netloc.lower()
        host = host.replace("www.", "").replace("feeds.", "")
        for key in SOURCE_REPUTATION:
            if key in host:
                return key
    except Exception:
        pass
    return "default"


def _parse_date(date_str: str | None) -> str:
    """Normalise any date string to ISO-8601; fall back to now."""
    if not date_str:
        return datetime.now(timezone.utc).isoformat()
    for fmt in (
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S GMT",
    ):
        try:
            return datetime.strptime(date_str, fmt).isoformat()
        except ValueError:
            continue
    return datetime.now(timezone.utc).isoformat()


def _extract_body(url: str) -> str:
    """Use newspaper3k to fetch and parse the full article body."""
    if not NEWSPAPER_AVAILABLE:
        return ""
    try:
        art = NewspaperArticle(url)
        art.download()
        art.parse()
        return art.text[:5000]  # cap at 5 k chars to keep DB lean
    except Exception as exc:
        logger.debug("Body extraction failed for %s: %s", url, exc)
        return ""


def _make_article(
    title: str,
    url: str,
    description: str,
    published: str,
    category: str,
    source: str = "",
    body: str = "",
) -> dict:
    if not source:
        source = _source_from_url(url)
    return {
        "title": title.strip(),
        "url": url.strip(),
        "description": (description or "").strip()[:1000],
        "body": body,
        "source": source,
        "category": category,
        "published": _parse_date(published),
    }


# ─────────────────────────────────────────────
#  NewsAPI
# ─────────────────────────────────────────────

def fetch_newsapi(category: str) -> list[dict]:
    if NEWSAPI_KEY == "YOUR_NEWSAPI_KEY_HERE":
        logger.warning("NewsAPI key not configured – skipping")
        return []

    query = NEWSAPI_QUERIES.get(category, category)
    url = "https://newsapi.org/v2/everything"
    params = {
        "q": query,
        "pageSize": NEWSAPI_PAGE_SIZE,
        "sortBy": "publishedAt",
        "language": "en",
        "apiKey": NEWSAPI_KEY,
    }

    try:
        with httpx.Client(timeout=15) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("NewsAPI request failed for %s: %s", category, exc)
        return []

    articles = []
    for item in data.get("articles", [])[:MAX_ARTICLES_PER_SOURCE]:
        url_val = item.get("url", "")
        if not url_val or is_url_seen(url_val):
            continue
        source_name = item.get("source", {}).get("name", "").lower()
        articles.append(_make_article(
            title=item.get("title") or "",
            url=url_val,
            description=item.get("description") or "",
            published=item.get("publishedAt") or "",
            category=category,
            source=source_name or _source_from_url(url_val),
        ))

    logger.info("NewsAPI [%s] → %d articles", category, len(articles))
    return articles


# ─────────────────────────────────────────────
#  RSS feeds
# ─────────────────────────────────────────────

def fetch_rss_feed(feed_url: str, category: str) -> list[dict]:
    try:
        d = feedparser.parse(feed_url)
    except Exception as exc:
        logger.warning("feedparser error %s: %s", feed_url, exc)
        return []

    articles = []
    for entry in d.entries[:MAX_ARTICLES_PER_SOURCE]:
        url_val = entry.get("link", "")
        title = entry.get("title", "")
        if not url_val or not title or is_url_seen(url_val):
            continue

        description = (
            entry.get("summary")
            or entry.get("description")
            or ""
        )
        published = entry.get("published") or entry.get("updated") or ""

        articles.append(_make_article(
            title=title,
            url=url_val,
            description=description,
            published=published,
            category=category,
        ))

    logger.debug("RSS [%s] → %d entries", feed_url, len(articles))
    return articles


def fetch_all_rss(category: str) -> list[dict]:
    feeds = RSS_FEEDS.get(category, [])
    articles: list[dict] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch_rss_feed, f, category): f for f in feeds}
        for future in as_completed(futures):
            try:
                articles.extend(future.result())
            except Exception as exc:
                logger.warning("RSS future error: %s", exc)
    logger.info("RSS [%s] → %d total articles", category, len(articles))
    return articles


# ─────────────────────────────────────────────
#  Body extraction pass (parallel)
# ─────────────────────────────────────────────

def enrich_with_bodies(articles: list[dict], max_workers: int = 8) -> list[dict]:
    """Add full body text to articles that don't already have one."""
    if not NEWSPAPER_AVAILABLE:
        return articles

    needs_body = [a for a in articles if not a.get("body")]
    logger.info("Fetching body text for %d articles…", len(needs_body))

    def _fetch(art: dict) -> dict:
        art["body"] = _extract_body(art["url"])
        return art

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_fetch, art): art for art in needs_body}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                logger.debug("Body fetch error: %s", exc)

    return articles


# ─────────────────────────────────────────────
#  Main entry point
# ─────────────────────────────────────────────

def ingest_all() -> list[dict]:
    """
    Fetch articles from all sources for all categories.
    Returns a deduplicated list of article dicts.
    """
    all_articles: list[dict] = []
    seen_urls: set[str] = set()

    for category in CATEGORIES:
        logger.info("── Ingesting category: %s", category)

        # NewsAPI
        for art in fetch_newsapi(category):
            if art["url"] not in seen_urls:
                seen_urls.add(art["url"])
                all_articles.append(art)

        # RSS
        for art in fetch_all_rss(category):
            if art["url"] not in seen_urls:
                seen_urls.add(art["url"])
                all_articles.append(art)

        # Rate-limit courtesy pause between categories
        time.sleep(0.5)

    logger.info("Ingestion complete – %d unique articles", len(all_articles))

    # Enrich with full body text
    all_articles = enrich_with_bodies(all_articles)

    return all_articles
