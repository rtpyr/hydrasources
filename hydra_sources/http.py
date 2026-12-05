"""Polite HTTP client.

* identifies itself with a descriptive User-Agent
* honours robots.txt for every host it touches
* waits a fixed delay between requests to the same host
* retries transient failures (timeouts, 429, 5xx) with exponential backoff,
  honouring Retry-After
* never logs in, never keeps session cookies for auth, and never tries to
  solve or bypass a captcha / bot challenge: a challenge page aborts the run.
"""

from __future__ import annotations

import logging
import time
import urllib.robotparser
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urljoin, urlsplit

import requests

from .config import HttpSettings

log = logging.getLogger(__name__)

RETRY_STATUSES = {429, 500, 502, 503, 504}
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5
CHALLENGE_MARKERS = (
    "cf-chl-",
    "challenge-platform",
    "Just a moment...",
    "g-recaptcha",
    "h-captcha",
    "cf-turnstile",
)


class FetchError(RuntimeError):
    """A request failed permanently."""


class BlockedError(FetchError):
    """The site answered with a bot challenge / captcha. We do not bypass it."""


class RobotsDisallowed(FetchError):
    """robots.txt disallows the URL for our user agent."""


class PoliteClient:
    def __init__(
        self,
        settings: HttpSettings | None = None,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        check_robots: bool = True,
    ) -> None:
        self.settings = settings or HttpSettings()
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": self.settings.user_agent,
                "Accept-Language": "en",
            }
        )
        self._sleep = sleep
        self._clock = clock
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.check_robots = check_robots
        self.request_count = 0

    # -- robots -----------------------------------------------------------
    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = urllib.robotparser.RobotFileParser()
            try:
                robots_url = f"{origin}/robots.txt"
                resp = self._raw_get(robots_url, accept_404=True)
                for _ in range(MAX_REDIRECTS):
                    if resp.status_code not in REDIRECT_STATUSES or not resp.headers.get("Location"):
                        break
                    robots_url = urljoin(robots_url, resp.headers["Location"])
                    resp = self._raw_get(robots_url, accept_404=True)
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                else:  # no robots.txt => everything allowed
                    parser.parse([])
                self._robots[origin] = parser
            except FetchError as exc:
                log.warning("robots.txt unavailable for %s: %s", origin, exc)
                self._robots[origin] = None
        return self._robots[origin]

    def allowed(self, url: str) -> bool:
        if not self.check_robots:
            return True
        parser = self._robots_for(url)
        if parser is None:
            return True
        return parser.can_fetch(self.settings.user_agent, url)

    # -- requests ---------------------------------------------------------
    def _throttle(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            wait = self.settings.delay - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request[host] = self._clock()

    def _raw_get(self, url: str, accept_404: bool = False) -> requests.Response:
        host = urlsplit(url).netloc
        attempts = self.settings.retries + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            self._throttle(host)
            try:
                self.request_count += 1
                # Redirects are followed by get(), one hop at a time, so every
                # destination gets its own robots.txt check and per-host delay.
                resp = self.session.get(
                    url, timeout=self.settings.timeout, allow_redirects=False
                )
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = exc
                log.warning("GET %s failed (%s), attempt %d/%d", url, exc, attempt + 1, attempts)
            else:
                if _looks_like_challenge(resp):
                    raise BlockedError(
                        f"{url} returned a bot challenge/captcha (HTTP {resp.status_code}); "
                        "refusing to bypass it"
                    )
                if resp.status_code in RETRY_STATUSES:
                    last_error = FetchError(f"HTTP {resp.status_code} for {url}")
                    log.warning("GET %s -> %d, attempt %d/%d", url, resp.status_code, attempt + 1, attempts)
                    retry_after = _retry_after(resp)
                    if retry_after is not None and attempt + 1 < attempts:
                        self._sleep(min(retry_after, self.settings.max_backoff))
                        continue
                elif resp.status_code in REDIRECT_STATUSES:
                    return resp
                elif resp.status_code == 404 and accept_404:
                    return resp
                elif resp.status_code >= 400:
                    raise FetchError(f"HTTP {resp.status_code} for {url}")
                else:
                    return resp
            if attempt + 1 < attempts:
                self._sleep(min(self.settings.backoff * (2**attempt), self.settings.max_backoff))
        raise FetchError(f"giving up on {url}: {last_error}")

    def get(self, url: str) -> requests.Response:
        for _ in range(MAX_REDIRECTS + 1):
            if not self.allowed(url):
                raise RobotsDisallowed(f"robots.txt disallows {url}")
            resp = self._raw_get(url)
            if resp.status_code not in REDIRECT_STATUSES:
                return resp
            location = resp.headers.get("Location")
            if not location:
                raise FetchError(f"HTTP {resp.status_code} without Location for {url}")
            nxt = urljoin(url, location)
            if urlsplit(nxt).scheme not in ("http", "https"):
                raise FetchError(f"refusing redirect from {url} to {nxt}")
            log.debug("redirect %s -> %s", url, nxt)
            url = nxt
        raise FetchError(f"too many redirects ending at {url}")

    def get_text(self, url: str) -> str:
        resp = self.get(url)
        resp.encoding = resp.encoding or "utf-8"
        return resp.text

    def get_json(self, url: str):
        resp = self.get(url)
        try:
            return resp.json()
        except ValueError as exc:
            raise FetchError(f"{url} did not return JSON") from exc


def _looks_like_challenge(resp: requests.Response) -> bool:
    if resp.headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    ctype = resp.headers.get("Content-Type", "")
    if "html" not in ctype:
        return False
    if resp.status_code not in (403, 429, 503):
        return False
    head = resp.text[:20000]
    return any(marker in head for marker in CHALLENGE_MARKERS)


def _retry_after(resp: requests.Response) -> float | None:
    value = resp.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:  # HTTP-date form, e.g. "Wed, 21 Oct 2026 07:28:00 GMT"
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - now()).total_seconds())


def now() -> datetime:
    return datetime.now(timezone.utc)
