from conftest import HARMA_URL

from hydra_sources.zeigames import parse_index, parse_topic, split_topic_title
from hydra_sources.zeilink import container_slug, parse_container


def test_parse_index_dedupes_sorts_and_skips_non_topics(fixture_text):
    entries = parse_index(fixture_text("index_excerpt.html"))
    ids = [e.topic_id for e in entries]
    assert len(ids) == 8  # 9 topic anchors, one duplicate, plus a forum link
    assert ids == sorted(ids, reverse=True)
    assert entries[0].url.startswith("https://zeigames.com/topic/")
    assert all(e.name for e in entries)


def test_parse_topic_real_page(fixture_text):
    t = parse_topic(fixture_text("topic_harma.html"), HARMA_URL)
    assert t["topicId"] == 12780
    assert t["name"] == "HARMA"
    assert t["versionLabel"] == "v0.7.3.10"
    assert t["version"] == "v0.7.3.10 | Build 27138062"
    assert t["publisher"] == "Astrolabe Games"
    assert t["developer"] == "IndirectShine"
    assert t["category"] == "Strategy"
    assert t["pageFileSize"] == "465 MB"
    assert t["datePublished"] == "2026-12-05T05:40:32+00:00"
    assert t["containers"] == ["https://zeilink.net/c/i03n36sh"]
    assert t["description"].startswith("HARMA is a retro dark fantasy")
    # store link is not a download candidate
    assert not any("steampowered" in u for u in t["otherLinks"])


def test_parse_topic_missing_everything():
    t = parse_topic("<html><body><h1>Nothing</h1></body></html>", "https://zeigames.com/topic/1-x/")
    assert t["name"] == "Nothing"
    assert t["containers"] == []
    assert t["pageFileSize"] is None and t["datePublished"] is None


def test_split_topic_title():
    assert split_topic_title("Shark Mart Free Download (Build 1 + Supporter Pack DLC + Online)") == (
        "Shark Mart", "Build 1 + Supporter Pack DLC + Online")
    assert split_topic_title("Plain Title") == ("Plain Title", None)
    assert split_topic_title(None) == (None, None)


def test_parse_container_flags_support_and_activity(harma_container):
    c = parse_container(harma_container, "https://zeilink.net/c/i03n36sh")
    by_host = {m["hoster"]: m for m in c["mirrors"]}
    assert set(by_host) == {"filesyard", "vikingfile", "datanodes"}
    assert by_host["filesyard"]["parts"][0]["hydraHoster"] is None
    assert by_host["vikingfile"]["parts"][0]["hydraHoster"] == "VikingFile"
    assert by_host["datanodes"]["parts"][0]["hydraHoster"] == "Datanodes"
    assert by_host["datanodes"]["parts"][0]["fileSize"] == "464.9 MB"


def test_parse_container_password_and_garbage():
    assert parse_container({"requiresPassword": True}, "u")["mirrors"] == []
    assert parse_container([], "u")["error"]
    c = parse_container({"hosts": [{"slug": "x", "links": [{"url": ""}, "bad"]}]}, "u")
    assert c["mirrors"] == []


def test_container_slug():
    assert container_slug("https://zeilink.net/c/i03n36sh") == "i03n36sh"
    assert container_slug("https://evil.example/c/i03n36sh") is None
