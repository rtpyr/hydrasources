import pytest
import requests

from hydra_sources.config import HttpSettings
from hydra_sources.http import BlockedError, FetchError, PoliteClient, RobotsDisallowed


class FakeResponse:
    def __init__(self, status=200, text="ok", headers=None):
        self.status_code = status
        self.text = text
        self.headers = {"Content-Type": "text/html", **(headers or {})}
        self.encoding = "utf-8"

    def json(self):
        import json
        return json.loads(self.text)


class FakeSession:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.headers = {}

    def get(self, url, timeout, allow_redirects):
        self.calls.append((url, timeout))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_client(script, **kw):
    sleeps = []
    session = FakeSession(script)
    client = PoliteClient(HttpSettings(delay=0, retries=2, backoff=1.0, timeout=7), session=session,
                          sleep=sleeps.append, check_robots=kw.get("robots", False))
    return client, session, sleeps


def test_user_agent_and_timeout():
    client, session, _ = make_client([FakeResponse()])
    client.get("https://x.test/a")
    assert "HydraSourcesBuilder" in session.headers["User-Agent"]
    assert session.calls[0][1] == 7


def test_retries_with_exponential_backoff_then_succeeds():
    client, session, sleeps = make_client([requests.Timeout("t"), FakeResponse(503, "busy"), FakeResponse(200, "fine")])
    assert client.get_text("https://x.test/a") == "fine"
    assert sleeps == [1.0, 2.0]
    assert len(session.calls) == 3


def test_retry_after_is_honoured():
    client, _, sleeps = make_client([FakeResponse(429, "", {"Retry-After": "5"}), FakeResponse()])
    client.get("https://x.test/a")
    assert sleeps == [5.0]


def test_gives_up_after_retries():
    client, session, _ = make_client([FakeResponse(500)] * 3)
    with pytest.raises(FetchError):
        client.get("https://x.test/a")
    assert len(session.calls) == 3


def test_404_is_not_retried():
    client, session, _ = make_client([FakeResponse(404)])
    with pytest.raises(FetchError):
        client.get("https://x.test/a")
    assert len(session.calls) == 1


def test_challenge_is_not_bypassed():
    page = FakeResponse(403, "<html><title>Just a moment...</title><div class='cf-chl-x'></div>")
    client, session, _ = make_client([page, FakeResponse()])
    with pytest.raises(BlockedError):
        client.get("https://x.test/a")
    assert len(session.calls) == 1


def test_robots_disallow():
    robots = FakeResponse(200, "User-agent: *\nDisallow: /private/\n", {"Content-Type": "text/plain"})
    client, session, _ = make_client([robots, FakeResponse()], robots=True)
    with pytest.raises(RobotsDisallowed):
        client.get("https://x.test/private/page")
    assert client.get_text("https://x.test/public") == "ok"


def test_delay_between_requests_same_host():
    sleeps = []
    t = iter([0.0, 0.5, 0.5])
    client = PoliteClient(HttpSettings(delay=2.0), session=FakeSession([FakeResponse(), FakeResponse()]),
                          sleep=sleeps.append, clock=lambda: next(t), check_robots=False)
    client.get("https://x.test/a")
    client.get("https://x.test/b")
    assert sleeps == [1.5]


# -- audit regressions ------------------------------------------------------

def test_redirects_are_not_followed_by_the_session_and_hit_robots_per_host():
    robots_a = FakeResponse(200, "User-agent: *\nAllow: /\n", {"Content-Type": "text/plain"})
    redirect = FakeResponse(302, "", {"Location": "https://other.test/private/x"})
    robots_b = FakeResponse(200, "User-agent: *\nDisallow: /private/\n", {"Content-Type": "text/plain"})
    client, session, _ = make_client([robots_a, redirect, robots_b], robots=True)
    with pytest.raises(RobotsDisallowed):
        client.get("https://x.test/start")
    assert [c[0] for c in session.calls] == [
        "https://x.test/robots.txt", "https://x.test/start", "https://other.test/robots.txt"]


def test_redirect_followed_hop_by_hop_with_per_host_delay():
    sleeps = []
    clock = iter([0.0, 0.1, 0.1])
    session = FakeSession([FakeResponse(301, "", {"Location": "/b"}), FakeResponse(200, "done")])
    client = PoliteClient(HttpSettings(delay=1.0), session=session, sleep=sleeps.append,
                          clock=lambda: next(clock), check_robots=False)
    assert client.get_text("https://x.test/a") == "done"
    assert [c[0] for c in session.calls] == ["https://x.test/a", "https://x.test/b"]
    assert sleeps == [pytest.approx(0.9)]  # same host -> throttled between hops


def test_redirect_loop_gives_up():
    loop = [FakeResponse(302, "", {"Location": "/a"}) for _ in range(10)]
    client, _, _ = make_client(loop)
    with pytest.raises(FetchError, match="too many redirects"):
        client.get("https://x.test/a")


def test_retry_after_http_date(monkeypatch):
    from datetime import datetime, timezone
    import hydra_sources.http as h
    monkeypatch.setattr(h, "now", lambda: datetime(2026, 12, 5, 7, 0, 0, tzinfo=timezone.utc))
    resp = FakeResponse(503, "", {"Retry-After": "Sat, 05 Dec 2026 07:00:12 GMT"})
    client, _, sleeps = make_client([resp, FakeResponse()])
    client.get("https://x.test/a")
    assert sleeps == [12.0]


def test_retry_after_garbage_falls_back_to_backoff():
    client, _, sleeps = make_client([FakeResponse(503, "", {"Retry-After": "soon"}), FakeResponse()])
    client.get("https://x.test/a")
    assert sleeps == [1.0]
