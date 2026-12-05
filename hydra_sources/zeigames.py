"""Parsers for ZeiGames HTML (Invision Community forum).

Pure functions: they take HTML text and return plain dicts, so they can be
tested against saved fixtures without network access.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .config import ZEIGAMES_BASE

TOPIC_URL_RE = re.compile(r"^https://zeigames\.com/topic/(\d+)-[^/]+/?$")
ZEILINK_RE = re.compile(r"^https://zeilink\.net/c/([A-Za-z0-9_-]+)/?$")
SIZE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(TB|GB|MB|KB)\b", re.I)
FREE_DOWNLOAD_RE = re.compile(r"\s+free\s+download\b", re.I)
PAREN_RE = re.compile(r"\(([^()]*)\)\s*$")

DETAIL_LABELS = {
    "release name": "releaseName",
    "game version": "version",
    "release date": "releaseDate",
    "publisher": "publisher",
    "developer": "developer",
    "based on": "basedOn",
}


@dataclass(frozen=True)
class IndexEntry:
    topic_id: int
    url: str
    name: str
    search_text: str
    month: str | None


def parse_index(html: str) -> list[IndexEntry]:
    """Parse https://zeigames.com/all-games/ into entries, newest topic first."""
    soup = BeautifulSoup(html, "html.parser")
    seen: set[int] = set()
    entries: list[IndexEntry] = []
    for a in soup.select("a.zg__i[href]"):
        url = urljoin(ZEIGAMES_BASE, a["href"])
        m = TOPIC_URL_RE.match(url)
        if not m:
            continue
        topic_id = int(m.group(1))
        if topic_id in seen:
            continue
        seen.add(topic_id)
        name_el = a.select_one(".zg__n")
        time_el = a.select_one("time")
        entries.append(
            IndexEntry(
                topic_id=topic_id,
                url=url,
                name=_clean(name_el.get_text()) if name_el else "",
                search_text=a.get("data-q", ""),
                month=time_el.get("datetime") if time_el else None,
            )
        )
    entries.sort(key=lambda e: e.topic_id, reverse=True)
    return entries


def parse_topic(html: str, url: str) -> dict:
    """Parse one game topic page. Missing values are returned as ``None``."""
    soup = BeautifulSoup(html, "html.parser")
    m = TOPIC_URL_RE.match(url)
    topic_id = int(m.group(1)) if m else None

    heading = soup.select_one('h1[data-ips-hook="title"]') or soup.find("h1")
    topic_title = _clean(heading.get_text()) if heading else None

    ld = _discussion_ld(soup)
    first_post = _first_post(soup)

    details: dict[str, str | None] = {v: None for v in DETAIL_LABELS.values()}
    description = None
    page_size = None
    containers: list[str] = []
    other_links: list[str] = []
    cover = None

    if first_post is not None:
        details.update(_details(first_post))
        description = _overview(first_post)
        page_size = _download_area_size(first_post)
        img = first_post.find("img")
        if img and img.get("src"):
            cover = img["src"]
        for a in first_post.find_all("a", href=True):
            href = a["href"].strip()
            if ZEILINK_RE.match(href):
                if href not in containers:
                    containers.append(href)
            elif _is_external_download_candidate(href) and href not in other_links:
                other_links.append(href)

    name, version_label = split_topic_title(topic_title)

    return {
        "topicId": topic_id,
        "topicUrl": url,
        "topicTitle": topic_title,
        "name": name,
        "versionLabel": version_label,
        "releaseName": details["releaseName"],
        "version": details["version"],
        "releaseDate": details["releaseDate"],
        "publisher": details["publisher"],
        "developer": details["developer"],
        "basedOn": details["basedOn"],
        "category": _category(soup),
        "description": description,
        "coverImage": cover,
        "pageFileSize": page_size,
        "datePublished": _iso(ld.get("datePublished")) if ld else None,
        "dateModified": _iso(ld.get("dateModified")) if ld else None,
        "containers": containers,
        "otherLinks": other_links,
    }


def split_topic_title(title: str | None) -> tuple[str | None, str | None]:
    """'HARMA Free Download (v0.7.3.10)' -> ('HARMA', 'v0.7.3.10')."""
    if not title:
        return None, None
    label = None
    m = PAREN_RE.search(title)
    if m:
        label = _clean(m.group(1)) or None
    fd = FREE_DOWNLOAD_RE.search(title)
    if fd:
        name = title[: fd.start()]
    elif m:
        name = title[: m.start()]
    else:
        name = title
    return _clean(name) or None, label


# -- helpers ---------------------------------------------------------------

def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _discussion_ld(soup: BeautifulSoup) -> dict | None:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (ValueError, TypeError):
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "DiscussionForumPosting":
                return item
    return None


def _first_post(soup: BeautifulSoup) -> Tag | None:
    wrap = soup.find(attrs={"data-first-post": "true"})
    scope = wrap if wrap is not None else soup
    return scope.find(attrs={"data-role": "commentContent"})


def _details(post: Tag) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in post.find_all("p"):
        strong = p.find("strong")
        if not strong:
            continue
        label = _clean(strong.get_text()).rstrip(":").lower()
        key = DETAIL_LABELS.get(label)
        if key and key not in out:
            value = _clean(p.get_text())
            value = value.split(":", 1)[1].strip() if ":" in value else ""
            if value:
                out[key] = value
    return out


def _overview(post: Tag, limit: int = 1500) -> str | None:
    """Text between the 'Game Overview' heading and the next <hr>/<h2>."""
    start = None
    for h in post.find_all(["h2", "h3"]):
        if "overview" in h.get_text().lower():
            start = h
            break
    if start is None:
        return None
    parts: list[str] = []
    for sib in start.find_next_siblings():
        if sib.name in ("hr", "h2"):
            break
        text = _clean(sib.get_text(" "))
        if text:
            parts.append(text)
    text = "\n".join(parts).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _download_area_size(post: Tag) -> str | None:
    text = post.get_text(" ")
    idx = text.upper().find("DOWNLOAD AREA")
    if idx < 0:
        return None
    m = SIZE_RE.search(text, idx)
    if not m:
        return None
    return f"{m.group(1).replace(',', '.')} {m.group(2).upper()}"


def _category(soup: BeautifulSoup) -> str | None:
    crumbs = soup.select('nav .ipsBreadcrumb__list a[href*="/forum/"] [itemprop="name"]')
    names = [_clean(c.get_text()) for c in crumbs]
    names = [n for n in names if n and n.lower() != "games"]
    return names[-1] if names else None


def _iso(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


_IGNORED_LINK_HOSTS = (
    "zeigames.com",
    "steampowered.com",
    "steamcommunity.com",
    "steamstatic.com",
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
)


def _is_external_download_candidate(href: str) -> bool:
    if href.startswith("magnet:?"):
        return True
    parts = urlsplit(href)
    if parts.scheme not in ("http", "https"):
        return False
    host = parts.netloc.lower()
    return not any(host == h or host.endswith("." + h) for h in _IGNORED_LINK_HOSTS)
