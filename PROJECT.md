# Project: ZeiGames → Hydra download source

## Goal
Publish a valid Hydra Launcher download source (`zeigames.json`) for the ZeiGames catalogue on GitHub Pages. Check for changes hourly, run a full refresh daily, and support on-demand runs. Publish only when at least 30 unique, fully valid downloads exist, and never invent links or entries. The owner has confirmed rights to all ZeiGames catalogue download links and to public hosting.

## Layout

| Path | Role |
|---|---|
| `hydra_sources/config.py` | URLs, User-Agent, HTTP and scrape defaults, `MIN_VALID_DOWNLOADS = 30` |
| `hydra_sources/http.py` | `PoliteClient`: robots.txt, per-host delay, timeout, retry with exponential backoff and Retry-After, challenge detection (`BlockedError`, never bypassed) |
| `hydra_sources/zeigames.py` | Pure HTML parsers for the `/all-games/` index and topic pages |
| `hydra_sources/zeilink.py` | Parser for the ZeiLink public container API |
| `hydra_sources/hosters.py` | Hydra-supported hoster table, with docs and source provenance |
| `hydra_sources/scraper.py` | One topic page and its ZeiLink containers → one catalogue record |
| `hydra_sources/sitemap.py` | Reads the ZeiGames topic sitemap (about 15 small XML files). Supplies per-topic `lastmod` for edit detection and the hourly "anything changed?" gate |
| `hydra_sources/incremental.py` | Full-index planning (new, changed, retry, removed, refresh), time and count budgets, checkpoints, coverage and completeness, index-shrink guard |
| `hydra_sources/schema.py` | Field rules shared by the converter and validator (size, ISO 8601, title key) |
| `hydra_sources/converter.py` | Catalogue → exact Hydra source, plus a conversion report (rejections with reasons, duplicates) |
| `hydra_sources/validator.py` | Strict source validation and catalogue audit (missing fields, duplicates, hoster counts) |
| `hydra_sources/cli.py` | `update`, `convert`, `validate`, `build`. `build` publishes only when coverage is complete and validation passes, swapping all outputs as one unit. Exit code 4 means incomplete. |
| `data/catalogue.json` | Full structured catalogue of every listed topic: descriptions, versions, publisher, developer, category, cover, all mirrors and dates. Includes `coverage` and `lastRun`. Generated on the first complete build (about 25 MB estimated). |
| `build/checkpoint.json` | Resume state for incomplete runs. Gitignored; CI keeps it in the Actions cache. |
| `data/validation-report.json` | Validation result, conversion report and catalogue audit from the last successful build |
| `public/zeigames.json`, `public/index.html` | The GitHub Pages site |
| `tests/` | Offline tests and real-page fixtures (CSRF tokens and IDs redacted) |
| `.github/workflows/` | `build-source.yml` (manual, hourly quick check, daily full, Pages), `tests.yml` |

## Data contracts

