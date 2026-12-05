# Hoster, conversion and publishing policy

**Status:** accepted 2026-12-05 (implementation task task_dfb8baa311ce)

## Decisions

1. **Supported hosters are the intersection of the docs table and the client source.** Prefixes found only in source, such as `filekeeper.net`, `fuckingfast.net` and `vik1ngfile.site`, are treated as unsupported. Links must use `https`, match the hoster's exact host (not just the `startsWith` prefix), and contain no spaces. ZeiLink links with `isActive: false` are dropped.
   - **Exception (owner decision, 2026-12-05):** `https://filekeeper.net/` is included as an *experimental* hoster. It is in the client source but only enabled behind the `MULTIPART_HOSTER_DOWNLOADS` feature, and Hydra versions without that feature ignore the links. This adds about 225 games that ZeiGames hosts only on Filesyard, FileKeeper and FileDitch.
   - *Alternative:* use the source list alone. Rejected because those prefixes are undocumented and some only work behind a feature flag.
2. **The published source (`public/zeigames.json`) emits only documented fields** (`name`, `downloads[].title/fileSize/uris/uploadDate`). `uriGroups` is not emitted, because it is a client model field that the docs do not mention. Descriptions, versions, publisher, developer, category, cover image, all mirrors (including unsupported ones) and dates are kept in `data/catalogue.json`.
3. **Mirrors:** each single-file mirror becomes one `uris` entry, in docs-table order. A multi-part mirror is emitted only when no single-file mirror exists. In that case the parts of one hoster are listed in order, as described under the docs' "Multi-part downloads" section. Parts from different hosters are never mixed.
4. **Titles** are `"<name> (<label>)"`, taken from the topic heading `"<name> Free Download (<label>)"`. **fileSize** is ZeiLink's per-file size when all chosen mirrors agree, and the page's "DOWNLOAD AREA" size otherwise. **uploadDate** is the topic's JSON-LD `datePublished`, written as `YYYY-MM-DDTHH:MM:SS.mmmZ`.
5. **Rejections, not guesses:** a record is dropped, with reasons recorded, when it has a scrape error, no container, no usable link, no title, or an invalid size or date. **Duplicates** are records with the same normalised title or a shared link. The newest upload is kept.
6. **Publishing gate (project rule):** at least 30 unique, fully valid downloads, and every emitted download must pass. On failure nothing in `data/` or `public/` is written. The report goes to `build/` (gitignored), and CI neither commits nor deploys.
7. **Scope: every listed topic, maintained incrementally** (revised 2026-12-05, task task_351039facfbf; replaces "newest 120 topics").
   - Each run reads the full one-page index. It then removes delisted topics, scrapes new topics (newest first), re-scrapes topics whose listing changed (URL slug, search text or name), retries failures, and re-checks the `--refresh` oldest-checked unchanged topics.
   - Work is bounded by `--max-minutes` (300 in CI, inside a 350-minute job) and `--max-topics`. A checkpoint is written every 25 topics.
   - **Completeness gate:** publish only when every listed topic has a current record. A topic with HTTP 4xx, or one that failed in 3 runs, counts as covered and is rejected at conversion. If an unchanged topic's refresh fails, its last good record is kept. If the index drops below 50% of the previous count, the run aborts.
   - **Resume state** is `build/checkpoint.json`. It is gitignored and kept in the Actions cache, so unvalidated data is never committed.
   - *Alternatives:*
     - Scrape everything every week: about 3 hours of load each week and a single point of failure. Rejected.
     - Commit partial catalogues: this conflicts with "commit only from a successful validation run". Rejected.
     - Publish whatever has been scraped so far: this would publish a partial source. Rejected.

8. **Hourly change detection through the sitemap** (2026-12-05, owner request).
   - ZeiGames posts about 17 new or updated games a day, spread across all hours (sitemap `lastmod`, last 60 days), so no single run time catches them all.
   - The topic sitemap (about 15 files, 1.1 MB, sorted by topic ID, not by date) gives per-topic `lastmod`. The hourly run stops after reading it unless a listed game's `lastmod` is later than its `checkedAt`, or a topic is newer than the last run.
   - Unknown topic IDs (non-game forum posts) count only when newer than the catalogue, so each triggers at most one build.
   - The full daily run also uses `lastmod` to re-scrape edited topics whose titles did not change.
   - *Alternatives:*
     - Fixed daily timing: misses about 23 hours of updates. Rejected.
     - Hourly full runs: about 24 fetches of the 4 MB index a day, plus a commit every run. Rejected.
     - The sitemap index's own per-file `lastmod`: it is the regeneration time, not a content change, so it can't signal anything. Rejected.

## Evidence
See [research note](../research/2026-12-05-zeigames-and-hydra-format.md). Unit tests cover each rule: `tests/test_hosters.py`, `tests/test_converter.py`, `tests/test_validator.py`, `tests/test_pipeline.py`, `tests/test_incremental.py`, `tests/test_sitemap.py` (with the synthetic site in `tests/fakesite.py`).
