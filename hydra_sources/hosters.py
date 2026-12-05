"""Hosters Hydra Launcher can download from.

A link is *supported* only when its prefix is listed BOTH in the official docs
table and in the client's ``getDownloadersForUri`` source. Prefixes that only
appear in source (feature-flagged or undocumented) are listed separately and
treated as unsupported, so they can never make a record look valid.

Provenance (checked 2026-12-05):
* Docs:   https://hydralauncher.gg/docs/download-sources  ("Supported hosters")
* Source: https://github.com/hydralauncher/hydra/blob/1582ab8490bf43945539c292f5cb305cb7e67f20/src/shared/index.ts
          (getDownloadersForUri), release v4.4.3, main @ 1582ab8
          and src/shared/repack-uri-groups.ts (multipart-only prefixes).
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

HOSTER_PROVENANCE = {
    "checked": "2026-12-05",
    "docs_url": "https://hydralauncher.gg/docs/download-sources",
    "source_url": (
        "https://github.com/hydralauncher/hydra/blob/"
        "1582ab8490bf43945539c292f5cb305cb7e67f20/src/shared/index.ts"
    ),
    "hydra_release": "v4.4.3",
    "hydra_commit": "1582ab8490bf43945539c292f5cb305cb7e67f20",
}


@dataclass(frozen=True)
class Hoster:
    name: str
    prefix: str
    needs: str  # what the Hydra user needs, quoted from the docs table


# Docs table, in docs order, intersected with getDownloadersForUri.
SUPPORTED_HOSTERS: tuple[Hoster, ...] = (
    Hoster("Torrent", "magnet:", "Nothing. Or a debrid service."),
    Hoster("Gofile", "https://gofile.io", "Nothing."),
    Hoster("PixelDrain", "https://pixeldrain.com", "Nothing."),
    Hoster("Mediafire", "https://www.mediafire.com", "Nothing."),
    Hoster("FuckingFast", "https://fuckingfast.co", "Nothing."),
    Hoster("Rootz", "https://www.rootz.so", "Nothing."),
    Hoster("Archive.org", "https://archive.org/download/", "Nothing."),
    Hoster("Datanodes", "https://datanodes.to", "A Hydra account."),
    Hoster("VikingFile", "https://vikingfile.com", "Hydra Cloud."),
    Hoster("1fichier", "https://1fichier.com", "Real-Debrid."),
    # EXPERIMENTAL (owner decision 2026-12-05): in Hydra's client source
    # (getDownloadersForUri, MULTIPART_DOWNLOADERS) but not in the docs table,
    # and only enabled behind the MULTIPART_HOSTER_DOWNLOADS feature. Hydra
    # versions without it ignore these links. Ranked last so documented
    # hosters are listed first.
    Hoster("FileKeeper", "https://filekeeper.net/", "Experimental: Hydra multi-part hoster feature."),
)

# In client source but NOT in the docs table (or only behind the
# MULTIPART_HOSTER_DOWNLOADS feature flag). Not emitted.
SOURCE_ONLY_PREFIXES: tuple[str, ...] = (
    "https://fuckingfast.net",   # multipart feature only
    "https://vik1ngfile.site",   # alias in source, not in docs
)


def hoster_for(uri: str) -> Hoster | None:
    """Return the supported hoster for ``uri`` or ``None``."""
    if not isinstance(uri, str) or not uri:
        return None
    if any(ch.isspace() for ch in uri):
        return None
    for hoster in SUPPORTED_HOSTERS:
        if uri.startswith(hoster.prefix):
            if hoster.prefix == "magnet:":
                return hoster if uri.startswith("magnet:?") else None
            if not _valid_https(uri):
                return None
            # startsWith alone would accept e.g. https://datanodes.to.evil.example
            if urlsplit(uri).netloc.lower() != urlsplit(hoster.prefix).netloc:
                return None
            if hoster.name == "Archive.org" and not _archive_org_file(uri):
                return None
            return hoster
    return None


def is_supported(uri: str) -> bool:
    return hoster_for(uri) is not None


def _valid_https(uri: str) -> bool:
    parts = urlsplit(uri)
    return parts.scheme == "https" and bool(parts.netloc) and (len(parts.path) > 1 or bool(parts.query))


def _archive_org_file(uri: str) -> bool:
    # Mirrors isArchiveOrgFileUri: /download/<identifier>/<path with extension>
    path = urlsplit(uri).path
    if path.endswith("/"):
        return False
    segments = [s for s in path.split("/") if s]
    if len(segments) < 3 or segments[0] != "download":
        return False
    last = segments[-1]
    return "." in last and 1 <= len(last.rsplit(".", 1)[1]) <= 10
