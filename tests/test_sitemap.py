"""Sitemap-driven change detection and the hourly --only-if-changed gate."""

import json

import pytest
from fakesite import INDEX, FakeSite

from hydra_sources import cli
from hydra_sources.incremental import plan_work
from hydra_sources.sitemap import changed_topics, is_newer, parse_topic_sitemap, topic_sitemap_files
from hydra_sources.zeigames import parse_index

OLD = "2020-01-01T00:00:00+00:00"
FUTURE = "2099-01-01T00:00:00+00:00"


def test_parse_sitemap_index_and_files():
    idx = ('<sitemapindex><sitemap><loc>https://zeigames.com/sitemap.php?file=sitemap_content_forums_Topic_1</loc></sitemap>'
           '<sitemap><loc>https://zeigames.com/sitemap.php?file=sitemap_pages_1</loc></sitemap>'
           '<sitemap><loc>https://evil.example/sitemap.php?file=sitemap_content_forums_Topic_2</loc></sitemap></sitemapindex>')
    assert topic_sitemap_files(idx) == ["https://zeigames.com/sitemap.php?file=sitemap_content_forums_Topic_1"]
    xml = ("<urlset><url><loc>https://zeigames.com/topic/12787-family-time/</loc>"
           "<lastmod>2026-12-05T06:38:30+00:00</lastmod></url>"
           "<url><loc>https://zeigames.com/topic/5-bad/</loc><lastmod>yesterday</lastmod></url></urlset>")
    assert parse_topic_sitemap(xml) == {12787: "2026-12-05T06:38:30+00:00"}


def test_is_newer():
    assert is_newer("2026-12-05T06:00:00+00:00", "2026-12-05T05:59:59Z")
    assert not is_newer("2026-12-05T06:00:00+00:00", "2026-12-05T06:00:00Z")
    assert is_newer("2026-12-05T06:00:00+00:00", None)
    assert not is_newer(None, "2026-12-05T06:00:00Z")
    assert not is_newer("garbage", None)


def _published(site):
    site.lastmod = None
    return cli_free_build(site)


def cli_free_build(site):
    from hydra_sources.incremental import UpdateSettings, update_catalogue
    return update_catalogue(site.client(), None, UpdateSettings(refresh=0))


def test_changed_topics_rules():
    site = FakeSite(5)
    cat = cli_free_build(site)
    lastmods = {t: OLD for t in range(1, 6)}
    assert changed_topics(cat, lastmods) == []
    lastmods[3] = FUTURE                      # edited game
    lastmods[99] = FUTURE                     # brand-new topic (game or forum post)
    lastmods[98] = OLD                        # old non-game forum topic: ignored
    assert changed_topics(cat, lastmods) == [99, 3]


def test_plan_marks_sitemap_edits_without_title_change():
    site = FakeSite(5)
    cat = cli_free_build(site)
    entries = parse_index(site.index_html())
    plan = plan_work(cat, entries, refresh=0, sitemap={2: FUTURE, 4: OLD})
    assert [e.topic_id for e in plan.required] == [2]
    assert plan.reasons[2] == "edited"


def test_update_rescrapes_edited_topic_and_picks_up_new_link():
    from hydra_sources.incremental import UpdateSettings, update_catalogue
    site = FakeSite(5)
    cat = cli_free_build(site)
    # same title, but the page now links a different container
    original = site.container_json
    site.container_json = lambda tid, v: original(tid, v).replace(f"/f/g{tid}", f"/f/NEW{tid}") if tid == 2 else original(tid, v)
    site.lastmod = {t: (FUTURE if t == 2 else OLD) for t in range(1, 6)}
    site.calls.clear()
    new = update_catalogue(site.client(), cat, UpdateSettings(refresh=0), sitemap={t: (FUTURE if t == 2 else OLD) for t in range(1, 6)})
    assert len(site.topic_calls()) == 1
    g2 = next(g for g in new["games"] if g["topicId"] == 2)
    assert "NEW2" in g2["containers"][0]["mirrors"][0]["parts"][0]["url"]


# -- CLI --------------------------------------------------------------------

@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    site = FakeSite(40)
    monkeypatch.setattr(cli, "_client", lambda args: site.client())
    out = tmp_path / "gh_output"
    out.write_text("", "utf-8")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    return site, tmp_path, out


def outputs(out):
    return [l for l in out.read_text("utf-8").splitlines() if l]


def test_only_if_changed_skips_before_bootstrap(env):
    site, tmp, out = env
    site.lastmod = {t: FUTURE for t in range(1, 41)}
    assert cli.main(["build", "--only-if-changed"]) == 0
    assert INDEX not in site.calls and site.topic_calls() == []
    assert not (tmp / "public/zeigames.json").exists()
    assert outputs(out) == ["published=false"]


def test_only_if_changed_skips_when_nothing_changed(env):
    site, tmp, out = env
    assert cli.main(["build", "--no-sitemap"]) == 0
    before = (tmp / "public/zeigames.json").read_bytes()
    site.lastmod = {t: OLD for t in range(1, 41)}
    site.calls.clear(); out.write_text("", "utf-8")
    assert cli.main(["build", "--only-if-changed", "--refresh", "0"]) == 0
    assert INDEX not in site.calls and site.topic_calls() == []
    assert len(site.sitemap_calls()) == 3            # index + 2 topic files, nothing else
    assert (tmp / "public/zeigames.json").read_bytes() == before
    assert outputs(out) == ["published=false"]


def test_only_if_changed_builds_new_game_and_publishes(env):
    site, tmp, out = env
    assert cli.main(["build", "--no-sitemap"]) == 0
    site.topics[41] = "v1"
    site.lastmod = {t: OLD for t in range(1, 41)} | {41: FUTURE}
    site.calls.clear(); out.write_text("", "utf-8")
    assert cli.main(["build", "--only-if-changed", "--refresh", "0"]) == 0
    assert len(site.topic_calls()) == 1
    assert len(json.loads((tmp / "public/zeigames.json").read_text("utf-8"))["downloads"]) == 41
    assert outputs(out) == ["published=false", "published=true"]


def test_only_if_changed_skips_when_sitemap_down(env):
    site, tmp, out = env
    assert cli.main(["build", "--no-sitemap"]) == 0
    site.lastmod = None  # sitemap 404s
    site.calls.clear()
    assert cli.main(["build", "--only-if-changed"]) == 0
    assert INDEX not in site.calls


def test_full_build_survives_sitemap_outage(env):
    site, tmp, _ = env
    site.lastmod = None
    assert cli.main(["build"]) == 0
    assert (tmp / "public/zeigames.json").exists()
