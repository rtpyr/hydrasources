"""Project-wide settings. Everything tunable lives here or on the CLI."""

from __future__ import annotations

from dataclasses import dataclass

from . import __version__

SOURCE_NAME = "ZeiGames"

ZEIGAMES_BASE = "https://zeigames.com"
ZEIGAMES_INDEX_URL = f"{ZEIGAMES_BASE}/all-games/"
ZEILINK_BASE = "https://zeilink.net"
ZEILINK_CONTAINER_API = f"{ZEILINK_BASE}/api/public/container/"

USER_AGENT = (
    f"HydraSourcesBuilder/{__version__} "
    "(+https://github.com/rtpyr/hydrasources)"
)

# Project rule (not a Hydra rule): publish only when at least this many
# unique, fully valid downloads exist.
MIN_VALID_DOWNLOADS = 30

DEFAULT_CATALOGUE_PATH = "data/catalogue.json"
DEFAULT_SOURCE_PATH = "public/zeigames.json"
DEFAULT_REPORT_PATH = "data/validation-report.json"
# Resume state for incomplete runs. Never published; CI keeps it in the Actions cache.
DEFAULT_CHECKPOINT_PATH = "build/checkpoint.json"


@dataclass(frozen=True)
class HttpSettings:
    timeout: float = 30.0          # seconds, per request (connect + read)
    delay: float = 1.5             # seconds between requests to the same host
    retries: int = 3               # extra attempts after the first
    backoff: float = 2.0           # exponential backoff base, seconds
    max_backoff: float = 60.0
    user_agent: str = USER_AGENT
