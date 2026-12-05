from conftest import make_catalogue, make_record

from hydra_sources.converter import convert, convert_record
from hydra_sources.schema import DOWNLOAD_FIELDS
from hydra_sources.zeilink import parse_container


def _mirror(hoster, urls, active=True, size="2 GB"):
    from hydra_sources.hosters import hoster_for
    return {"hoster": hoster, "hosterName": hoster, "parts": [
        {"url": u, "fileSize": size, "active": active,
         "hydraHoster": (hoster_for(u).name if hoster_for(u) else None)} for u in urls]}


def _with_mirrors(n, mirrors, **kw):
    return make_record(n, containers=[{"url": "c", "error": None, "mirrors": mirrors}], **kw)


def test_exact_fields_and_format():
    d, reasons, _ = convert_record(make_record(1))
    assert reasons == []
    assert tuple(d) == DOWNLOAD_FIELDS
    assert d == {
        "title": "Game 1 (v1.1)",
        "fileSize": "1.5 GB",
        "uris": ["https://vikingfile.com/f/file1"],
        "uploadDate": "2026-11-02T10:00:00.000Z",
    }


def test_real_container_drops_unsupported_and_orders_by_docs(harma_container):
    c = parse_container(harma_container, "https://zeilink.net/c/i03n36sh")
    rec = make_record(12780, name="HARMA", versionLabel="v0.7.3.10", containers=[c])
    d, reasons, notes = convert_record(rec)
    assert reasons == []
    assert d["uris"] == [
        "https://datanodes.to/bgbig5l4xgwb/HARMA.v0.7.3.10.ZeiRexaGames.com.rar",
        "https://vikingfile.com/f/JpTRmUmMlv",
    ]
    assert d["fileSize"] == "464.9 MB"
    assert any("Filesyard" in n for n in notes)


def test_unsupported_only_record_is_rejected():
    rec = _with_mirrors(1, [_mirror("filesyard", ["https://filesyard.com/f/x"])])
    d, reasons, _ = convert_record(rec)
    assert d is None
    assert "no active link on a supported Hydra hoster" in reasons


def test_inactive_supported_link_is_rejected():
    rec = _with_mirrors(1, [_mirror("vikingfile", ["https://vikingfile.com/f/x"], active=False)])
    d, reasons, notes = convert_record(rec)
    assert d is None and any("inactive" in n for n in notes)


def test_missing_fields_rejected_with_reasons():
    rec = make_record(1, name=None, datePublished=None)
    rec["containers"][0]["mirrors"][0]["parts"][0]["fileSize"] = None
    rec["pageFileSize"] = "huge"
    d, reasons, _ = convert_record(rec)
    assert d is None
    assert {"missing title", "missing or invalid upload date", "missing or invalid file size"} <= set(reasons)


def test_no_container_rejected():
    d, reasons, _ = convert_record(make_record(1, containers=[]))
    assert d is None and "no download container on page" in reasons


def test_scrape_error_rejects():
    d, reasons, _ = convert_record(make_record(1, scrapeErrors=["HTTP 500"]))
    assert d is None and reasons[0].startswith("scrape error")


def test_multipart_only_used_when_no_single_mirror_and_never_mixed():
    parts = ["https://gofile.io/d/p1", "https://gofile.io/d/p2"]
    rec = _with_mirrors(1, [_mirror("gofile", parts), _mirror("pixeldrain", ["https://pixeldrain.com/u/a", "https://pixeldrain.com/u/b"])])
    d, _, notes = convert_record(rec)
    assert d["uris"] == parts  # one hoster's parts, in order
    assert d["fileSize"] == "1 GB"  # page total, not a part size

    rec2 = _with_mirrors(2, [_mirror("gofile", parts), _mirror("vikingfile", ["https://vikingfile.com/f/one"])])
    d2, _, notes2 = convert_record(rec2)
    assert d2["uris"] == ["https://vikingfile.com/f/one"]


def test_multipart_with_unsupported_part_is_unusable():
    rec = _with_mirrors(1, [_mirror("mixed", ["https://gofile.io/d/p1", "https://filesyard.com/f/p2"])])
    d, reasons, _ = convert_record(rec)
    assert d is None


def test_duplicates_title_and_link_keep_newest():
    cat = make_catalogue(3)
    older = make_record(10, name="Game 1", versionLabel="v1.1", datePublished="2025-01-01T00:00:00Z")
    shared = make_record(11, datePublished="2025-01-01T00:00:00Z")
    shared["containers"][0]["mirrors"][0]["parts"][0]["url"] = "https://vikingfile.com/f/file2"
    cat["games"] += [older, shared]
    source, report = convert(cat)
    assert len(source["downloads"]) == 3
    reasons = {r["id"]: r["reasons"][0] for r in report["rejectedRecords"]}
    assert reasons["zeigames-10"].startswith("duplicate title")
    assert reasons["zeigames-11"].startswith("duplicate link")


def test_source_shape_and_sorting():
    source, report = convert(make_catalogue(5))
    assert list(source) == ["name", "downloads"]
    dates = [d["uploadDate"] for d in source["downloads"]]
    assert dates == sorted(dates, reverse=True)
    assert report["emitted"] == 5 and report["rejected"] == 0


def test_multipart_parts_from_different_supported_hosters_rejected():
    mixed = _mirror("mixed", ["https://gofile.io/d/p1", "https://pixeldrain.com/u/p2"])
    d, reasons, notes = convert_record(_with_mirrors(1, [mixed]))
    assert d is None
    assert any("mixes hosters" in n for n in notes)
