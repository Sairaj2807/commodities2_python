# newsbot/scraper.py
import json
import logging
import os
from datetime import datetime
import pytz
from bs4 import BeautifulSoup

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from .config import KITCO_URL, KITCO_BASE, NEWS_FILE

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _make_driver(headless=True):
    options = Options()
    # Modern headless flag; fall back to legacy when not supported
    if headless:
        try:
            options.add_argument("--headless=new")
        except Exception:
            options.add_argument("--headless")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--log-level=3")
    options.add_argument(
        "user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
    )
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    return driver


def _absolute_url(href: str) -> str:
    """Return absolute URL for kitco if relative provided."""
    if not href:
        return ""
    if href.startswith("http://") or href.startswith("https://"):
        return href
    if href.startswith("/"):
        return KITCO_BASE + href
    return KITCO_BASE + "/" + href.lstrip("/")


def fetch_kitco_news(limit: int = 2, headless: bool = True) -> list:
    """
    Scrape top news from Kitco (home page). Returns list of items:
    {title, source_text, source_url}

    Writes same NEWS_FILE payload format as previous scraper.
    """
    driver = None
    news_list = []
    try:
        driver = _make_driver(headless=headless)
        logger.info("Loading Kitco homepage...")
        driver.get(KITCO_URL)

        # Wait for main content to appear (give up after 15s and parse fallback)
        try:
            WebDriverWait(driver, 15).until(
                EC.presence_of_all_elements_located((By.CSS_SELECTOR, "div.flex.items-center"))
            )
        except Exception:
            logger.debug("Timed out waiting for kitco elements - will parse page source fallback.")

        html = driver.page_source
        soup = BeautifulSoup(html, "lxml")

        # Kitco's homepage uses multiple blocks. We look for the pattern given:
        # <div class="flex items-center"> <a ... href="/news/..."><h3>Title</h3></a> ...
        blocks = soup.select("div.flex.items-center")
        count = 0
        for block in blocks:
            if count >= limit:
                break
            try:
                a = block.find("a", href=True)
                if not a:
                    continue

                # Prefer the <h3> text inside the a tag; fallback to a.text
                h3 = a.find("h3")
                title = h3.get_text(strip=True) if h3 else a.get_text(strip=True)

                href = a.get("href", "").strip()
                source_url = _absolute_url(href)

                # Some blocks may include source text (author/site); try to find it
                source_text = None
                # Check for a sibling or descendant that looks like source/author
                caption = block.find(class_="caption") or block.find(class_="byline") or block.find("p")
                if caption:
                    source_text = caption.get_text(strip=True)
                if not source_text:
                    source_text = "Kitco"

                if title and source_url:
                    item = {
                        "title": title,
                        "source_text": source_text,
                        "source_url": source_url
                    }
                    news_list.append(item)
                    count += 1
            except Exception as e:
                logger.exception("Skipping a Kitco block due to error: %s", e)
                continue

        # As a safety: if we found < limit items, try other anchors with h3 globally
        if len(news_list) < limit:
            logger.debug("Found %d items; attempting fallback selector for h3 anchors...", len(news_list))
            anchors = soup.select("a:has(h3)")
            for a in anchors:
                if len(news_list) >= limit:
                    break
                try:
                    title = a.get_text(strip=True)
                    href = a.get("href", "").strip()
                    source_url = _absolute_url(href)
                    if title and source_url:
                        # avoid duplicates by title
                        if not any(n["title"].strip().casefold() == title.strip().casefold() for n in news_list):
                            news_list.append({
                                "title": title,
                                "source_text": "Kitco",
                                "source_url": source_url
                            })
                except Exception:
                    continue

        now = datetime.now(pytz.timezone("Asia/Kolkata"))
        curr_date = now.strftime("%d-%m-%Y")
        curr_time = now.strftime("%H:%M:%S")

        payload = {
            "scraped_on_date": curr_date,
            "scraped_on_time": curr_time,
            "total_news": len(news_list),
            "news": news_list
        }

        # ensure directory exists
        dirname = os.path.dirname(NEWS_FILE)
        if dirname and not os.path.exists(dirname):
            os.makedirs(dirname, exist_ok=True)

        with open(NEWS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=4)

        logger.info("Scraped %d Kitco news items.", len(news_list))
        return news_list

    except Exception as e:
        logger.exception("Fatal Kitco scrape error: %s", e)
        return []
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
