# newsbot/telegram_sender.py
import requests
import re
import logging
from typing import Optional
from .config import TELEGRAM_TOKEN, UNBIASED_GROUP_ID, BIASED_GROUP_ID, ASSET_TOPICS

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

BASE_TELEGRAM_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

# Characters that need escaping in MarkdownV2 text (except URL)
_MD_V2_SPECIALS = r'_*[]()~`>#+\-=|{}.!'


def escape_md_v2(text: str) -> str:
    """
    Escape text for Telegram MarkdownV2 except we DO NOT escape URLs.
    This escapes the special MarkdownV2 characters in 'text'.
    """
    if not text:
        return ""
    # Backslash-escape each special character
    return re.sub(r'([_\*\[\]\(\)~`>#+\-=|{}\.!])', r'\\\1', text)


def _send_message(chat_id: int, text: str, topic_id: Optional[int] = None) -> bool:
    """
    Send message to chat (group). topic_id maps to message_thread_id when present.
    Returns True on success.
    """
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "MarkdownV2",
        "disable_web_page_preview": False
    }
    if topic_id:
        payload["message_thread_id"] = int(topic_id)
    try:
        resp = requests.post(f"{BASE_TELEGRAM_URL}/sendMessage", data=payload, timeout=15)
        if resp.status_code != 200:
            logger.warning("Telegram send failed: %s -> %s", resp.status_code, resp.text[:400])
            return False
        return True
    except Exception:
        logger.exception("Telegram send exception")
        return False


def _make_clickable_source(source_text: str, source_url: str) -> str:
    """
    Returns MarkdownV2 clickable link like: [SourceText](https://...)
    Escapes the display text but not the URL.
    """
    display = escape_md_v2(source_text or "Source")
    url = source_url or ""
    # Telegram expects the URL to be unescaped inside the parentheses
    return f"[{display}]({url})" if url else escape_md_v2(source_text or "Source")


def send_to_unbiased_group(title: str, source_text: str, source_url: str, summary: str):
    """
    Sends a single message to unbiased group: Title, clickable source, summary
    """
    title_md = escape_md_v2(title or "No title")
    source_md = _make_clickable_source(source_text or "ForexFactory", source_url or "")
    summary_md = escape_md_v2(summary or "No summary available")
    msg = f"📰 *{title_md}*\n🔗 {source_md}\n\n📌 {summary_md}"
    ok = _send_message(UNBIASED_GROUP_ID, msg)
    if not ok:
        logger.warning("Failed to send unbiased message for title: %s", title)


def send_to_biased_group_summary(title: str, source_text: str, source_url: str, summary: str):
    """
    Sends the summary message to biased main group (first message).
    """
    title_md = escape_md_v2(title or "No title")
    source_md = _make_clickable_source(source_text or "ForexFactory", source_url or "")
    summary_md = escape_md_v2(summary or "No summary available")
    msg = f"📰 *{title_md}*\n🔗 {source_md}\n\n📌 {summary_md}"
    ok = _send_message(BIASED_GROUP_ID, msg)
    if not ok:
        logger.warning("Failed to send biased-group summary for title: %s", title)


def send_to_biased_group_article(title: str, source_text: str, source_url: str, article: str, conclusion: str):
    """
    Sends the biased article + conclusion to biased main group (second message).
    """
    title_md = escape_md_v2(title or "No title")
    source_md = _make_clickable_source(source_text or "ForexFactory", source_url or "")
    article_md = escape_md_v2(article or "No article")
    conclusion_md = escape_md_v2(conclusion or "No conclusion")
    msg = (
        f"📰 *{title_md}*\n🔗 {source_md}\n\n"
        f"📊 {article_md}\n\n"
        f"👉 {conclusion_md}"
    )
    ok = _send_message(BIASED_GROUP_ID, msg)
    if not ok:
        logger.warning("Failed to send biased-group article for title: %s", title)


