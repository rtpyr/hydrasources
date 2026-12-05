"""Full-index coverage: bootstrap, resume, weekly refresh, stale removal."""

import json

import pytest
from fakesite import FakeSite

from hydra_sources import cli
from hydra_sources.incremental import (
    IndexShrunkError,
    UpdateSettings,
    plan_work,
    update_catalogue,
)
from hydra_sources.zeigames import parse_index


def run(site, baseline=None, checkpoints=None, clock=None, **kw):
    kw.setdefault("refresh", 0)
    settings = UpdateSettings(**kw)
    extra = {"clock": clock} if clock else {}
    return update_catalogue(site.client(), baseline, settings,
                            checkpoint=(checkpoints.append if checkpoints is not None else None), **extra)


def test_bootstrap_covers_every_listed_topic():
    site = FakeSite(40)
    cat = run(site)
    assert cat["coverage"] == {"listed": 40, "recorded": 40, "pending": 0, "failingTopics": 0, "complete": True}
    assert len(site.topic_calls()) == 40


def test_bounded_run_is_incomplete_then_resumes_without_refetching():
    site = FakeSite(40)
    checkpoints = []
    first = run(site, checkpoints=checkpoints, max_topics=15, checkpoint_every=5)
    assert first["coverage"]["complete"] is False
    assert first["coverage"]["recorded"] == 15 and first["coverage"]["pending"] == 25
    assert first["lastRun"]["stoppedEarly"] == "max_topics=15 reached"
    assert len(checkpoints) == 4  # every 5 topics + final
    # newest topics first
    assert sorted(g["topicId"] for g in first["games"]) == list(range(26, 41))

    site.calls.clear()
    second = run(site, baseline=json.loads(json.dumps(checkpoints[-1])))
    assert second["coverage"]["complete"] is True
    fetched = site.topic_calls()
    assert len(fetched) == 25 and all(f"/topic/{t}-" in "".join(fetched) for t in range(1, 26))


def test_time_budget_stops_starting_new_topics():
    site = FakeSite(10)
    ticks = iter([0.0] + [i * 60.0 for i in range(0, 100)])
    cat = run(site, clock=lambda: next(ticks), max_minutes=3)
    assert cat["lastRun"]["stoppedEarly"] == "max_minutes=3 reached"
    assert 0 < cat["lastRun"]["scraped"] < 10
    assert cat["coverage"]["complete"] is False


def test_weekly_run_only_fetches_new_changed_and_refresh_budget():
    site = FakeSite(40)
    base = run(site)
    site.topics[41] = "v1"           # new
    site.topics[7] = "v2"            # updated topic (renamed slug)
    del site.topics[3]               # removed from the index
    site.calls.clear()
    cat = run(site, baseline=base, refresh=5)
    ids = {g["topicId"] for g in cat["games"]}
    assert 41 in ids and 3 not in ids and len(ids) == 40
    assert cat["lastRun"]["removed"] == [3]
    assert cat["lastRun"]["required"] == 2
    assert len(site.topic_calls()) == 2 + 5
    g7 = next(g for g in cat["games"] if g["topicId"] == 7)
    assert g7["versionLabel"] == "v2"
    assert cat["coverage"]["complete"] is True


def test_refresh_rotates_oldest_checked_first():
    site = FakeSite(6)
    base = run(site)
    for i, g in enumerate(base["games"]):
        g["checkedAt"] = f"2026-01-0{i + 1}T00:00:00Z"   # topic 6 oldest ... topic 1 newest
    entries = parse_index(site.index_html())
    plan = plan_work(base, entries, refresh=2)
    assert plan.required == []
    assert [e.topic_id for e in plan.refresh] == [6, 5]


def test_index_shrink_guard_keeps_catalogue():
    site = FakeSite(40)
    base = run(site)
    site.topics = {1: "v1", 2: "v1"}
    with pytest.raises(IndexShrunkError):
        run(site, baseline=base)


def test_dead_topic_counts_as_covered_but_is_not_invented():
    site = FakeSite(35)
    site.fail[site.topic_url(5, "v1")] = 404
    cat = run(site)
    assert cat["coverage"]["complete"] is True and cat["coverage"]["failingTopics"] == 1
    from hydra_sources.converter import convert
    source, report = convert(cat)
    assert len(source["downloads"]) == 34
    assert any(r["id"] == "zeigames-5" for r in report["rejectedRecords"])


