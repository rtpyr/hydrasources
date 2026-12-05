# Project checkpoint

**Objective:** Publish a valid Hydra Launcher download source (`zeigames.json`) covering **all** ZeiGames game listings on GitHub Pages. Check for changes hourly, run a full refresh daily, and support on-demand runs, and publish only when every listed topic is covered and at least 30 unique, fully valid downloads exist. The owner has confirmed rights to the catalogue's download links and to public hosting.

**Verified work and evidence (2026-12-05):**
- The pipeline is implemented in `hydra_sources/`: scraper, incremental planner, converter, validator and CLI. See [PROJECT.md](PROJECT.md), [README.md](README.md) and the [decision note](docs/knowledge/decisions/2026-12-05-hoster-and-validation-policy.md), whose item 7 covers full-index coverage.
- **Full-index coverage (task_351039facfbf):** each run reads the whole one-page index (the live index currently lists 6,769 topics). It then:
  - removes delisted topics, scrapes new ones (newest first) and re-scrapes changed ones (by slug, search text or name);
  - retries failures and re-checks 150 oldest-checked unchanged topics;
  - stops within `--max-minutes 300` and `--max-topics`, checkpointing every 25 topics to `build/checkpoint.json` (the Actions cache in CI).
- **Publishing gate:** `build` publishes only when coverage is complete and validation passes. Otherwise it exits 4 (incomplete) or 1 (invalid or under 30) and writes nothing to `data/` or `public/`. A drop of the index below 50% aborts the run.
- **Schedule (2026-12-05):** an hourly quick run (sitemap-gated; scrapes only new or edited listed games) and a daily full run at 17:00 UTC (midnight Thailand). A live sitemap check read 6,900 topics from 14 files in 16 requests.
- **Tests:** `.venv/Scripts/python -m pytest -q` gives **109 passed** (10 in `tests/test_sitemap.py`), including 16 in `tests/test_incremental.py` plus 1 new pipeline test. They cover bootstrap, a bounded run then resume with no re-fetching, the time budget, weekly new/changed/removed/refresh handling, refresh rotation, the shrink guard, 404 vs transient failures, kept last-good data, the never-publishing dev `--limit`, and the CLI gate.
- **Live smoke run** (bounded, not a full scrape): `python -m hydra_sources update --max-topics 5 --refresh 0 --checkpoint <scratch>` produced coverage `5/6769 recorded, 6764 pending`, `complete: False`, `stoppedEarly: max_topics=5 reached`, 13 requests. All 5 records were parsed with 3 mirrors each.
- **Earlier proof run:** the newest 120 topics gave 103 valid downloads, and the 17 rejected used only Filesyard or FileKeeper. Its outputs (`data/catalogue.json`, `data/validation-report.json`, `public/source.json`) were **deleted** because they covered only part of the index. No source is in the tree until the first complete build.
- **Workflows:** test runs on GitHub passed (99 tests). Two bootstrap runs were cancelled after pushes, each saving its checkpoint (cancelled at game 291 and at 565 more, about 840 in total). Bootstrap run `47491679379` on `3ffef1e` is in progress and resumes from the cached checkpoint.

**Repository:** https://github.com/rtpyr/hydrasources (public, branch `main`, Pages set to GitHub Actions). The source file was renamed at the owner's request on 2026-12-05: Pages will serve https://rtpyr.github.io/hydrasources/zeigames.json. The name `source.json` is no longer produced, and it was never published.

**Open question:** a coordinator note asked to rename the repo to `hydra-sources`. The owner's latest request uses the `hydrasources` URL, so the rename is on hold until the owner confirms. Renaming would change the Pages URL.

**Blockers:**
- The bootstrap must finish before Pages serves `zeigames.json`. If run `47491679379` exits 4, re-dispatch it to resume from the cached checkpoint.
- Hydra Neo's source is not public, so Neo-specific parsing could not be verified.

**Next action:** Monitor run `47491679379` to completion, resuming it if it hits the time budget. Verify that https://rtpyr.github.io/hydrasources/zeigames.json returns HTTP 200 with valid Hydra JSON, then add it in Hydra and check title matching.
