"""ZeiGames topic sitemap: per-topic last-modified times.

The sitemap (https://zeigames.com/sitemap.php) lists every forum topic with
``<lastmod>``. It is ~15 small XML files (~1.1 MB in total, sorted by topic id,
not by date), so reading all of it is far cheaper than the 4 MB game index.

It is used to (a) notice edits that do not rename a topic, e.g. a replaced
download link, and (b) let the hourly run exit early when nothing changed.
It also lists non-game topics, so it never decides what is *listed*; the
one-page game index stays authoritative for that.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime

from .config import ZEIGAMES_BASE
from .http import PoliteClient

log = logging.getLogger(__name__)

SITEMAP_INDEX_URL = f"{ZEIGAMES_BASE}/sitemap.php"
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_URL_RE = re.compile(
    r"<url>\s*<loc>\s*https://zeigames\.com/topic/(\d+)-[^<]*</loc>\s*<lastmod>\s*([^<\s]+)\s*</lastmod>",
)


def topic_sitemap_files(index_xml: str) -> list[str]:
    files = []
    for loc in _LOC_RE.findall(index_xml):
        loc = loc.replace("&amp;", "&")
        if "sitemap_content_forums_Topic" in loc and loc.startswith(ZEIGAMES_BASE + "/"):
            files.append(loc)
    return files


def parse_topic_sitemap(xml: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for tid, lastmod in _URL_RE.findall(xml):
        if parse_time(lastmod) is not None:
            out[int(tid)] = lastmod
    return out


def fetch_topic_lastmods(client: PoliteClient) -> dict[int, str]:
    files = topic_sitemap_files(client.get_text(SITEMAP_INDEX_URL))
    if not files:
        raise ValueError("sitemap index lists no topic sitemaps")
    lastmods: dict[int, str] = {}
    for url in files:
        lastmods.update(parse_topic_sitemap(client.get_text(url)))
    log.info("sitemap: %d topics from %d files", len(lastmods), len(files))
    return lastmods


def parse_time(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else None


def is_newer(lastmod: str | None, checked_at: str | None) -> bool:
    """True when the sitemap time is after our last successful check."""
    lm, ck = parse_time(lastmod), parse_time(checked_at)
    if lm is None:
        return False
    if ck is None:
        return True
    return lm > ck


def changed_topics(baseline: dict, lastmods: dict[int, str]) -> list[int]:
    """Topics worth a quick build: edited since checked, or new since last run.

    Unknown ids only count when newer than the catalogue itself, so non-game
    forum topics (never in the game index) trigger at most one build.
    """
    records = {g.get("topicId"): g for g in baseline.get("games") or []}
    last_run = baseline.get("scrapedAt") or baseline.get("finishedAt")
    changed = []
    for tid, lastmod in lastmods.items():
        rec = records.get(tid)
        if rec is not None:
            if is_newer(lastmod, rec.get("checkedAt")):
                changed.append(tid)
        elif is_newer(lastmod, last_run):
            changed.append(tid)
    return sorted(changed, reverse=True)
