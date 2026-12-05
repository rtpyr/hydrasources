"""Scrape one ZeiGames topic (page + ZeiLink containers) into a catalogue record.

Run-level orchestration (index, planning, budgets, checkpoints) lives in
incremental.py.
"""

from __future__ import annotations

import logging

from .http import BlockedError, FetchError, PoliteClient
from .zeigames import parse_topic
from .zeilink import container_api_url, container_slug, parse_container

log = logging.getLogger(__name__)


def scrape_topic(client: PoliteClient, entry) -> dict:
    topic = parse_topic(client.get_text(entry.url), entry.url)
    errors: list[str] = []
    if not topic["name"] and entry.name:
        topic["name"] = entry.name
    containers = []
    for url in topic.pop("containers"):
        slug = container_slug(url)
        try:
            data = client.get_json(container_api_url(slug))
        except BlockedError:
            raise
        except FetchError as exc:
            errors.append(f"container {url}: {exc}")
            containers.append({"url": url, "error": str(exc), "mirrors": []})
            continue
        containers.append(parse_container(data, url))
    record = {"id": f"zeigames-{entry.topic_id}", **topic, "containers": containers}
    record["scrapeErrors"] = errors
    return record
