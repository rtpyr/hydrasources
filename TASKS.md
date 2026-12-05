# Tasks

## Done (2026-12-05)
- [x] Inspected the live ZeiGames HTML (index, topic pages, robots.txt) and the ZeiLink container API.
- [x] Checked Hydra's official docs (`hydralauncher.gg/docs/download-sources`) and client source (v4.4.3 @ `1582ab8`), and recorded the hoster provenance.
- [x] Built the modular scraper (`http`, `zeigames`, `zeilink`, `scraper`) with robots.txt checks, per-host delay, timeouts, retry with backoff (numeric and HTTP-date Retry-After), hop-by-hop redirects, and a challenge stop.
- [x] Built the structured catalogue (`data/catalogue.json`), which keeps descriptions, versions and all mirrors.
- [x] Built the exact Hydra converter (documented fields only, supported and active links only, duplicate handling, no mixed-hoster multi-part).
- [x] Built the strict validator and catalogue audit, with the project's 30-download minimum.
- [x] Made `build` publish only after validation passes, and swap all three outputs as one unit.
- [x] Wrote 82 offline tests, including regressions for the audit findings: redirects, Retry-After dates, mixed-hoster multi-part, all-or-nothing publish.
- [x] Added GitHub Actions: `build-source.yml` (manual, weekly, commits on success, Pages deploy) and `tests.yml`.
- [x] Ran the live pipeline on the newest 120 topics as a proof run: 103 valid downloads. Those outputs were later removed because they did not cover the whole index.
- [x] Switched to full-index coverage maintained incrementally (task_351039facfbf):
  - planner for new, changed, retry, removed and refresh topics, with time and count budgets and checkpoints every 25 topics
  - completeness gate (exit code 4) and an index-shrink guard
  - Actions cache for resume, with a 300-minute budget inside a 350-minute job
  - 17 new offline tests on a synthetic site
  - a bounded live smoke test of 5 topics
- [x] Wrote README.md, PROJECT.md, the knowledge notes and STATE.md.

## Done (2026-12-05)
- [x] Public repository exists at https://github.com/rtpyr/hydrasources, pushed as `main`.
- [x] Pages set to build from GitHub Actions.
- [x] Moved the schedule to daily at midnight Thailand, then added an hourly sitemap-gated quick update. 109 tests pass, and a live sitemap parse read 6,900 topics in 16 requests.
- [x] Renamed the published source to `public/zeigames.json` (owner request, 2026-12-05).
- [x] Full index bootstrap completed and deployed by run https://github.com/rtpyr/hydrasources/actions/runs/47491679379: 6,770/6,770 covered, 0 pending, 3 permanent page failures; 3,434 unique valid downloads, no validation errors or duplicates.
- [x] Verified `https://rtpyr.github.io/hydrasources/zeigames.json`: HTTP 200, valid JSON, 3,434 records pass the source validator.

## Open (owner)
- [ ] Add the source URL in Hydra Settings â†’ Download sources and confirm title matching/download options.

## Later / optional
- [ ] Watch the size of `data/catalogue.json` (about 25 MB estimated for 6.8k topics). If repository growth becomes a problem, trim descriptions or split the file.
- [ ] Tune `refresh`: 150 per daily run re-checks every topic about every 45 days.
- [ ] Revisit the hoster table when Hydra Neo's source is published, or when the docs add Filesyard or FileKeeper.
- [ ] Consider emitting `uriGroups` if Hydra documents it for source files.
