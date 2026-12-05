"""Strict validation of a Hydra source and audit of the catalogue.

``validate_source`` fails the whole source if ANY download is invalid,
duplicated, carries an undocumented field, or if fewer than the project
minimum of unique fully valid downloads remain.
"""

from __future__ import annotations

from collections import Counter

from .config import MIN_VALID_DOWNLOADS
from .hosters import hoster_for
from .schema import (
    DOWNLOAD_FIELDS,
    FILE_SIZE_RE,
    TOP_LEVEL_FIELDS,
    parse_iso8601,
    title_key,
)


def validate_download(d) -> list[str]:
    errors: list[str] = []
    if not isinstance(d, dict):
        return ["download is not an object"]
    keys = set(d)
    missing = [f for f in DOWNLOAD_FIELDS if f not in keys]
    extra = sorted(keys - set(DOWNLOAD_FIELDS))
    if missing:
        errors.append(f"missing fields: {', '.join(missing)}")
    if extra:
        errors.append(f"undocumented fields: {', '.join(extra)}")

    title = d.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("title must be a non-empty string")
    elif title != title.strip():
        errors.append("title has surrounding whitespace")

    size = d.get("fileSize")
    if not isinstance(size, str) or not FILE_SIZE_RE.match(size):
        errors.append(f"fileSize must look like '6.98 GB', got {size!r}")

    if "uploadDate" in d and parse_iso8601(d.get("uploadDate")) is None:
        errors.append(f"uploadDate is not ISO 8601: {d.get('uploadDate')!r}")

    uris = d.get("uris")
    if not isinstance(uris, list) or not uris:
        errors.append("uris must be a non-empty array of strings")
    else:
        if len(set(map(str, uris))) != len(uris):
            errors.append("uris contains duplicates")
        for u in uris:
            if not isinstance(u, str):
                errors.append(f"uri is not a string: {u!r}")
            elif hoster_for(u) is None:
                errors.append(f"unsupported or malformed uri: {u}")
    return errors


def validate_source(source, minimum: int = MIN_VALID_DOWNLOADS) -> dict:
    errors: list[str] = []
    invalid: list[dict] = []
    duplicates: list[dict] = []

    if not isinstance(source, dict):
        return _result(False, ["source is not a JSON object"], [], [], 0, 0, minimum)

    extra = sorted(set(source) - set(TOP_LEVEL_FIELDS))
    missing = [f for f in TOP_LEVEL_FIELDS if f not in source]
    if missing:
        errors.append(f"missing top-level fields: {', '.join(missing)}")
    if extra:
        errors.append(f"undocumented top-level fields: {', '.join(extra)}")
    name = source.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name must be a non-empty string")
    downloads = source.get("downloads")
    if not isinstance(downloads, list):
        errors.append("downloads must be an array")
        downloads = []

    title_counts = Counter()
    uri_owner: dict[str, int] = {}
    valid_unique = 0
    for i, d in enumerate(downloads):
        problems = validate_download(d)
        if problems:
            invalid.append({"index": i, "title": d.get("title") if isinstance(d, dict) else None,
                            "errors": problems})
            continue
        key = title_key(d["title"])
        title_counts[key] += 1
        dup = []
        if title_counts[key] > 1:
            dup.append(f"duplicate title {d['title']!r}")
        for u in d["uris"]:
            if u in uri_owner:
                dup.append(f"uri also used by download #{uri_owner[u]}: {u}")
            else:
                uri_owner[u] = i
        if dup:
            duplicates.append({"index": i, "title": d["title"], "errors": dup})
        else:
            valid_unique += 1

    if invalid:
        errors.append(f"{len(invalid)} invalid download(s)")
    if duplicates:
        errors.append(f"{len(duplicates)} duplicate download(s)")
    if valid_unique < minimum:
        errors.append(
            f"only {valid_unique} unique fully valid downloads; project minimum is {minimum}"
        )
    ok = not errors
    return _result(ok, errors, invalid, duplicates, len(downloads), valid_unique, minimum)


def _result(ok, errors, invalid, duplicates, total, valid_unique, minimum) -> dict:
    return {
        "valid": ok,
        "errors": errors,
        "downloadCount": total,
        "validUniqueCount": valid_unique,
        "minimumRequired": minimum,
        "invalidDownloads": invalid,
        "duplicateDownloads": duplicates,
    }


def audit_catalogue(catalogue: dict) -> dict:
    """Missing fields, duplicates and link health across the raw catalogue."""
    games = catalogue.get("games") or []
    fields = ("name", "versionLabel", "version", "description", "pageFileSize",
              "datePublished", "category", "publisher", "developer", "releaseDate")
    missing = {f: [] for f in fields}
    by_title: dict[str, list[str]] = {}
    by_uri: dict[str, list[str]] = {}
    hosters = Counter()
    unsupported = Counter()
    inactive = 0
    no_container = []
    for g in games:
        gid = g.get("id")
        for f in fields:
            if not g.get(f):
                missing[f].append(gid)
        if g.get("name"):
            by_title.setdefault(title_key(g["name"] + (g.get("versionLabel") or "")), []).append(gid)
        if not g.get("containers"):
            no_container.append(gid)
        for c in g.get("containers") or []:
            for m in c.get("mirrors") or []:
                label = m.get("hoster") or "?"
                for p in m.get("parts") or []:
                    by_uri.setdefault(p["url"], []).append(gid)
                    if not p.get("active"):
                        inactive += 1
                    if hoster_for(p["url"]) is None:
                        unsupported[label] += 1
                    else:
                        hosters[label] += 1
    return {
        "records": len(games),
        "missingFields": {k: v for k, v in missing.items() if v},
        "missingFieldCounts": {k: len(v) for k, v in missing.items() if v},
        "noDownloadContainer": no_container,
        "duplicateTitles": {k: v for k, v in by_title.items() if len(v) > 1},
        "duplicateLinks": {k: v for k, v in by_uri.items() if len(set(v)) > 1},
        "supportedLinksByHoster": dict(hosters),
        "unsupportedLinksByHoster": dict(unsupported),
        "inactiveLinks": inactive,
    }
