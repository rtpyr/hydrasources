"""Parser for the ZeiLink public container API.

ZeiGames topics link to ``https://zeilink.net/c/<slug>``, a client-rendered
page that loads ``/api/public/container/<slug>`` (the same request a browser
makes, no auth). Password-protected containers are skipped, never guessed.
"""

from __future__ import annotations

from .config import ZEILINK_CONTAINER_API
from .hosters import hoster_for
from .zeigames import ZEILINK_RE


def container_slug(url: str) -> str | None:
    m = ZEILINK_RE.match(url)
    return m.group(1) if m else None


def container_api_url(slug: str) -> str:
    return f"{ZEILINK_CONTAINER_API}{slug}"


def parse_container(data: dict, container_url: str) -> dict:
    """Normalise an API payload into mirrors with support flags."""
    if not isinstance(data, dict):
        return {"url": container_url, "error": "payload is not an object", "mirrors": []}
    if data.get("requiresPassword"):
        return {"url": container_url, "error": "password protected (skipped)", "mirrors": []}

    mirrors = []
    for host in data.get("hosts") or []:
        if not isinstance(host, dict):
            continue
        parts = []
        for link in host.get("links") or []:
            if not isinstance(link, dict):
                continue
            url = link.get("url")
            if not isinstance(url, str) or not url.strip():
                continue
            url = url.strip()
            hydra = hoster_for(url)
            parts.append(
                {
                    "url": url,
                    "fileName": link.get("fileName"),
                    "fileSize": _str_or_none(link.get("fileSize")),
                    "label": link.get("label"),
                    "active": link.get("isActive") is True,
                    "hydraHoster": hydra.name if hydra else None,
                }
            )
        if not parts:
            continue
        mirrors.append(
            {
                "hoster": host.get("slug") or host.get("name"),
                "hosterName": host.get("name"),
                "parts": parts,
            }
        )
    return {
        "url": container_url,
        "title": data.get("title"),
        "error": None,
        "mirrors": mirrors,
    }


def _str_or_none(value) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
