# Project checkpoint

**Objective:** Publish a valid Hydra Launcher download source (`source.json`) covering **all** ZeiGames game listings on GitHub Pages. Refresh it weekly and on demand, and publish only when every listed topic is covered and at least 30 unique, fully valid downloads exist. The owner has confirmed rights to the catalogue's download links and to public hosting.

**Verified work and evidence (2026-12-05):**
- The pipeline is implemented in `hydra_sources/`: scraper, incremental planner, converter, validator and CLI. See [PROJECT.md](PROJECT.md), [README.md](README.md) and the [decision note](docs/knowledge/decisions/2026-12-05-hoster-and-validation-policy.md), whose item 7 covers full-index coverage.
- **Full-index coverage (task_351039facfbf):** each run reads the whole one-page index (the live index currently lists 6,769 topics). It then:
  - removes delisted topics, scrapes new ones (newest first) and re-scrapes changed ones (by slug, search text or name);
  - retries failures and re-checks 400 oldest-checked unchanged topics;
  - stops within `--max-minutes 300` and `--max-topics`, checkpointing every 25 topics to `build/checkpoint.json` (the Actions cache in CI).
- **Publishing gate:** `build` publishes only when coverage is complete and validation passes. Otherwise it exits 4 (incomplete) or 1 (invalid or under 30) and writes nothing to `data/` or `public/`. A drop of the index below 50% aborts the run.
- **Tests:** `.venv/Scripts/python -m pytest -q` gives **99 passed**, including 16 in `tests/test_incremental.py` plus 1 new pipeline test. They cover bootstrap, a bounded run then resume with no re-fetching, the time budget, weekly new/changed/removed/refresh handling, refresh rotation, the shrink guard, 404 vs transient failures, kept last-good data, the never-publishing dev `--limit`, and the CLI gate.
- **Live smoke run** (bounded, not a full scrape): `python -m hydra_sources update --max-topics 5 --refresh 0 --checkpoint <scratch>` produced coverage `5/6769 recorded, 6764 pending`, `complete: False`, `stoppedEarly: max_topics=5 reached`, 13 requests. All 5 records were parsed with 3 mirrors each.
- **Earlier proof run:** the newest 120 topics gave 103 valid downloads, and the 17 rejected used only Filesyard or FileKeeper. Its outputs (`data/catalogue.json`, `data/validation-report.json`, `public/source.json`) were **deleted** because they covered only part of the index. No source is in the tree until the first complete build.
- **Workflows:** `build-source.yml` and `tests.yml` parse as valid YAML. They have not run on GitHub yet.

**Repository:** https://github.com/rtpyr/hydrasources (public, branch `main`). Source URL once the first complete build deploys: https://rtpyr.github.io/hydrasources/source.json

**Blockers:**
- The first full bootstrap (estimated at 3 hours) must finish before Pages serves `source.json`.
- Hydra Neo's source is not public, so Neo-specific parsing could not be verified.

**Next action:** Run "Build and deploy Hydra source" (workflow_dispatch). If it ends with exit 4 (budget hit), dispatch it again to resume. Then add https://rtpyr.github.io/hydrasources/source.json in Hydra and check that titles match games.
