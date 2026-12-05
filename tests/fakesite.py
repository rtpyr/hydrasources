"""A synthetic ZeiGames + ZeiLink site for offline incremental-run tests."""

from __future__ import annotations

import json

from hydra_sources.config import HttpSettings
from hydra_sources.http import PoliteClient

INDEX = "https://zeigames.com/all-games/"
SITEMAP = "https://zeigames.com/sitemap.php"


class Resp:
    def __init__(self, status=200, text="", ctype="text/html"):
        self.status_code = status
        self.text = text
        self.headers = {"Content-Type": ctype}
        self.encoding = "utf-8"

    def json(self):
        return json.loads(self.text)


class FakeSite:
    """topics: {topic_id: version}. ``fail`` maps url -> HTTP status."""

    def __init__(self, n: int = 40):
        self.topics = {i: "v1" for i in range(1, n + 1)}
        self.fail: dict[str, int] = {}
        # sitemap lastmod per topic (game or not); None = no sitemap served
        self.lastmod: dict[int, str] | None = None
        self.calls: list[str] = []
        self.headers: dict = {}

    @staticmethod
    def topic_url(tid: int, version: str) -> str:
        return f"https://zeigames.com/topic/{tid}-game-{tid}-free-download-{version.replace('.', '')}/"

    def index_html(self) -> str:
        items = "".join(
            f'<a class="zg__i" href="{self.topic_url(t, v)}" data-q="game {t} free download ({v})">'
            f'<span class="zg__n">Game {t}</span><time class="zg__d" datetime="2026-11">x</time></a>'
            for t, v in sorted(self.topics.items(), reverse=True)
        )
        return f"<html><body>{items}</body></html>"

    def topic_html(self, tid: int, version: str) -> str:
        ld = json.dumps({"@type": "DiscussionForumPosting",
                         "datePublished": f"2026-11-{(tid % 28) + 1:02d}T10:00:00+00:00"})
        return (
            f'<html><head><script type="application/ld+json">{ld}</script></head><body>'
            f'<h1 data-ips-hook="title">Game {tid} Free Download ({version})</h1>'
            f'<div data-first-post="true"><div data-role="commentContent">'
            f'<p><strong>Game Version:</strong> {version}</p>'
            f'<h2>DOWNLOAD AREA</h2><p>1.{tid} GB</p>'
            f'<p><a href="https://zeilink.net/c/s{tid}{version.replace(".", "")}">Download</a></p>'
            f'</div></div></body></html>'
        )

    @staticmethod
    def container_json(tid: int, version: str) -> str:
        return json.dumps({"requiresPassword": False, "hosts": [
            {"slug": "vikingfile", "name": "Vikingfile", "links": [
                {"url": f"https://vikingfile.com/f/g{tid}{version.replace('.', '')}",
                 "fileSize": f"1.{tid} GB", "isActive": True}]}]})

    def get(self, url, timeout, allow_redirects):
        self.calls.append(url)
        if url in self.fail:
            return Resp(self.fail[url], "")
        if url == INDEX:
            return Resp(200, self.index_html())
        if url.startswith(SITEMAP) and self.lastmod is not None:
            return self.sitemap(url)
        for tid, v in self.topics.items():
            if url == self.topic_url(tid, v):
                return Resp(200, self.topic_html(tid, v))
            if url == f"https://zeilink.net/api/public/container/s{tid}{v.replace('.', '')}":
                return Resp(200, self.container_json(tid, v), "application/json")
        return Resp(404, "")

    def sitemap(self, url):
        ids = sorted(self.lastmod, reverse=True)
        halves = {"1": ids[: len(ids) // 2], "2": ids[len(ids) // 2:]}
        if url == SITEMAP:
            locs = "".join(
                f"<sitemap><loc>{SITEMAP}?file=sitemap_content_forums_Topic_{k}</loc>"
                f"<lastmod>2026-12-05T00:00:00+00:00</lastmod></sitemap>" for k in halves)
            locs += f"<sitemap><loc>{SITEMAP}?file=sitemap_pages_1</loc></sitemap>"
            return Resp(200, f'<?xml version="1.0"?><sitemapindex>{locs}</sitemapindex>', "text/xml")
        key = url.rsplit("_", 1)[-1]
        if "forums_Topic" not in url or key not in halves:
            return Resp(404, "")
        body = "".join(
            f"<url><loc>https://zeigames.com/topic/{t}-x/</loc><lastmod>{self.lastmod[t]}</lastmod></url>"
            for t in halves[key])
        return Resp(200, f'<?xml version="1.0"?><urlset>{body}</urlset>', "text/xml")

    def sitemap_calls(self) -> list[str]:
        return [c for c in self.calls if c.startswith(SITEMAP)]

    def topic_calls(self) -> list[str]:
        return [c for c in self.calls if "/topic/" in c]

    def client(self) -> PoliteClient:
        return PoliteClient(HttpSettings(delay=0, retries=0), session=self,
                            sleep=lambda s: None, check_robots=False)