def test_transient_failure_blocks_until_three_attempts():
    site = FakeSite(35)
    site.fail[site.topic_url(5, "v1")] = 503
    cat = run(site)
    for attempt in (1, 2):
        assert cat["coverage"]["complete"] is False, attempt
        cat = run(site, baseline=cat)
    assert cat["coverage"]["complete"] is True
    assert next(g for g in cat["games"] if g["topicId"] == 5)["attempts"] == 3


def test_failed_refresh_keeps_last_good_record():
    site = FakeSite(35)
    base = run(site)
    site.fail[site.topic_url(9, "v1")] = 503
    cat = run(site, baseline=base, refresh=35)
    g9 = next(g for g in cat["games"] if g["topicId"] == 9)
    assert not g9.get("scrapeErrors") and g9["lastRefreshError"]
    assert cat["coverage"]["complete"] is True


def test_dev_limit_is_never_complete():
    cat = run(FakeSite(40), limit=10)
    assert cat["coverage"]["recorded"] == 10 and cat["coverage"]["complete"] is False


# -- CLI gate ---------------------------------------------------------------

@pytest.fixture
def site_cli(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    site = FakeSite(40)
    monkeypatch.setattr(cli, "_client", lambda args: site.client())
    return site, tmp_path


def test_cli_incomplete_build_publishes_nothing_and_resumes(site_cli):
    site, tmp = site_cli
    assert cli.main(["build", "--max-topics", "20"]) == cli.EXIT_INCOMPLETE
    assert not (tmp / "public/zeigames.json").exists()
    assert not (tmp / "data/catalogue.json").exists()
    assert json.loads((tmp / "build/checkpoint.json").read_text("utf-8"))["coverage"]["recorded"] == 20

    site.calls.clear()
    assert cli.main(["build", "--refresh", "0"]) == 0
    assert len(site.topic_calls()) == 20
    source = json.loads((tmp / "public/zeigames.json").read_text("utf-8"))
    assert len(source["downloads"]) == 40
    report = json.loads((tmp / "data/validation-report.json").read_text("utf-8"))
    assert report["coverage"]["complete"] is True


def test_cli_weekly_build_uses_published_catalogue(site_cli):
    site, tmp = site_cli
    assert cli.main(["build"]) == 0
    (tmp / "build/checkpoint.json").unlink()
    site.topics[41] = "v1"
    site.calls.clear()
    assert cli.main(["build", "--refresh", "3"]) == 0
    assert len(site.topic_calls()) == 1 + 3
    assert len(json.loads((tmp / "public/zeigames.json").read_text("utf-8"))["downloads"]) == 41


def test_cli_complete_but_under_minimum_publishes_nothing(site_cli):
    site, tmp = site_cli
    site.topics = {i: "v1" for i in range(1, 30)}
    assert cli.main(["build"]) == 1
    assert not (tmp / "public/zeigames.json").exists()


def test_cli_dev_limit_never_publishes(site_cli):
    _, tmp = site_cli
    assert cli.main(["build", "--limit", "35"]) == cli.EXIT_INCOMPLETE
    assert not (tmp / "public/zeigames.json").exists()


def test_cli_update_never_publishes(site_cli):
    _, tmp = site_cli
    assert cli.main(["update"]) == 0
    assert (tmp / "build/checkpoint.json").exists()
    assert not (tmp / "public/zeigames.json").exists()


def test_load_baseline_prefers_newer(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps({"finishedAt": "2026-12-01T00:00:00Z", "games": [{"x": 1}]}), "utf-8")
    b.write_text(json.dumps({"finishedAt": "2026-12-03T00:00:00Z", "games": []}), "utf-8")
    assert cli.load_baseline(str(a), str(b))["finishedAt"].startswith("2026-12-03")
    assert cli.load_baseline(str(a), str(tmp_path / "missing.json"))["games"] == [{"x": 1}]
    assert cli.load_baseline(str(tmp_path / "x"), str(tmp_path / "y")) is None
