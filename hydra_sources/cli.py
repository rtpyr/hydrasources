"""Command line entry point: ``python -m hydra_sources <command>``.

Commands
  update    incremental scrape (full index, bounded work) -> checkpoint only
  convert   catalogue JSON -> Hydra source file (public/zeigames.json) (+ conversion report)
  validate  check a source file (exit 1 when invalid / below minimum)
  build     update + convert + validate. Outputs are promoted into data/ and
            public/ ONLY when the catalogue covers every listed topic AND
            validation passes. Otherwise progress stays in the checkpoint.

Exit codes: 0 published, 1 validation failed, 2 bot challenge (never
bypassed), 3 network failure, 4 catalogue incomplete (resume next run).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

from .config import (
    DEFAULT_CATALOGUE_PATH,
    DEFAULT_CHECKPOINT_PATH,
    DEFAULT_REPORT_PATH,
    DEFAULT_SOURCE_PATH,
    MIN_VALID_DOWNLOADS,
    HttpSettings,
)
from .converter import convert
from .http import BlockedError, FetchError, PoliteClient
from .incremental import UpdateSettings, update_catalogue
from .sitemap import changed_topics, fetch_topic_lastmods
from .validator import audit_catalogue, validate_source

log = logging.getLogger("hydra_sources")

FAILED_REPORT_PATH = "build/validation-report.json"
EXIT_INCOMPLETE = 4


def read_json(path: str | Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: str | Path, data, compact: bool = False) -> None:
    """Atomic write (temp file + rename) so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_dump(data, compact))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _dump(data, compact: bool) -> str:
    if compact:
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def publish_together(items: list[tuple[str, object, bool]]) -> None:
    """Replace several files as one unit.

    All new contents are written to temp files first. Existing files are
    moved aside, then the temp files are renamed into place. If any step
    fails, files already promoted are restored from their backups, so the
    published set is either entirely old or entirely new.
    """
    staged: list[tuple[Path, Path]] = []
    backups: list[tuple[Path, Path | None]] = []
    try:
        for path, data, compact in items:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(_dump(data, compact))
            staged.append((path, Path(tmp)))
        for path, tmp in staged:
            backup = None
            if path.exists():
                backup = path.with_name(path.name + ".bak")
                os.replace(path, backup)
            backups.append((path, backup))
            os.replace(tmp, path)
    except BaseException:
        for path, backup in reversed(backups):
            try:
                if backup is not None:
                    os.replace(backup, path)
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                log.exception("rollback failed for %s", path)
        for _, tmp in staged:
            tmp.unlink(missing_ok=True)
        raise
    for _, backup in backups:
        if backup is not None:
            backup.unlink(missing_ok=True)


def _client(args) -> PoliteClient:
    return PoliteClient(
        HttpSettings(timeout=args.timeout, delay=args.delay, retries=args.retries)
    )


def load_baseline(catalogue_path: str, checkpoint_path: str) -> dict | None:
    """The newer of the published catalogue and the resume checkpoint."""
    candidates = []
    for path in (catalogue_path, checkpoint_path):
        try:
            data = read_json(path)
        except FileNotFoundError:
            continue
        except ValueError:
            log.warning("ignoring unreadable %s", path)
            continue
        if isinstance(data, dict) and isinstance(data.get("games"), list):
            candidates.append((data.get("finishedAt") or "", path, data))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0])
    _, path, data = candidates[-1]
    log.info("baseline: %s (%d records, finished %s)", path, len(data["games"]), data.get("finishedAt"))
    return data


