"""
scheduler.py – Wires ingestion + processing + DB writes into one daily job.

Run this file directly to start the scheduler process:
    python scheduler.py

Or call run_pipeline() once immediately (useful for testing):
    python scheduler.py --now
"""

import logging
import sys
from datetime import date

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config import RUN_HOUR, RUN_MINUTE
from database import init_db, upsert_articles, save_top10, clear_staging
from ingestion import ingest_all
from processor import process

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s – %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def run_pipeline():
    """Execute the full ingest → process → save pipeline."""
    today = date.today().isoformat()
    logger.info("═══════════════════════════════════════")
    logger.info("Pipeline starting for %s", today)
    logger.info("═══════════════════════════════════════")

    try:
        # 1. Ingest
        raw_articles = ingest_all()
        if not raw_articles:
            logger.warning("No articles ingested – aborting pipeline")
            return

        # 2. Save to staging so processor can look up DB-level dedup
        upsert_articles(raw_articles)

        # 3. Process
        top10_by_cat = process(raw_articles)

        # 4. Persist ranked results
        for category, articles in top10_by_cat.items():
            save_top10(today, category, articles)
            logger.info("Saved %d articles for [%s]", len(articles), category)

        # 5. Clear staging table (keep seen_urls for cross-run dedup)
        clear_staging()

        logger.info("Pipeline complete ✓  Run date: %s", today)

    except Exception as exc:
        logger.exception("Pipeline failed: %s", exc)
        raise


def start_scheduler():
    scheduler = BlockingScheduler(timezone="Asia/Kolkata")
    scheduler.add_job(
        run_pipeline,
        trigger=CronTrigger(hour=RUN_HOUR, minute=RUN_MINUTE),
        id="daily_news_pipeline",
        name="Daily news pipeline",
        misfire_grace_time=3600,   # run even if missed by up to 1 hour
        coalesce=True,
    )
    logger.info(
        "Scheduler started – pipeline runs daily at %02d:%02d IST",
        RUN_HOUR, RUN_MINUTE,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    init_db()
    if "--now" in sys.argv:
        # Useful for first-run / testing: run the pipeline immediately
        logger.info("Running pipeline immediately (--now flag detected)")
        run_pipeline()
    else:
        start_scheduler()
