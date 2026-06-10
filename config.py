# ─────────────────────────────────────────────
#  config.py  –  all settings in one place
#  Copy this file and fill in your real keys.
# ─────────────────────────────────────────────

import os

# ── API Keys ──────────────────────────────────
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "YOUR_NEWSAPI_KEY_HERE")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")   # optional – only used for LLM re-ranking

# ── Database ──────────────────────────────────
DB_PATH = os.getenv("DB_PATH", "news.db")

# ── Scheduler ─────────────────────────────────
RUN_HOUR = 5        # 5:00 AM local time
RUN_MINUTE = 0

# ── Ingestion limits ──────────────────────────
MAX_ARTICLES_PER_SOURCE = 20   # cap per RSS feed or API query
NEWSAPI_PAGE_SIZE = 100        # max allowed by NewsAPI free tier

# ── AI / ranking parameters ───────────────────
SIMILARITY_THRESHOLD = 0.85    # cosine similarity above this = duplicate
TIME_DECAY_GAMMA = 1.5         # higher = older news drops faster
TOP_N = 10                     # articles to keep per category

# ── Categories ────────────────────────────────
CATEGORIES = [
    "national",
    "international",
    "business",
    "entertainment",
    "sports",
    "lifestyle",
    "health",
]

# ── NewsAPI query map (category → search query) ──
NEWSAPI_QUERIES = {
    "national":      "India politics OR India government OR India economy",
    "international": "world news OR global politics OR international",
    "business":      "business OR markets OR stocks OR economy OR startup",
    "entertainment": "movies OR music OR celebrity OR entertainment OR Bollywood",
    "sports":        "cricket OR football OR IPL OR sports OR Olympics",
    "lifestyle":     "lifestyle OR travel OR fashion OR food OR culture",
    "health":        "health OR medicine OR fitness OR wellness OR disease",
}

# ── RSS feeds (category → list of feed URLs) ──
RSS_FEEDS = {
    "national": [
        "https://feeds.feedburner.com/ndtvnews-india-news",
        "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms",
        "https://www.thehindu.com/news/national/feeder/default.rss",
    ],
    "international": [
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        "https://feeds.reuters.com/reuters/worldNews",
    ],
    "business": [
        "https://feeds.feedburner.com/ndtvnews-business",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://feeds.bloomberg.com/markets/news.rss",
    ],
    "entertainment": [
        "https://timesofindia.indiatimes.com/rssfeeds/1081479906.cms",
        "https://feeds.feedburner.com/ndtvnews-entertainment",
        "https://variety.com/feed/",
    ],
    "sports": [
        "https://feeds.bbci.co.uk/sport/rss.xml",
        "https://timesofindia.indiatimes.com/rssfeeds/4719148.cms",
        "https://www.espncricinfo.com/rss/content/story/feeds/0.xml",
    ],
    "lifestyle": [
        "https://feeds.feedburner.com/ndtvnews-lifestyle",
        "https://timesofindia.indiatimes.com/rssfeeds/2886704.cms",
        "https://www.theguardian.com/lifeandstyle/rss",
    ],
    "health": [
        "https://feeds.webmd.com/rss/rss.aspx?RSSSource=RSS_PUBLIC",
        "https://rss.medicalnewstoday.com/featurednews.xml",
        "https://feeds.bbci.co.uk/news/health/rss.xml",
    ],
}

# ── Source reputation scores (higher = more trusted) ──
SOURCE_REPUTATION = {
    "reuters":       10,
    "bbc":           10,
    "nytimes":       9,
    "thehindu":      9,
    "bloomberg":     9,
    "ndtv":          8,
    "timesofindia":  8,
    "espncricinfo":  8,
    "economictimes": 7,
    "theguardian":   8,
    "variety":       7,
    "webmd":         8,
    "medicalnewstoday": 7,
    "default":       5,
}
