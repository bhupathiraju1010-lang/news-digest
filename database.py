"""
database.py – SQLite schema and helpers.

Tables
──────
articles      raw staging area; cleared after each daily run
daily_top10   final ranked results served by the API
"""

import sqlite3
import json
import logging
from datetime import date
from contextlib import contextmanager
from config import DB_PATH

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
#  Connection helper
# ─────────────────────────────────────────────

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ─────────────────────────────────────────────
#  Schema creation
# ─────────────────────────────────────────────

def init_db():
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS articles (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT NOT NULL,
                url         TEXT UNIQUE NOT NULL,
                description TEXT,
                body        TEXT,
                source      TEXT,
                category    TEXT,
                published   TEXT,
                score       REAL DEFAULT 0,
                embedding   TEXT,          -- JSON-encoded list of floats
                fetched_at  TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS daily_top10 (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date    TEXT NOT NULL,
                category    TEXT NOT NULL,
                rank        INTEGER NOT NULL,
                title       TEXT NOT NULL,
                url         TEXT NOT NULL,
                description TEXT,
                source      TEXT,
                published   TEXT,
                score       REAL,
                UNIQUE(run_date, category, rank)
            );

            CREATE TABLE IF NOT EXISTS seen_urls (
                url         TEXT PRIMARY KEY,
                first_seen  TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_articles_category ON articles(category);
            CREATE INDEX IF NOT EXISTS idx_daily_date        ON daily_top10(run_date);
            CREATE INDEX IF NOT EXISTS idx_daily_cat         ON daily_top10(category);
        """)
    logger.info("Database initialised at %s", DB_PATH)


# ─────────────────────────────────────────────
#  Article writes
# ─────────────────────────────────────────────

def upsert_articles(articles: list[dict]):
    """Insert articles; skip URLs we have seen before."""
    inserted = 0
    with get_conn() as conn:
        for art in articles:
            try:
                conn.execute("""
                    INSERT OR IGNORE INTO articles
                        (title, url, description, body, source, category, published, embedding)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    art.get("title", "")[:500],
                    art["url"],
                    art.get("description", "")[:1000],
                    art.get("body", ""),
                    art.get("source", ""),
                    art.get("category", ""),
                    art.get("published", ""),
                    json.dumps(art["embedding"]) if art.get("embedding") else None,
                ))
                conn.execute(
                    "INSERT OR IGNORE INTO seen_urls (url) VALUES (?)",
                    (art["url"],)
                )
                inserted += 1
            except Exception as exc:
                logger.warning("Skipping article %s: %s", art.get("url"), exc)
    logger.info("Upserted %d articles", inserted)


def update_score(url: str, score: float):
    with get_conn() as conn:
        conn.execute("UPDATE articles SET score=? WHERE url=?", (score, url))


def update_embedding(url: str, embedding: list[float]):
    with get_conn() as conn:
        conn.execute(
            "UPDATE articles SET embedding=? WHERE url=?",
            (json.dumps(embedding), url)
        )


# ─────────────────────────────────────────────
#  Staging reads
# ─────────────────────────────────────────────

def get_articles_by_category(category: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM articles WHERE category=? ORDER BY score DESC",
            (category,)
        ).fetchall()
    result = []
    for row in rows:
        d = dict(row)
        if d.get("embedding"):
            d["embedding"] = json.loads(d["embedding"])
        result.append(d)
    return result


def get_all_staged_articles() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM articles").fetchall()
    result = []
    for row in rows:
        d = dict(row)
        if d.get("embedding"):
            d["embedding"] = json.loads(d["embedding"])
        result.append(d)
    return result


def is_url_seen(url: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM seen_urls WHERE url=?", (url,)
        ).fetchone()
    return row is not None


# ─────────────────────────────────────────────
#  Daily top-10 writes / reads
# ─────────────────────────────────────────────

def save_top10(run_date: str, category: str, articles: list[dict]):
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM daily_top10 WHERE run_date=? AND category=?",
            (run_date, category)
        )
        for rank, art in enumerate(articles, start=1):
            conn.execute("""
                INSERT OR REPLACE INTO daily_top10
                    (run_date, category, rank, title, url, description, source, published, score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                run_date,
                category,
                rank,
                art.get("title", ""),
                art.get("url", ""),
                art.get("description", ""),
                art.get("source", ""),
                art.get("published", ""),
                art.get("score", 0),
            ))


def get_top10_for_date(run_date: str) -> dict[str, list[dict]]:
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT * FROM daily_top10
            WHERE run_date=?
            ORDER BY category, rank
        """, (run_date,)).fetchall()
    result: dict[str, list] = {}
    for row in rows:
        d = dict(row)
        result.setdefault(d["category"], []).append(d)
    return result


def clear_staging():
    """Wipe the staging table after a successful run."""
    with get_conn() as conn:
        conn.execute("DELETE FROM articles")
    logger.info("Staging table cleared")
