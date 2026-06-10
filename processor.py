"""
processor.py – Categorisation, deduplication, and ranking.

Pipeline
────────
1. Classify / confirm category using zero-shot NLI classifier (local, free).
2. Generate sentence embeddings for all article titles+descriptions.
3. Run cosine-similarity deduplication: keep the highest-reputation article
   from each cluster of near-duplicates.
4. Score every surviving article with the time-decay formula.
5. Return top-N per category.
"""

import logging
import math
from datetime import datetime, timezone

import numpy as np

from config import (
    CATEGORIES,
    SIMILARITY_THRESHOLD,
    TIME_DECAY_GAMMA,
    TOP_N,
    SOURCE_REPUTATION,
)

logger = logging.getLogger(__name__)

# ── Optional heavy deps (degrade gracefully if missing) ──────────────────────

try:
    from sentence_transformers import SentenceTransformer
    _embed_model = SentenceTransformer("all-MiniLM-L6-v2")
    EMBEDDINGS_AVAILABLE = True
    logger.info("SentenceTransformer loaded: all-MiniLM-L6-v2")
except ImportError:
    EMBEDDINGS_AVAILABLE = False
    logger.warning("sentence-transformers not installed – deduplication disabled")

try:
    from transformers import pipeline as hf_pipeline
    _zero_shot = hf_pipeline(
        "zero-shot-classification",
        model="facebook/bart-large-mnli",
        device=-1,           # CPU
    )
    ZERO_SHOT_AVAILABLE = True
    logger.info("Zero-shot classifier loaded")
except ImportError:
    ZERO_SHOT_AVAILABLE = False
    logger.warning("transformers not installed – skipping AI re-categorisation")


# ─────────────────────────────────────────────
#  1. Categorisation
# ─────────────────────────────────────────────

_CATEGORY_LABELS = {
    "national":      "national India news politics government",
    "international": "world international global news foreign",
    "business":      "business economy markets finance stocks",
    "entertainment": "entertainment movies music celebrity Bollywood",
    "sports":        "sports cricket football IPL Olympics",
    "lifestyle":     "lifestyle travel food fashion culture",
    "health":        "health medicine fitness wellness disease",
}


def _source_rep(source: str) -> int:
    for key, score in SOURCE_REPUTATION.items():
        if key in (source or "").lower():
            return score
    return SOURCE_REPUTATION["default"]


def classify_articles(articles: list[dict]) -> list[dict]:
    """
    If the article already has a valid category (from ingestion), keep it.
    Otherwise use zero-shot classification to assign one.
    Falls back to keyword matching if the model isn't available.
    """
    needs_classification = [a for a in articles if a.get("category") not in CATEGORIES]

    if not needs_classification:
        return articles

    logger.info("Classifying %d uncategorised articles…", len(needs_classification))

    if ZERO_SHOT_AVAILABLE:
        labels = list(_CATEGORY_LABELS.values())
        label_to_cat = {v: k for k, v in _CATEGORY_LABELS.items()}
        for art in needs_classification:
            text = f"{art['title']}. {art.get('description', '')}"[:512]
            try:
                result = _zero_shot(text, list(_CATEGORY_LABELS.keys()))
                art["category"] = result["labels"][0]
            except Exception as exc:
                logger.debug("Zero-shot failed for '%s': %s", art["title"][:50], exc)
                art["category"] = _keyword_category(art)
    else:
        for art in needs_classification:
            art["category"] = _keyword_category(art)

    return articles


def _keyword_category(art: dict) -> str:
    """Simple keyword fallback categoriser."""
    text = (art.get("title", "") + " " + art.get("description", "")).lower()
    rules = {
        "sports":        ["cricket", "football", "ipl", "match", "score", "tournament", "olympic"],
        "health":        ["health", "doctor", "hospital", "vaccine", "disease", "fitness", "wellness"],
        "business":      ["market", "stock", "economy", "gdp", "startup", "rupee", "rbi", "trade"],
        "entertainment": ["movie", "film", "bollywood", "actor", "music", "celebrity", "award"],
        "lifestyle":     ["travel", "food", "fashion", "recipe", "culture", "style"],
        "international": ["global", "world", "foreign", "un ", "nato", "war", "treaty"],
        "national":      ["india", "parliament", "modi", "government", "election", "state"],
    }
    for cat, keywords in rules.items():
        if any(kw in text for kw in keywords):
            return cat
    return "national"  # default


# ─────────────────────────────────────────────
#  2. Embeddings
# ─────────────────────────────────────────────