**Hydra source** (as documented at https://hydralauncher.gg/docs/download-sources):
```json
{"name": "ZeiGames", "downloads": [{"title": "HARMA (v0.7.3.10)", "fileSize": "464.9 MB",
  "uris": ["https://datanodes.to/…", "https://vikingfile.com/f/…"], "uploadDate": "2026-12-05T05:40:32.000Z"}]}
```

**Catalogue record** (`data/catalogue.json` → `games[]`): `id`, `topicId`, `topicUrl`, `topicTitle`, `name`, `versionLabel`, `releaseName`, `version`, `releaseDate`, `publisher`, `developer`, `basedOn`, `category`, `description`, `coverImage`, `pageFileSize`, `datePublished`, `dateModified`, `otherLinks`, `indexFingerprint`, `checkedAt`, `lastAttemptAt`, `attempts`, `lastRefreshError`, `containers[]` (`url`, `title`, `error`, `mirrors[]` (`hoster`, `hosterName`, `parts[]` (`url`, `fileName`, `fileSize`, `label`, `active`, `hydraHoster`))), `scrapeErrors[]`.

## Decisions and research
- [Hoster, conversion and publishing policy](docs/knowledge/decisions/2026-12-05-hoster-and-validation-policy.md)
- [ZeiGames structure and Hydra format research](docs/knowledge/research/2026-12-05-zeigames-and-hydra-format.md)

## Known limits
- The Hydra Neo client source is not public (`hydralauncher/hydra-neo` returns 404), so the hoster table follows the docs and the Electron client v4.4.3.
- The first complete build takes about 3 hours at the polite delay, which fits in one Actions job. Later runs are incremental. Link health of unchanged topics is re-checked on a rotation of about 45 days at 150 topics per daily run (about 5 minutes per run).
- `uploadDate` is the topic's `datePublished`. When a game is updated, ZeiGames renames the topic, so it is re-scraped, but the publish date may stay the original one.
- Title matching to Hydra's catalogue happens on Hydra's servers and has not been verified from here.

## Operations

```sh
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt   # .venv/bin/ on Linux/macOS
.venv/Scripts/python -m pytest -q                    # offline tests
.venv/Scripts/python -m hydra_sources build          # incremental update of all listed topics, convert, validate, publish locally
```

| Command | What it does |
|---|---|
| `build [--max-minutes M] [--max-topics N] [--refresh N]` | Updates the catalogue from the full index, then converts and validates. Defaults: 300 minutes, no topic cap, 150 refreshes. Writes `data/` and `public/zeigames.json` together, and only when every listed topic is covered and validation passes. |
| `build --from-catalogue FILE` | Rebuilds offline from a complete catalogue. |
| `update` | Runs the incremental scrape into `build/checkpoint.json` only. Never publishes. |
| `--only-if-changed` | Reads the sitemap first and stops (exit 0, nothing written) unless a listed game is new or edited since its last check. Needs a complete published catalogue. Used by the hourly run. |
| `--no-sitemap` | Skips the sitemap. Edits that keep the title then go unnoticed until the rotating re-check. |
| `convert` / `validate` | Individual stages. `validate` exits with 1 when the source is invalid. |
| `--limit N` | Dev only: restricts the run to the newest N topics. Never publishes. |

Exit codes: 0 published; 1 validation failed (for example fewer than 30 valid downloads); 2 bot challenge (never bypassed); 3 network failure or suspiciously shrunken index; 4 catalogue incomplete (re-run to resume).

**Each run:**
- Fetches the one-page index and compares it with the newer of `data/catalogue.json` and `build/checkpoint.json`.
- Removes delisted topics, scrapes new ones (newest first), re-scrapes changed ones (slug, search text or name differ), and retries failures.
- Reads the sitemap. A topic whose `lastmod` is later than its `checkedAt` is re-scraped ("edited"), which catches replaced links that keep the title. If the sitemap is unavailable the run continues without it.
- Re-checks the `--refresh` oldest-checked unchanged topics.
- Checkpoints every 25 topics.

**Edge cases:**
- A topic that returns HTTP 4xx, or fails in 3 runs, counts as covered but is never published.
- If an unchanged topic's re-check fails, its last good record is kept.
- An index drop below 50% of the previous count aborts the run.

**Politeness:**
- Requests send a descriptive User-Agent and respect robots.txt.
- 1.5 s delay per host and a 30 s timeout.
- 3 retries with exponential backoff, honouring `Retry-After` in both seconds and HTTP-date forms.
- Redirects are followed one hop at a time, each with its own robots.txt check and delay.
- No login and no captcha or challenge bypass.

**GitHub Actions:**
- `build-source.yml` has two schedules:
  - **Quick, hourly at :23:** reads only the sitemap (about 15 requests, 1.1 MB). If no listed game is new or edited it stops without committing; otherwise it scrapes just those games and publishes. It never bootstraps.
  - **Full, daily at 17:00 UTC (midnight Thailand):** index plus sitemap, new, changed and edited games, and a re-check of 150 old games.
  - Manual runs choose `mode` (full or quick), `max_minutes`, `max_topics` and `refresh`. Job limit is 350 minutes.
  - Both schedules share one concurrency group, so they never run at once. GitHub keeps only one queued run per group, so while a long run is active a newer queued run replaces an older one.
- The checkpoint is restored from and saved to the Actions cache, even when a run fails.
- The checkpoint is saved to the cache only when a run did not finish.
- On success the workflow commits `data/` and `public/zeigames.json`, then deploys `public/` to Pages.
- On any failure nothing is committed or deployed, and the report and checkpoint are uploaded as an artifact.
- `tests.yml` runs the tests and validates the committed `zeigames.json` on each push to `main` and on pull requests.
- Repo setup: Pages source is "GitHub Actions"; `github-actions[bot]` must be able to push to `main`.
