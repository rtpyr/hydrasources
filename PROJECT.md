# Project: ZeiGames → Hydra download source

## Goal
Publish a valid Hydra Launcher download source (`source.json`) for the ZeiGames catalogue on GitHub Pages. Refresh it weekly and on demand. Publish only when at least 30 unique, fully valid downloads exist, and never invent links or entries. The owner has confirmed rights to all ZeiGames catalogue download links and to public hosting.

## Layout

| Path | Role |
|---|---|
| `hydra_sources/config.py` | URLs, User-Agent, HTTP and scrape defaults, `MIN_VALID_DOWNLOADS = 30` |
| `hydra_sources/http.py` | `PoliteClient`: robots.txt, per-host delay, timeout, retry with exponential backoff and Retry-After, challenge detection (`BlockedError`, never bypassed) |
| `hydra_sources/zeigames.py` | Pure HTML parsers for the `/all-games/` index and topic pages |
| `hydra_sources/zeilink.py` | Parser for the ZeiLink public container API |
| `hydra_sources/hosters.py` | Hydra-supported hoster table, with docs and source provenance |
| `hydra_sources/scraper.py` | One topic page and its ZeiLink containers → one catalogue record |
| `hydra_sources/incremental.py` | Full-index planning (new, changed, retry, removed, refresh), time and count budgets, checkpoints, coverage and completeness, index-shrink guard |
| `hydra_sources/schema.py` | Field rules shared by the converter and validator (size, ISO 8601, title key) |
| `hydra_sources/converter.py` | Catalogue → exact Hydra source, plus a conversion report (rejections with reasons, duplicates) |
| `hydra_sources/validator.py` | Strict source validation and catalogue audit (missing fields, duplicates, hoster counts) |
| `hydra_sources/cli.py` | `update`, `convert`, `validate`, `build`. `build` publishes only when coverage is complete and validation passes, swapping all outputs as one unit. Exit code 4 means incomplete. |
| `data/catalogue.json` | Full structured catalogue of every listed topic: descriptions, versions, publisher, developer, category, cover, all mirrors and dates. Includes `coverage` and `lastRun`. Generated on the first complete build (about 25 MB estimated). |
| `build/checkpoint.json` | Resume state for incomplete runs. Gitignored; CI keeps it in the Actions cache. |
| `data/validation-report.json` | Validation result, conversion report and catalogue audit from the last successful build |
| `public/source.json`, `public/index.html` | The GitHub Pages site |
| `tests/` | Offline tests and real-page fixtures (CSRF tokens and IDs redacted) |
| `.github/workflows/` | `build-source.yml` (manual, weekly, Pages), `tests.yml` |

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
- The first complete build takes about 3 hours at the polite delay, which fits in one Actions job. Later runs are incremental. Link health of unchanged topics is re-checked on a rotation of about 17 weeks at 400 topics per week.
- `uploadDate` is the topic's `datePublished`. When a game is updated, ZeiGames renames the topic, so it is re-scraped, but the publish date may stay the original one.
- Title matching to Hydra's catalogue happens on Hydra's servers and has not been verified from here.