def embed_articles(articles: list[dict]) -> list[dict]:
    """Add an embedding vector to each article."""
    if not EMBEDDINGS_AVAILABLE:
        for art in articles:
            art["embedding"] = []
        return articles

    texts = [
        f"{art['title']}. {art.get('description', '')}"[:512]
        for art in articles
    ]
    logger.info("Embedding %d articles…", len(texts))
    embeddings = _embed_model.encode(texts, batch_size=64, show_progress_bar=False)
    for art, emb in zip(articles, embeddings):
        art["embedding"] = emb.tolist()
    return articles


# ─────────────────────────────────────────────
#  3. Deduplication
# ─────────────────────────────────────────────

def _cosine_sim(a: list, b: list) -> float:
    a, b = np.array(a), np.array(b)
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def deduplicate(articles: list[dict]) -> list[dict]:
    """
    Cluster near-duplicate articles by cosine similarity.
    Keep the article with the highest source reputation from each cluster.
    Falls back to simple title-word-overlap if embeddings aren't available.
    """
    if not articles:
        return []

    if not EMBEDDINGS_AVAILABLE or not articles[0].get("embedding"):
        return _dedup_keyword(articles)

    n = len(articles)
    merged = [False] * n
    keep: list[dict] = []

    for i in range(n):
        if merged[i]:
            continue
        cluster = [i]
        for j in range(i + 1, n):
            if merged[j]:
                continue
            sim = _cosine_sim(articles[i]["embedding"], articles[j]["embedding"])
            if sim >= SIMILARITY_THRESHOLD:
                cluster.append(j)
                merged[j] = True

        # Pick best article in cluster by source reputation
        best = max(cluster, key=lambda idx: _source_rep(articles[idx]["source"]))
        keep.append(articles[best])
        merged[i] = True

    logger.info("Dedup: %d → %d articles", n, len(keep))
    return keep


def _dedup_keyword(articles: list[dict]) -> list[dict]:
    """Fallback: deduplicate by title word-overlap."""
    def _sig(title: str) -> frozenset:
        return frozenset(title.lower().split())

    seen: list[frozenset] = []
    keep: list[dict] = []
    for art in articles:
        sig = _sig(art["title"])
        if not any(len(sig & s) / max(len(sig | s), 1) > 0.6 for s in seen):
            seen.append(sig)
            keep.append(art)
    return keep


# ─────────────────────────────────────────────
#  4. Scoring (time-decay formula)
# ─────────────────────────────────────────────

def _age_hours(published: str) -> float:
    """Return article age in hours (capped at 168 = 7 days)."""
    try:
        pub = datetime.fromisoformat(published.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - pub
        hours = delta.total_seconds() / 3600
        return max(1.0, min(hours, 168.0))
    except Exception:
        return 24.0


def _buzz_factor(art: dict) -> float:
    """
    Keyword buzz: count how many 'trending' signals are in the text.
    Simple heuristic – replace with a proper trend API if desired.
    """
    buzz_words = {
        "breaking": 3, "exclusive": 2, "urgent": 2,
        "latest": 1, "update": 1, "live": 2,
        "top": 1, "major": 1, "new": 0.5,
    }
    text = (art.get("title", "") + " " + art.get("description", "")).lower()
    return 1.0 + sum(v for kw, v in buzz_words.items() if kw in text)


def score_article(art: dict) -> float:
    """
    Score = (reputation + buzz) / age^γ
    """
    rep = _source_rep(art["source"])
    buzz = _buzz_factor(art)
    age = _age_hours(art.get("published", ""))
    score = (rep + buzz) / (age ** TIME_DECAY_GAMMA)
    return round(score, 6)


def score_articles(articles: list[dict]) -> list[dict]:
    for art in articles:
        art["score"] = score_article(art)
    return articles


# ─────────────────────────────────────────────
#  5. Top-N selection
# ─────────────────────────────────────────────

def select_top_n(articles: list[dict]) -> dict[str, list[dict]]:
    """Return a dict {category: [top-N articles sorted by score desc]}."""
    by_cat: dict[str, list[dict]] = {cat: [] for cat in CATEGORIES}
    for art in articles:
        cat = art.get("category")
        if cat in by_cat:
            by_cat[cat].append(art)

    result = {}
    for cat, arts in by_cat.items():
        sorted_arts = sorted(arts, key=lambda a: a.get("score", 0), reverse=True)
        result[cat] = sorted_arts[:TOP_N]
        logger.info("Top-%d [%s]: selected from %d candidates", TOP_N, cat, len(arts))
    return result


# ─────────────────────────────────────────────
#  Main entry point
# ─────────────────────────────────────────────

def process(articles: list[dict]) -> dict[str, list[dict]]:
    """
    Full processing pipeline.
    Input:  raw article dicts from ingestion
    Output: {category: [top-10 article dicts]}
    """
    logger.info("Processing %d raw articles…", len(articles))
    articles = classify_articles(articles)
    articles = embed_articles(articles)
    articles = deduplicate(articles)
    articles = score_articles(articles)
    return select_top_n(articles)
