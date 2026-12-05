"""End-to-end CLI behaviour without network: publish only on success."""

import json

from conftest import HARMA_URL, make_catalogue

from hydra_sources import cli
from hydra_sources.config import HttpSettings
from hydra_sources.http import PoliteClient
from hydra_sources.incremental import UpdateSettings, update_catalogue


def _run_build(tmp_path, monkeypatch, n):
    monkeypatch.chdir(tmp_path)
    cat = tmp_path / "in.json"
    cat.write_text(json.dumps(make_catalogue(n)), encoding="utf-8")
    return cli.main(["build", "--from-catalogue", str(cat)])


def test_build_publishes_when_valid(tmp_path, monkeypatch):
    assert _run_build(tmp_path, monkeypatch, 30) == 0
    source = json.loads((tmp_path / "public/zeigames.json").read_text(encoding="utf-8"))
    assert len(source["downloads"]) == 30
    assert (tmp_path / "data/catalogue.json").exists()
    report = json.loads((tmp_path / "data/validation-report.json").read_text(encoding="utf-8"))
    assert report["valid"] is True


def test_build_publishes_nothing_below_minimum(tmp_path, monkeypatch):
    assert _run_build(tmp_path, monkeypatch, 29) == 1
    assert not (tmp_path / "public/zeigames.json").exists()
    assert not (tmp_path / "data/catalogue.json").exists()
    report = json.loads((tmp_path / "build/validation-report.json").read_text(encoding="utf-8"))
    assert report["valid"] is False


def test_failed_build_keeps_previous_published_files(tmp_path, monkeypatch):
    assert _run_build(tmp_path, monkeypatch, 30) == 0
    before = (tmp_path / "public/zeigames.json").read_bytes()
    assert _run_build(tmp_path, monkeypatch, 5) == 1
    assert (tmp_path / "public/zeigames.json").read_bytes() == before


def test_from_catalogue_without_complete_coverage_publishes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cat = tmp_path / "in.json"
    cat.write_text(json.dumps(make_catalogue(40, complete=False)), encoding="utf-8")
    assert cli.main(["build", "--from-catalogue", str(cat)]) == cli.EXIT_INCOMPLETE
    assert not (tmp_path / "public/zeigames.json").exists()


def test_validate_command_exit_codes(tmp_path, monkeypatch, capsys):
    assert _run_build(tmp_path, monkeypatch, 30) == 0
    assert cli.main(["validate"]) == 0
    assert cli.main(["validate", "--minimum", "31"]) == 1


class RoutedSession:
    """Serves fixtures by URL, so the scraper runs fully offline."""

    def __init__(self, routes):
        self.routes = routes
        self.headers = {}

    def get(self, url, timeout, allow_redirects):
        from test_http import FakeResponse
        if url not in self.routes:
            return FakeResponse(404, "")
        body, ctype = self.routes[url]
        return FakeResponse(200, body, {"Content-Type": ctype})


def test_scrape_offline_with_fixtures(fixture_text):
    index = (
        '<a class="zg__i" href="' + HARMA_URL + '"><span class="zg__n">HARMA</span></a>'
        '<a class="zg__i" href="https://zeigames.com/topic/1-gone-free-download-v1/"><span class="zg__n">Gone</span></a>'
    )
    routes = {
        "https://zeigames.com/all-games/": (index, "text/html"),
        HARMA_URL: (fixture_text("topic_harma.html"), "text/html"),
        "https://zeilink.net/api/public/container/i03n36sh": (fixture_text("zeilink_harma.json"), "application/json"),
    }
    client = PoliteClient(HttpSettings(delay=0, retries=0), session=RoutedSession(routes),
                          sleep=lambda s: None, check_robots=False)
    cat = update_catalogue(client, None, UpdateSettings(refresh=0))
    assert cat["indexTopicCount"] == 2
    assert cat["coverage"]["complete"] is True  # the 404 topic counts as covered (dead page)
    harma, gone = cat["games"]  # index order, newest first
    assert harma["name"] == "HARMA" and harma["containers"][0]["mirrors"]
    assert gone["scrapeErrors"]  # 404 topic recorded, not invented
    from hydra_sources.converter import convert
    source, report = convert(cat)
    assert [d["title"] for d in source["downloads"]] == ["HARMA (v0.7.3.10)"]
    assert report["rejected"] == 1


def test_publish_is_all_or_nothing(tmp_path, monkeypatch):
    import os
    assert _run_build(tmp_path, monkeypatch, 30) == 0
    files = ["data/catalogue.json", "public/zeigames.json", "data/validation-report.json"]
    before = {f: (tmp_path / f).read_bytes() for f in files}

    real_replace = os.replace
    def failing_replace(src, dst):
        if str(dst).endswith("validation-report.json") and str(src).endswith(".tmp"):
            raise OSError("disk full")
        return real_replace(src, dst)
    monkeypatch.setattr(cli.os, "replace", failing_replace)

    cat = tmp_path / "in2.json"
    cat.write_text(json.dumps(make_catalogue(31)), encoding="utf-8")
    import pytest
    with pytest.raises(OSError):
        cli.main(["build", "--from-catalogue", str(cat)])
    assert {f: (tmp_path / f).read_bytes() for f in files} == before
    leftovers = [p.name for p in tmp_path.rglob("*") if p.suffix in (".tmp", ".bak")]
    assert leftovers == []
