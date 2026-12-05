"""Incremental, resumable, time-bounded catalogue maintenance.

Every run fetches the full one-page ZeiGames index (1 request) and compares it
with the previous catalogue (the committed one, or a newer checkpoint):

* topic no longer listed           -> removed (stale)
* topic new to the catalogue       -> scrape            (required)
* topic listing changed            -> re-scrape         (required)
  (URL slug, search text or name differ: ZeiGames renames topics on updates)
* earlier attempt failed           -> retry             (required)
* unchanged                        -> keep; the ``refresh`` oldest-checked
                                      ones are re-scraped to catch dead links

Work is ordered by priority (new, newest first) and bounded by ``max_topics``
and a wall-clock ``max_minutes`` budget. The catalogue is checkpointed every
``checkpoint_every`` topics, so an interrupted run resumes where it stopped.

The catalogue is *complete* only when every listed topic has a record and no
required work is left. Only a complete catalogue may be published.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from . import __version__
from .config import SOURCE_NAME, ZEIGAMES_INDEX_URL
from .hosters import HOSTER_PROVENANCE
from .http import BlockedError, FetchError, PoliteClient
from .scraper import scrape_topic
from .sitemap import is_newer
from .zeigames import IndexEntry, parse_index

log = logging.getLogger(__name__)

CATALOGUE_SCHEMA_VERSION = 2
# If the index suddenly lists far fewer topics than before, the page layout
# probably changed; refuse to delete most of the catalogue.
MIN_INDEX_RATIO = 0.5
MAX_ATTEMPTS = 3
_PERMANENT_RE = re.compile(r"HTTP 4(?!29)\d\d")


class IndexShrunkError(FetchError):
    pass


@dataclass(frozen=True)
class UpdateSettings:
    max_topics: int = 0          # 0 = no count limit
    max_minutes: float = 300.0   # stop starting new topics after this; 0 = no limit
    refresh: int = 150           # unchanged topics re-checked per run (oldest first)
    checkpoint_every: int = 25
    limit: int = 0               # dev only: restrict the index to newest N (never publishable)


@dataclass
class Plan:
    required: list[IndexEntry]   # new, changed, previously failed
    refresh: list[IndexEntry]    # unchanged, oldest-checked first
    removed: list[int]           # topic ids no longer in the index
    reasons: dict[int, str]


def fingerprint(entry: IndexEntry) -> str:
    return f"{entry.url}|{entry.search_text}|{entry.name}"


def plan_work(
    baseline: dict | None,
    entries: list[IndexEntry],
    refresh: int,
    sitemap: dict[int, str] | None = None,
) -> Plan:
    """``sitemap`` (topic id -> lastmod) marks topics edited since their last
    successful check as required, even when the listing did not change."""
    records = {g.get("topicId"): g for g in (baseline or {}).get("games") or []}
    listed = {e.topic_id for e in entries}
    sitemap = sitemap or {}
    new, changed, edited, failed, unchanged = [], [], [], [], []
    reasons: dict[int, str] = {}
    for e in entries:  # entries are newest-first
        rec = records.get(e.topic_id)
        if rec is None:
            new.append(e); reasons[e.topic_id] = "new"
        elif rec.get("indexFingerprint") != fingerprint(e):
            changed.append(e); reasons[e.topic_id] = "changed"
        elif _never_succeeded(rec) and not is_permanent_failure(rec) and rec.get("attempts", 0) < MAX_ATTEMPTS:
            failed.append(e); reasons[e.topic_id] = "retry"
        elif is_newer(sitemap.get(e.topic_id), rec.get("checkedAt")):
            edited.append(e); reasons[e.topic_id] = "edited"
        else:
            unchanged.append(e)
    failed.sort(key=lambda e: records[e.topic_id].get("attempts", 0))
    unchanged.sort(key=lambda e: (records[e.topic_id].get("checkedAt") or "", -e.topic_id))
    refresh_list = unchanged[: max(0, refresh)]
    for e in refresh_list:
        reasons[e.topic_id] = "refresh"
    removed = sorted(tid for tid in records if tid not in listed)
    return Plan(new + changed + edited + failed, refresh_list, removed, reasons)


def is_permanent_failure(rec: dict) -> bool:
    return any(_PERMANENT_RE.search(e) for e in rec.get("scrapeErrors") or [])


def _never_succeeded(rec: dict) -> bool:
    return bool(rec.get("scrapeErrors"))


def update_catalogue(
    client: PoliteClient,
    baseline: dict | None,
    settings: UpdateSettings,
    checkpoint: Callable[[dict], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sitemap: dict[int, str] | None = None,
) -> dict:
    started_iso = _now()
    started = clock()
    entries = parse_index(client.get_text(ZEIGAMES_INDEX_URL))
    if not entries:
        raise FetchError("ZeiGames index returned no game topics; page layout may have changed")
    previous_count = (baseline or {}).get("indexTopicCount") or 0
    if previous_count and len(entries) < previous_count * MIN_INDEX_RATIO:
        raise IndexShrunkError(
            f"index lists {len(entries)} topics, previously {previous_count}; refusing to drop records"
        )
    full_index_count = len(entries)
    if settings.limit > 0:
        entries = entries[: settings.limit]

    plan = plan_work(baseline, entries, settings.refresh, sitemap)
    records = {g["topicId"]: g for g in (baseline or {}).get("games") or [] if g.get("topicId") is not None}
    for tid in plan.removed:
        records.pop(tid, None)
    log.info(
        "index %d topics; required %d (new/changed/edited/retry), refresh %d, removed %d",
        len(entries), len(plan.required), len(plan.refresh), len(plan.removed),
    )

    queue = plan.required + plan.refresh
    done = 0
    stopped_reason = None
    catalogue = None
    for entry in queue:
        if settings.max_topics and done >= settings.max_topics:
            stopped_reason = f"max_topics={settings.max_topics} reached"
            break
        if settings.max_minutes and (clock() - started) >= settings.max_minutes * 60:
            stopped_reason = f"max_minutes={settings.max_minutes} reached"
            break
        reason = plan.reasons.get(entry.topic_id, "?")
        log.info("[%d/%d] %s topic %d %s", done + 1, len(queue), reason, entry.topic_id, entry.name)
        records[entry.topic_id] = _scrape_one(client, entry, records.get(entry.topic_id))
        done += 1
        if checkpoint and done % settings.checkpoint_every == 0:
            catalogue = _assemble(records, entries, full_index_count, settings, client, started_iso, done, plan, stopped_reason)
            checkpoint(catalogue)

    catalogue = _assemble(records, entries, full_index_count, settings, client, started_iso, done, plan, stopped_reason)
    if checkpoint:
        checkpoint(catalogue)
    return catalogue


def _scrape_one(client: PoliteClient, entry: IndexEntry, previous: dict | None) -> dict:
    now = _now()
    attempts = (previous or {}).get("attempts", 0) + 1
    try:
        record = scrape_topic(client, entry)
    except BlockedError:
        raise
    except FetchError as exc:
        log.warning("topic %d failed: %s", entry.topic_id, exc)
        if previous and not previous.get("scrapeErrors") and previous.get("indexFingerprint") == fingerprint(entry):
            # refresh failed: keep the last good data, note the error
            return {**previous, "lastRefreshError": str(exc), "lastAttemptAt": now}
        record = {
            "id": f"zeigames-{entry.topic_id}",
            "topicId": entry.topic_id,
            "topicUrl": entry.url,
            "name": entry.name or None,
            "containers": [],
            "scrapeErrors": [str(exc)],
        }
    else:
        if record.get("scrapeErrors"):
            log.warning("topic %d: %s", entry.topic_id, "; ".join(record["scrapeErrors"]))
        record["attempts"] = 0 if not record.get("scrapeErrors") else attempts
    record.setdefault("attempts", attempts)
    record["indexFingerprint"] = fingerprint(entry)
    record["checkedAt"] = now
    record["lastAttemptAt"] = now
    return record


def _assemble(records, entries, full_index_count, settings, client, started_iso, done, plan, stopped_reason) -> dict:
    listed = [e.topic_id for e in entries]
    fp = {e.topic_id: fingerprint(e) for e in entries}
    games = [records[t] for t in listed if t in records]
    blocking, failing = [], []
    for t in listed:
        rec = records.get(t)
        if rec is None or rec.get("indexFingerprint") != fp[t]:
            blocking.append(t)
        elif rec.get("scrapeErrors"):
            # A dead page (HTTP 4xx) or a topic that failed MAX_ATTEMPTS runs in
            # a row counts as covered (it is rejected at conversion), so one
            # broken topic cannot block publishing forever.
            if is_permanent_failure(rec) or rec.get("attempts", 0) >= MAX_ATTEMPTS:
                failing.append(t)
            else:
                blocking.append(t)
    complete = not blocking and settings.limit == 0
    return {
        "schemaVersion": CATALOGUE_SCHEMA_VERSION,
        "source": SOURCE_NAME,
        "generator": f"hydra_sources {__version__}",
        "scrapedAt": started_iso,
        "finishedAt": _now(),
        "indexUrl": ZEIGAMES_INDEX_URL,
        "indexTopicCount": full_index_count,
        "scrapeLimit": settings.limit,
        "requestCount": client.request_count,
        "hosterPolicy": HOSTER_PROVENANCE,
        "coverage": {
            "listed": len(listed),
            "recorded": len(games),
            "pending": len(blocking),
            "failingTopics": len(failing),
            "complete": complete,
        },
        "lastRun": {
            "scraped": done,
            "required": len(plan.required),
            "refreshPlanned": len(plan.refresh),
            "removed": plan.removed,
            "stoppedEarly": stopped_reason,
        },
        "games": games,
    }


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
