# newsbot/scheduler.py
import logging
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger

from .scraper import fetch_kitco_news
from .compare import get_new_items
from .deepseek import get_structured_analysis
from .telegram_sender import (
    send_to_unbiased_group,
    send_to_biased_group_summary,
    send_to_biased_group_article,
    send_biased_analysis_to_topics
)
from .config import TARGET_ASSETS

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def process_cycle():
    """
    Main workflow executed every 10 minutes:

    1. Scrape news
    2. Detect new items
    3. For each:
        - DeepSeek analysis
        - Unbiased summary
        - Biased summary
        - Biased article
        - Topic messages
    """
    logger.info("==== Starting scrape cycle ====")

    try:
        # Kitco: limit 5 as requested; run headless
        fetch_kitco_news(limit=2, headless=True)
    except Exception:
        logger.exception("Scraper failed")

    try:
        new_items = get_new_items()
    except Exception:
        logger.exception("Compare failed")
        new_items = []

    if not new_items:
        logger.info("No new news this cycle.")
        return

    logger.info("Processing %d new items...", len(new_items))

    for item in new_items:
        title = item.get("title", "")
        source_text = item.get("source_text", "Source")
        source_url = item.get("source_url", "")

        # DeepSeek structured analysis
        try:
            analysis = get_structured_analysis(
                headline=title,
                assets=TARGET_ASSETS,
                link=source_url
            )
        except Exception:
            logger.exception("DeepSeek failed")
            analysis = {
                "headline": title,
                "news_source": source_url,
                "summary": "",
                "biased_analysis": {"article": "", "conclusion": ""},
                "forecasted_impact": []
            }

        # Extract final fields
        summary = analysis.get("summary", "")
        article = analysis.get("biased_analysis", {}).get("article", "")
        conclusion = analysis.get("biased_analysis", {}).get("conclusion", "")

        # 1) Unbiased: summary only
        send_to_unbiased_group(
            title=title,
            source_text=source_text,
            source_url=source_url,
            summary=summary
        )

        # 2) Biased: summary (kept commented as in original)
        """send_to_biased_group_summary(
            title=title,
            source_text=source_text,
            source_url=source_url,
            summary=summary
        )"""

        # 3) Biased: article + conclusion (kept commented as in original)
        """send_to_biased_group_article(
            title=title,
            source_text=source_text,
            source_url=source_url,
            article=article,
            conclusion=conclusion
        )"""

        # 4) Topic messages
        send_biased_analysis_to_topics(analysis)

    logger.info("==== Cycle complete. Processed %d items ====", len(new_items))


def start_scheduler():
    scheduler = BlockingScheduler(timezone="Asia/Kolkata")

    # Run every 10 minutes
    scheduler.add_job(
        process_cycle,
        trigger=IntervalTrigger(minutes=10),
        id="kitco_news_cycle",
        replace_existing=True
    )

    logger.info("Running initial cycle now...")
    process_cycle()

    logger.info("Scheduler started (interval = 10 minutes)")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")