"""def send_biased_analysis_to_topics(analysis: dict):
    
    Send long, detailed messages to asset topics for Positive/Negative impacts only.
    Each impacted asset will receive a message posted to the topic mapped in ASSET_TOPICS.
    Message includes: title, clickable source, summary, biased article, conclusion, impact, reasoning.
    
    if not analysis:
        return

    title = analysis.get("headline", "No title")
    source = analysis.get("news_source", "")
    # if source is a JSON object or contains markdown-like, keep raw URL if present
    source_text = ""
    source_url = ""
    # attempt to parse if source was stored as "[site](url)" or similar
    try:
        # if analysis uses dict-like news_source, handle gracefully
        if isinstance(source, dict):
            source_text = source.get("text", "Source")
            source_url = source.get("url", "")
        else:
            source_url = source or ""
            # keep source_text from analysis if present elsewhere
            source_text = analysis.get("source_text") or analysis.get("news_source") or "Source"
    except Exception:
        source_text = "Source"
        source_url = source or ""

    summary = analysis.get("summary", "")
    biased_article = analysis.get("biased_analysis", {}).get("article", "")
    conclusion = analysis.get("biased_analysis", {}).get("conclusion", "")
    impacts = analysis.get("forecasted_impact", []) or []

    title_md = escape_md_v2(title)
    source_md = _make_clickable_source(source_text, source_url)

    for impact in impacts:
        asset = impact.get("asset")
        impact_val = impact.get("impact", "")
        reasoning = impact.get("reasoning", "")
        if not asset or impact_val not in ["Positive", "Negative"]:
            continue  # skip Neutral or malformed

        topic_id = ASSET_TOPICS.get(asset)
        if not topic_id:
            logger.debug("No topic mapping for asset %s; skipping topic send.", asset)
            continue

        # Build message (long format)
        msg = (
            f"*{title_md}*\n"
            f"🔗 {source_md}\n\n"
            f"📌 {escape_md_v2(summary)}\n\n"
            f"📊 {escape_md_v2(biased_article)}\n\n"
            f"👉 {escape_md_v2(conclusion)}\n\n"
            f"Impact on *{escape_md_v2(asset)}*: *{escape_md_v2(impact_val)}*\n"
            f"Reasoning: {escape_md_v2(reasoning)}"
        )
        ok = _send_message(BIASED_GROUP_ID, msg, topic_id=topic_id)
        if not ok:
            logger.warning("Failed to send topic message for asset %s (topic %s)", asset, topic_id)"""
            
            

def send_biased_analysis_to_topics(analysis: dict):
    """
    Send long, detailed messages to asset topics for Positive/Negative impacts only.
    Correctly displays clickable source link.
    """
    if not analysis:
        return

    title = analysis.get("headline", "No title")

    # FIX: get proper source_text + source_url
    source_text = analysis.get("source_text") or "Click for Source"
    source_url = analysis.get("news_source") or ""

    summary = analysis.get("summary", "")
    biased_article = analysis.get("biased_analysis", {}).get("article", "")
    conclusion = analysis.get("biased_analysis", {}).get("conclusion", "")
    impacts = analysis.get("forecasted_impact", []) or []

    # Markdown escaping
    title_md = escape_md_v2(title)
    source_md = _make_clickable_source(source_text, source_url)
    summary_md = escape_md_v2(summary)
    article_md = escape_md_v2(biased_article)
    conclusion_md = escape_md_v2(conclusion)

    for impact in impacts:
        asset = impact.get("asset")
        impact_val = impact.get("impact", "")
        reasoning = impact.get("reasoning", "")

        if not asset or impact_val not in ["Positive", "Negative"]:
            continue

        topic_id = ASSET_TOPICS.get(asset)
        if not topic_id:
            continue

        # long, final message
        msg = (
            f"*{title_md}*\n"
            f"🔗 {source_md}\n\n"
            f"📌 {summary_md}\n\n"
            f"📊 {article_md}\n\n"
            f"👉 {conclusion_md}\n\n"
            f"Impact on *{escape_md_v2(asset)}*: *{escape_md_v2(impact_val)}*\n"
            f"Reasoning: {escape_md_v2(reasoning)}"
        )

        ok = _send_message(BIASED_GROUP_ID, msg, topic_id=topic_id)

        if not ok:
            logger.warning("❌ Failed to send topic message to asset %s (topic %s)", asset, topic_id)
                
            
