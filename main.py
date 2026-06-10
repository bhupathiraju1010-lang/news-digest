"""
main.py – FastAPI app.

Endpoints
─────────
GET /              → Beautiful HTML digest page
GET /api/today-news → JSON  {date, categories: {cat: [articles]}}
GET /api/news/{date} → JSON for a specific past date (YYYY-MM-DD)
POST /api/run-now    → Trigger a pipeline run manually (protected by header)
"""

import logging
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse

from config import CATEGORIES
from database import init_db, get_top10_for_date
from scheduler import run_pipeline

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Daily News Digest",
    description="Top 10 news articles per category, updated daily.",
    version="1.0.0",
)


# ─────────────────────────────────────────────
#  Startup
# ─────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    init_db()
    logger.info("Database ready")


# ─────────────────────────────────────────────
#  JSON API
# ─────────────────────────────────────────────

@app.get("/api/today-news", summary="Top 10 articles for today")
async def today_news():
    today = date.today().isoformat()
    data = get_top10_for_date(today)
    if not data:
        raise HTTPException(
            status_code=404,
            detail=f"No news data for {today}. Run the pipeline first: python scheduler.py --now"
        )
    return {"date": today, "categories": data}


@app.get("/api/news/{run_date}", summary="Top 10 articles for a specific date")
async def news_for_date(run_date: str):
    data = get_top10_for_date(run_date)
    if not data:
        raise HTTPException(status_code=404, detail=f"No data for {run_date}")
    return {"date": run_date, "categories": data}


@app.post("/api/run-now", summary="Trigger pipeline manually")
async def trigger_pipeline(
    background_tasks: BackgroundTasks,
    x_api_key: str = Header(default=""),
):
    """Kick off a pipeline run in the background. Requires X-Api-Key header."""
    # Basic protection – set a real secret in production
    if x_api_key != "local-dev-secret":
        raise HTTPException(status_code=403, detail="Invalid API key")
    background_tasks.add_task(run_pipeline)
    return {"status": "Pipeline started in background"}


# ─────────────────────────────────────────────
#  HTML frontend
# ─────────────────────────────────────────────

CATEGORY_ICONS = {
    "national":      "🇮🇳",
    "international": "🌍",
    "business":      "📈",
    "entertainment": "🎬",
    "sports":        "🏏",
    "lifestyle":     "✨",
    "health":        "🩺",
}

CATEGORY_COLORS = {
    "national":      "#3B82F6",
    "international": "#8B5CF6",
    "business":      "#10B981",
    "entertainment": "#F59E0B",
    "sports":        "#EF4444",
    "lifestyle":     "#EC4899",
    "health":        "#06B6D4",
}


