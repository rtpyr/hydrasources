import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
HARMA_URL = "https://zeigames.com/topic/12780-harma-free-download-v07310/"


@pytest.fixture
def fixture_text():
    return lambda name: (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture
def harma_container():
    return json.loads((FIXTURES / "zeilink_harma.json").read_text(encoding="utf-8"))


def make_record(n: int, **overrides) -> dict:
    """A catalogue record with one supported single-file mirror."""
    record = {
        "id": f"zeigames-{n}",
        "topicId": n,
        "topicUrl": f"https://zeigames.com/topic/{n}-game-{n}/",
        "name": f"Game {n}",
        "versionLabel": f"v1.{n}",
        "version": f"v1.{n}",
        "description": "desc",
        "pageFileSize": "1 GB",
        "datePublished": f"2026-11-{(n % 28) + 1:02d}T10:00:00+00:00",
        "containers": [
            {
                "url": f"https://zeilink.net/c/c{n}",
                "error": None,
                "mirrors": [
                    {
                        "hoster": "vikingfile",
                        "hosterName": "Vikingfile",
                        "parts": [
                            {"url": f"https://vikingfile.com/f/file{n}", "fileSize": "1.5 GB",
                             "active": True, "hydraHoster": "VikingFile"}
                        ],
                    }
                ],
            }
        ],
        "scrapeErrors": [],
    }
    record.update(overrides)
    return record


def make_catalogue(n: int, complete: bool = True) -> dict:
    return {
        "finishedAt": "2026-12-05T00:00:00Z",
        "coverage": {"listed": n, "recorded": n, "pending": 0, "failingTopics": 0, "complete": complete},
        "games": [make_record(i) for i in range(1, n + 1)],
    }