def set_output(name: str, value: str) -> None:
    """Expose a step output to GitHub Actions (no-op elsewhere)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def _update(args) -> dict | None:
    """Run the incremental update. Returns None when --only-if-changed finds
    nothing to do (nothing is fetched beyond the sitemap, nothing written)."""
    client = _client(args)
    baseline = load_baseline(args.catalogue, args.checkpoint)
    lastmods = None
    if args.sitemap:
        try:
            lastmods = fetch_topic_lastmods(client)
        except BlockedError:
            raise
        except (FetchError, ValueError) as exc:
            log.warning("sitemap unavailable (%s); edits that keep the title are not detected this run", exc)

    if args.only_if_changed:
        published = _read_optional(args.catalogue)
        if not (published and (published.get("coverage") or {}).get("complete")):
            log.info("--only-if-changed: no complete published catalogue yet; skipping (the full build handles bootstrap)")
            return None
        if lastmods is None:
            log.info("--only-if-changed: sitemap unavailable; skipping until the next run")
            return None
        changed = changed_topics(published, lastmods)
        if not changed:
            log.info("--only-if-changed: sitemap shows no new or edited topics; nothing to do")
            return None
        log.info("--only-if-changed: %d topic(s) new or edited per sitemap: %s%s", len(changed),
                 ", ".join(map(str, changed[:10])), " ..." if len(changed) > 10 else "")

    settings = UpdateSettings(
        max_topics=args.max_topics, max_minutes=args.max_minutes,
        refresh=args.refresh, limit=args.limit,
    )
    return update_catalogue(
        client, baseline, settings,
        checkpoint=lambda cat: write_json(args.checkpoint, cat),
        sitemap=lastmods,
    )


def _read_optional(path: str) -> dict | None:
    try:
        data = read_json(path)
    except (FileNotFoundError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _coverage_line(catalogue: dict) -> str:
    c = catalogue.get("coverage") or {}
    return (f"coverage {c.get('recorded', '?')}/{c.get('listed', '?')} recorded, "
            f"{c.get('pending', '?')} pending, {c.get('failingTopics', 0)} failing")


def cmd_update(args) -> int:
    catalogue = _update(args)
    if catalogue is None:
        return 0
    log.info("checkpoint %s: %s", args.checkpoint, _coverage_line(catalogue))
    return 0 if catalogue["coverage"]["complete"] else EXIT_INCOMPLETE


def cmd_convert(args) -> int:
    source, report = convert(read_json(args.catalogue))
    write_json(args.source, source, compact=args.compact)
    log.info("wrote %s (%d downloads, %d rejected)", args.source, report["emitted"], report["rejected"])
    return 0


def cmd_validate(args) -> int:
    result = validate_source(read_json(args.source), minimum=args.minimum)
    print(json.dumps({k: result[k] for k in ("valid", "errors", "downloadCount", "validUniqueCount", "minimumRequired")}, indent=2))
    return 0 if result["valid"] else 1


def cmd_build(args) -> int:
    if args.from_catalogue:
        catalogue = read_json(args.from_catalogue)
    else:
        catalogue = _update(args)
    set_output("published", "false")
    if catalogue is None:
        return 0
    coverage = catalogue.get("coverage") or {}
    if not coverage.get("complete"):
        log.error("catalogue incomplete (%s); nothing published. Progress kept in %s; "
                  "re-run to resume.", _coverage_line(catalogue), args.checkpoint)
        return EXIT_INCOMPLETE
    source, conversion = convert(catalogue)
    validation = validate_source(source, minimum=args.minimum)
    report = {
        "valid": validation["valid"],
        "scrapedAt": catalogue.get("scrapedAt"),
        "coverage": coverage,
        "lastRun": catalogue.get("lastRun"),
        "hosterPolicy": catalogue.get("hosterPolicy"),
        "validation": validation,
        "conversion": conversion,
        "catalogueAudit": audit_catalogue(catalogue),
    }
    if not validation["valid"]:
        write_json(FAILED_REPORT_PATH, report)
        log.error("validation FAILED: %s", "; ".join(validation["errors"]))
        log.error("nothing published; report at %s", FAILED_REPORT_PATH)
        return 1
    publish_together(
        [
            (args.catalogue, catalogue, False),
            (args.source, source, args.compact),
            (args.report, report, False),
        ]
    )
    log.info(
        "validation passed: %d unique valid downloads (minimum %d); wrote %s, %s, %s",
        validation["validUniqueCount"], args.minimum, args.catalogue, args.source, args.report,
    )
    set_output("published", "true")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hydra_sources", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def net(sp):
        d = HttpSettings()
        u = UpdateSettings()
        sp.add_argument("--max-topics", type=int, default=u.max_topics,
                        help="topic pages to fetch this run (0 = no limit; default %(default)s)")
        sp.add_argument("--max-minutes", type=float, default=u.max_minutes,
                        help="stop starting new topics after this many minutes (0 = no limit; default %(default)s)")
        sp.add_argument("--refresh", type=int, default=u.refresh,
                        help="unchanged topics re-checked per run, oldest first (default %(default)s)")
        sp.add_argument("--limit", type=int, default=0,
                        help="DEV ONLY: restrict the index to the newest N topics; such runs never publish")
        sp.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT_PATH)
        sp.add_argument("--no-sitemap", dest="sitemap", action="store_false",
                        help="do not read the sitemap (edits that keep the title go unnoticed)")
        sp.add_argument("--only-if-changed", action="store_true",
                        help="read the sitemap first and stop unless a listed topic is new or edited "
                             "(needs a complete published catalogue; used by the hourly run)")
        sp.add_argument("--delay", type=float, default=d.delay, help="seconds between requests per host")
        sp.add_argument("--timeout", type=float, default=d.timeout)
        sp.add_argument("--retries", type=int, default=d.retries)

    sp = sub.add_parser("update", help="incremental scrape into the checkpoint (never publishes)")
    net(sp)
    sp.add_argument("--catalogue", default=DEFAULT_CATALOGUE_PATH, help="published catalogue used as baseline")
    sp.set_defaults(func=cmd_update)

    sp = sub.add_parser("convert", help="catalogue -> Hydra source file (public/zeigames.json)")
    sp.add_argument("--catalogue", default=DEFAULT_CATALOGUE_PATH)
    sp.add_argument("--source", default=DEFAULT_SOURCE_PATH)
    sp.add_argument("--compact", action="store_true")
    sp.set_defaults(func=cmd_convert)

    sp = sub.add_parser("validate", help="validate a Hydra source file (public/zeigames.json)")
    sp.add_argument("--source", default=DEFAULT_SOURCE_PATH)
    sp.add_argument("--minimum", type=int, default=MIN_VALID_DOWNLOADS)
    sp.set_defaults(func=cmd_validate)

    sp = sub.add_parser("build", help="scrape + convert + validate, publish only if valid")
    net(sp)
    sp.add_argument("--from-catalogue", help="skip scraping and rebuild from this catalogue file")
    sp.add_argument("--catalogue", default=DEFAULT_CATALOGUE_PATH)
    sp.add_argument("--source", default=DEFAULT_SOURCE_PATH)
    sp.add_argument("--report", default=DEFAULT_REPORT_PATH)
    sp.add_argument("--minimum", type=int, default=MIN_VALID_DOWNLOADS)
    sp.add_argument("--compact", action="store_true")
    sp.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except BlockedError as exc:
        log.error("stopped: %s", exc)
        return 2
    except FetchError as exc:
        log.error("network failure: %s", exc)
        return 3


if __name__ == "__main__":
    sys.exit(main())