def _build_html(data: dict, today: str) -> str:
    cats_html = ""
    for cat in CATEGORIES:
        articles = data.get(cat, [])
        if not articles:
            continue

        icon = CATEGORY_ICONS.get(cat, "📰")
        color = CATEGORY_COLORS.get(cat, "#6B7280")
        label = cat.replace("_", " ").title()

        items_html = ""
        for rank, art in enumerate(articles, 1):
            title = art["title"] or "Untitled"
            url = art["url"] or "#"
            desc = (art.get("description") or "")[:160]
            source = (art.get("source") or "").title()
            published = (art.get("published") or "")[:10]

            items_html += f"""
            <article class="article-card">
              <div class="article-rank">{rank}</div>
              <div class="article-body">
                <a class="article-title" href="{url}" target="_blank" rel="noopener">
                  {title}
                </a>
                {"<p class='article-desc'>" + desc + "</p>" if desc else ""}
                <div class="article-meta">
                  {"<span>" + source + "</span>" if source else ""}
                  {"<span>" + published + "</span>" if published else ""}
                </div>
              </div>
            </article>"""

        cats_html += f"""
        <section class="category-section" id="{cat}">
          <h2 class="category-heading" style="border-color:{color}">
            <span class="cat-icon">{icon}</span> {label}
          </h2>
          <div class="articles-list">{items_html}</div>
        </section>"""

    # Nav pills
    nav_html = ""
    for cat in CATEGORIES:
        if cat in data:
            icon = CATEGORY_ICONS.get(cat, "📰")
            color = CATEGORY_COLORS.get(cat, "#6B7280")
            nav_html += f"""
            <a href="#{cat}" class="nav-pill" style="--c:{color}">
              {icon} {cat.title()}
            </a>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Daily News Digest – {today}</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

    :root {{
      --bg: #f8f9fa;
      --card-bg: #ffffff;
      --text: #1a1a2e;
      --text-muted: #64748b;
      --border: #e2e8f0;
      --shadow: 0 1px 3px rgba(0,0,0,0.06), 0 1px 2px rgba(0,0,0,0.04);
    }}

    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f172a;
        --card-bg: #1e293b;
        --text: #f1f5f9;
        --text-muted: #94a3b8;
        --border: #334155;
        --shadow: 0 1px 3px rgba(0,0,0,0.3);
      }}
    }}

    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
    }}

    /* ── Header ── */
    .site-header {{
      background: var(--card-bg);
      border-bottom: 1px solid var(--border);
      padding: 1.25rem 1.5rem;
      position: sticky;
      top: 0;
      z-index: 10;
    }}
    .header-inner {{
      max-width: 800px;
      margin: 0 auto;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 0.75rem;
    }}
    .site-title {{ font-size: 1.25rem; font-weight: 700; letter-spacing: -0.02em; }}
    .site-date {{ font-size: 0.85rem; color: var(--text-muted); }}

    /* ── Nav ── */
    .nav-bar {{
      background: var(--card-bg);
      border-bottom: 1px solid var(--border);
      padding: 0.6rem 1.5rem;
      overflow-x: auto;
      white-space: nowrap;
    }}
    .nav-inner {{ max-width: 800px; margin: 0 auto; display: flex; gap: 0.5rem; }}
    .nav-pill {{
      display: inline-block;
      padding: 0.3rem 0.75rem;
      border-radius: 9999px;
      font-size: 0.8rem;
      font-weight: 500;
      text-decoration: none;
      background: color-mix(in srgb, var(--c) 12%, transparent);
      color: var(--c);
      border: 1px solid color-mix(in srgb, var(--c) 30%, transparent);
      transition: background 0.15s;
    }}
    .nav-pill:hover {{ background: color-mix(in srgb, var(--c) 22%, transparent); }}

    /* ── Main ── */
    .main {{ max-width: 800px; margin: 0 auto; padding: 2rem 1.5rem; }}

    .empty-state {{
      text-align: center;
      padding: 4rem 2rem;
      color: var(--text-muted);
    }}
    .empty-state h2 {{ font-size: 1.25rem; margin-bottom: 0.75rem; }}
    .empty-state code {{
      display: inline-block;
      margin-top: 1rem;
      background: var(--border);
      padding: 0.4rem 0.8rem;
      border-radius: 6px;
      font-size: 0.9rem;
    }}

    /* ── Category ── */
    .category-section {{ margin-bottom: 2.5rem; }}
    .category-heading {{
      font-size: 1.1rem;
      font-weight: 700;
      padding-bottom: 0.5rem;
      border-bottom: 3px solid;
      margin-bottom: 1rem;
      display: flex;
      align-items: center;
      gap: 0.4rem;
    }}
    .cat-icon {{ font-size: 1.2rem; }}

    /* ── Article card ── */
    .article-card {{
      display: flex;
      gap: 0.75rem;
      padding: 0.85rem 1rem;
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 10px;
      margin-bottom: 0.5rem;
      box-shadow: var(--shadow);
      transition: box-shadow 0.15s;
    }}
    .article-card:hover {{ box-shadow: 0 4px 12px rgba(0,0,0,0.1); }}

    .article-rank {{
      min-width: 28px;
      height: 28px;
      border-radius: 50%;
      background: var(--bg);
      border: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 0.75rem;
      font-weight: 600;
      color: var(--text-muted);
      flex-shrink: 0;
      margin-top: 2px;
    }}

    .article-body {{ flex: 1; min-width: 0; }}
    .article-title {{
      font-size: 0.95rem;
      font-weight: 600;
      color: var(--text);
      text-decoration: none;
      display: block;
      line-height: 1.4;
    }}
    .article-title:hover {{ text-decoration: underline; }}
    .article-desc {{
      font-size: 0.82rem;
      color: var(--text-muted);
      margin-top: 0.25rem;
      line-height: 1.5;
    }}
    .article-meta {{
      display: flex;
      gap: 0.75rem;
      font-size: 0.75rem;
      color: var(--text-muted);
      margin-top: 0.35rem;
    }}

    /* ── Footer ── */
    .site-footer {{
      text-align: center;
      padding: 2rem 1rem;
      font-size: 0.8rem;
      color: var(--text-muted);
      border-top: 1px solid var(--border);
    }}
  </style>
</head>
<body>

<header class="site-header">
  <div class="header-inner">
    <div class="site-title">📰 Daily News Digest</div>
    <div class="site-date">{today}</div>
  </div>
</header>

<nav class="nav-bar">
  <div class="nav-inner">{nav_html}</div>
</nav>

<main class="main">
  {cats_html if cats_html else '''
  <div class="empty-state">
    <h2>No news yet for today</h2>
    <p>Run the pipeline to fetch and rank today's articles.</p>
    <code>python scheduler.py --now</code>
  </div>
  '''}
</main>

<footer class="site-footer">
  Built with FastAPI · Updated daily at 5:00 AM IST
</footer>

</body>
</html>"""


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index():
    today = date.today().isoformat()
    data = get_top10_for_date(today)
    return HTMLResponse(_build_html(data, today))
