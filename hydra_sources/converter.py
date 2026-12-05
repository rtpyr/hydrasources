"""Convert the catalogue into an exact Hydra download source.

Only the documented fields are emitted. Catalogue-only data (descriptions,
versions, publisher, unsupported mirrors, ...) stays in the catalogue.

Rules
* A link is used only if it is ``isActive`` on ZeiLink AND its prefix is a
  supported Hydra hoster (see hosters.py). Unsupported or inactive links are
  dropped and can never make a record valid.
* Single-file mirrors become one ``uris`` entry each (alternative mirrors).
* Multi-part mirrors (several links on one hoster) are only emitted when no
  single-file mirror exists; then the first complete supported multi-part
  mirror's parts become ``uris`` (the docs' "Multi-part downloads" behaviour).
  Mixing parts of different hosters is never done.
* A record without title, valid size, valid upload date or at least one usable
  link is rejected with reasons. Nothing is invented.
* Duplicates (same normalised title, or a link already used by another record)
  keep the newest upload and reject the rest.
"""

from __future__ import annotations

from .config import SOURCE_NAME
from .hosters import SUPPORTED_HOSTERS, hoster_for
from .schema import format_iso8601, normalize_size, parse_iso8601, title_key

_HOSTER_RANK = {h.name: i for i, h in enumerate(SUPPORTED_HOSTERS)}


def hydra_title(record: dict) -> str | None:
    name = (record.get("name") or "").strip()
    if not name:
        return None
    label = (record.get("versionLabel") or "").strip()
    return f"{name} ({label})" if label else name


def select_uris(record: dict) -> tuple[list[str], list[dict], list[str], bool]:
    """Return (uris, chosen_parts, notes, is_multipart)."""
    notes: list[str] = []
    singles: list[tuple[int, dict]] = []
    multis: list[tuple[int, list[dict]]] = []
    for container in record.get("containers") or []:
        for mirror in container.get("mirrors") or []:
            parts = mirror.get("parts") or []
            if not parts:
                continue
            label = mirror.get("hosterName") or mirror.get("hoster")
            supported = [hoster_for(p.get("url", "")) for p in parts]
            if not all(supported):
                notes.append(f"unsupported hoster: {label}")
                continue
            if not all(p.get("active") for p in parts):
                notes.append(f"inactive link: {label}")
                continue
            if len({h.name for h in supported}) != 1:
                notes.append(f"multi-part mirror mixes hosters: {label}")
                continue
            rank = _HOSTER_RANK[supported[0].name]
            if len(parts) == 1:
                singles.append((rank, parts[0]))
            else:
                multis.append((rank, parts))

    if singles:
        singles.sort(key=lambda x: x[0])
        chosen, uris = [], []
        for _, part in singles:
            if part["url"] not in uris:
                uris.append(part["url"])
                chosen.append(part)
        if multis:
            notes.append("multi-part mirrors not emitted (single-file mirrors exist)")
        return uris, chosen, notes, False
    if multis:
        multis.sort(key=lambda x: x[0])
        parts = multis[0][1]
        notes.append(f"multi-part download: {len(parts)} parts from one hoster")
        return [p["url"] for p in parts], parts, notes, True
    return [], [], notes, False


def _file_size(record: dict, chosen: list[dict], multipart: bool) -> str | None:
    if chosen and not multipart:
        sizes = {normalize_size(p.get("fileSize")) for p in chosen}
        sizes.discard(None)
        if len(sizes) == 1:
            return sizes.pop()
    return normalize_size(record.get("pageFileSize"))


def convert_record(record: dict) -> tuple[dict | None, list[str], list[str]]:
    """Return (download or None, rejection reasons, notes)."""
    reasons: list[str] = []
    if record.get("scrapeErrors"):
        reasons.extend(f"scrape error: {e}" for e in record["scrapeErrors"])
    title = hydra_title(record)
    if not title:
        reasons.append("missing title")
    uris, chosen, notes, multipart = select_uris(record)
    if not record.get("containers"):
        reasons.append("no download container on page")
    if not uris:
        reasons.append("no active link on a supported Hydra hoster")
    size = _file_size(record, chosen, multipart)
    if not size:
        reasons.append("missing or invalid file size")
    uploaded = parse_iso8601(record.get("datePublished") or "")
    if uploaded is None:
        reasons.append("missing or invalid upload date")
    if reasons:
        return None, reasons, notes
    return (
        {
            "title": title,
            "fileSize": size,
            "uris": uris,
            "uploadDate": format_iso8601(uploaded),
        },
        [],
        notes,
    )


def convert(catalogue: dict, name: str = SOURCE_NAME) -> tuple[dict, dict]:
    """Return (hydra_source, conversion_report)."""
    accepted: list[tuple[dict, dict]] = []
    rejected: list[dict] = []
    for record in catalogue.get("games") or []:
        download, reasons, notes = convert_record(record)
        if download is None:
            rejected.append({"id": record.get("id"), "topicUrl": record.get("topicUrl"),
                             "name": record.get("name"), "reasons": reasons, "notes": notes})
        else:
            accepted.append((record, {"download": download, "notes": notes}))

    # newest first, so duplicates keep the most recent upload
    accepted.sort(key=lambda x: x[1]["download"]["uploadDate"], reverse=True)
    seen_titles: dict[str, str] = {}
    seen_uris: dict[str, str] = {}
    downloads: list[dict] = []
    emitted: list[dict] = []
    for record, item in accepted:
        d = item["download"]
        key = title_key(d["title"])
        dup_reason = None
        if key in seen_titles:
            dup_reason = f"duplicate title of {seen_titles[key]}"
        else:
            clash = next((u for u in d["uris"] if u in seen_uris), None)
            if clash:
                dup_reason = f"duplicate link {clash} also used by {seen_uris[clash]}"
        if dup_reason:
            rejected.append({"id": record.get("id"), "topicUrl": record.get("topicUrl"),
                             "name": record.get("name"), "reasons": [dup_reason],
                             "notes": item["notes"]})
            continue
        seen_titles[key] = record.get("id")
        for u in d["uris"]:
            seen_uris[u] = record.get("id")
        downloads.append(d)
        emitted.append({"id": record.get("id"), "title": d["title"], "notes": item["notes"]})

    source = {"name": name, "downloads": downloads}
    report = {
        "catalogueRecords": len(catalogue.get("games") or []),
        "emitted": len(downloads),
        "rejected": len(rejected),
        "emittedRecords": emitted,
        "rejectedRecords": rejected,
    }
    return source, report
