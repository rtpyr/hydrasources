import copy

import pytest
from conftest import make_catalogue

from hydra_sources.converter import convert
from hydra_sources.validator import audit_catalogue, validate_download, validate_source


@pytest.fixture
def good_source():
    source, _ = convert(make_catalogue(30))
    return source


def test_thirty_valid_passes(good_source):
    r = validate_source(good_source)
    assert r["valid"], r["errors"]
    assert r["validUniqueCount"] == 30


def test_twenty_nine_fails():
    source, _ = convert(make_catalogue(29))
    r = validate_source(source)
    assert not r["valid"]
    assert "project minimum is 30" in r["errors"][-1]


def test_any_invalid_download_fails_whole_source(good_source):
    bad = copy.deepcopy(good_source)
    bad["downloads"].append({"title": "X", "fileSize": "1 GB", "uris": ["https://filesyard.com/f/x"],
                             "uploadDate": "2026-01-01T00:00:00.000Z"})
    r = validate_source(bad)
    assert not r["valid"] and r["invalidDownloads"][0]["index"] == 30


def test_undocumented_fields_rejected(good_source):
    bad = copy.deepcopy(good_source)
    bad["downloads"][0]["description"] = "x"
    bad["extra"] = 1
    r = validate_source(bad)
    assert not r["valid"]
    assert any("undocumented top-level" in e for e in r["errors"])
    assert "undocumented fields: description" in r["invalidDownloads"][0]["errors"]


def test_duplicates_detected(good_source):
    dup = copy.deepcopy(good_source)
    dup["downloads"].append(copy.deepcopy(dup["downloads"][0]))
    r = validate_source(dup)
    assert not r["valid"] and r["duplicateDownloads"]


@pytest.mark.parametrize(
    "patch,needle",
    [
        ({"title": ""}, "title"),
        ({"fileSize": "big"}, "fileSize"),
        ({"fileSize": 5}, "fileSize"),
        ({"uploadDate": "05/12/2026"}, "uploadDate"),
        ({"uploadDate": "2026-13-45T00:00:00Z"}, "uploadDate"),
        ({"uris": []}, "uris"),
        ({"uris": "https://vikingfile.com/f/x"}, "uris"),
        ({"uris": ["https://vikingfile.com/f/x", "https://vikingfile.com/f/x"]}, "duplicates"),
        ({"uris": ["https://vikingfile.com/f/x", "https://filesyard.com/f/x"]}, "unsupported"),
    ],
)
def test_field_rules(patch, needle):
    d = {"title": "T", "fileSize": "1 GB", "uris": ["https://vikingfile.com/f/x"],
         "uploadDate": "2026-01-01T00:00:00.000Z", **patch}
    errors = validate_download(d)
    assert errors and any(needle in e for e in errors), errors


def test_missing_field():
    assert "missing fields: uploadDate" in validate_download(
        {"title": "T", "fileSize": "1 GB", "uris": ["https://vikingfile.com/f/x"]})


def test_not_an_object():
    assert not validate_source([])["valid"]
    assert not validate_source({"name": "", "downloads": {}})["valid"]


def test_audit_catalogue_reports_gaps():
    cat = make_catalogue(2)
    cat["games"][1]["description"] = None
    cat["games"][1]["containers"][0]["mirrors"][0]["parts"][0]["url"] = "https://filesyard.com/f/x"
    a = audit_catalogue(cat)
    assert a["missingFieldCounts"]["description"] == 1
    assert a["unsupportedLinksByHoster"] == {"vikingfile": 1}
