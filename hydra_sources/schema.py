"""Shared field rules for Hydra download records.

Hydra docs (https://hydralauncher.gg/docs/download-sources) define exactly:
  top level: name: string, downloads: array
  download:  title: string, fileSize: string, uris: string[],
             uploadDate: string (ISO 8601)
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

TOP_LEVEL_FIELDS = ("name", "downloads")
DOWNLOAD_FIELDS = ("title", "fileSize", "uris", "uploadDate")

FILE_SIZE_RE = re.compile(r"^\d+(?:\.\d+)? (?:KB|MB|GB|TB)$")
ISO_8601_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)


def parse_iso8601(value) -> datetime | None:
    if not isinstance(value, str) or not ISO_8601_RE.match(value):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc)


def format_iso8601(dt: datetime) -> str:
    """Hydra's documented example style: 2026-11-12T00:00:00.000Z"""
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def normalize_size(value) -> str | None:
    """'464.9 MB' / '2.1GB' / '536 mb' -> canonical 'N UNIT', else None."""
    if not isinstance(value, str):
        return None
    m = re.match(r"^\s*(\d+(?:[.,]\d+)?)\s*(KB|MB|GB|TB)\s*$", value, re.I)
    if not m:
        return None
    number = m.group(1).replace(",", ".")
    if float(number) <= 0:
        return None
    return f"{number} {m.group(2).upper()}"


def title_key(title: str) -> str:
    """Duplicate key: case/accents/punctuation-insensitive title."""
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", text.lower())
