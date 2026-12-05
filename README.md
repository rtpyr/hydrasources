# Hydra Sources: ZeiGames

This project builds a [Hydra Launcher](https://hydralauncher.gg/docs/download-sources) download source from the ZeiGames catalogue and publishes it on GitHub Pages as `source.json`. The project owner has confirmed they have rights to the ZeiGames catalogue download links and to public hosting of them.

```
ZeiGames /all-games/ (full index, 1 request) ──► plan: new / changed / removed / refresh
           │                                              │ bounded by --max-minutes / --max-topics
           └── topic pages ──► ZeiLink container API ◄────┘
                            │
                 build/checkpoint.json (resume state, never published)
                            │ only when every listed topic is covered
                 data/catalogue.json   (everything: descriptions, versions, all mirrors)
                            │ converter (documented Hydra fields only, supported hosters only)
                 public/source.json    (exact Hydra format)
                            │ validator (strict; needs ≥ 30 unique valid downloads)
                 GitHub Pages  ──►  <pages-url>/source.json
```

## Use the source in Hydra

Open Settings → Download sources → Add source, then paste:

```
https://rtpyr.github.io/hydrasources/source.json
```

The file appears after the first complete build. One-click install link: `hydralauncher://install-source?urls=https://rtpyr.github.io/hydrasources/source.json`

VikingFile links need Hydra Cloud, and Datanodes links need a Hydra account. Both requirements come from Hydra's docs.

## Run locally

```sh
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt      # Windows (use .venv/bin/ on Linux/macOS)
.venv/Scripts/python -m pytest -q                       # offline tests
.venv/Scripts/python -m hydra_sources build             # incremental update of ALL listed topics, then convert, validate, publish locally
```

The first build scrapes every topic in the index (about 6.8k topics at about 1.5 s each, roughly 3 hours). Later builds only fetch new or changed topics plus a rotating refresh batch. If a run stops at its budget, re-run the same command; it resumes from `build/checkpoint.json`.

| Command | What it does |
|---|---|
| `build [--max-minutes M] [--max-topics N] [--refresh N]` | Updates the catalogue from the full index (default budget 300 minutes, no topic cap, 400 refreshes), then converts and validates. It writes `data/catalogue.json`, `public/source.json` and `data/validation-report.json` together, and only when every listed topic is covered and validation passes. |
| `build --from-catalogue FILE` | Rebuilds from an existing complete catalogue without network access. |
| `update` | Runs the incremental scrape into `build/checkpoint.json` only. It never publishes. |
| `convert` / `validate` | The individual stages. `validate` exits with 1 when the source is invalid. |
| `--limit N` | Dev only: restricts the index to the newest N topics. Such runs never publish. |

Exit codes: 0 means published, 1 means validation failed (for example fewer than 30 valid downloads), 2 means the site served a bot challenge (it is never bypassed), 3 means a network failure or a suspiciously shrunken index, and 4 means the catalogue is incomplete (re-run to resume).

### How each run decides what to fetch

1. Fetch the full one-page index.
2. Compare it with the newer of `data/catalogue.json` and `build/checkpoint.json`:
   - Topics no longer listed are removed.
   - New topics are scraped first, newest first.
   - Changed topics are re-scraped. A topic counts as changed when its URL slug, search text or name differs, which is what happens when ZeiGames updates a game.
   - Earlier failures are retried.
   - The `--refresh` unchanged topics with the oldest check date are re-checked, which catches dead links over time.
3. Write a checkpoint every 25 topics, and stop starting new topics once the budget is used up.
4. Publish only if every listed topic has a current record.
   - A topic that returns HTTP 4xx, or that failed in 3 runs, counts as covered. It is rejected at conversion, never invented.
   - If an unchanged topic's refresh fails, its last good record is kept.
   - If the index suddenly lists fewer than half the previous topics, the run aborts instead of deleting records.

## Rules

- **Format:** only the documented fields appear: `{name, downloads:[{title, fileSize, uris, uploadDate}]}`. `uploadDate` uses the form `2026-12-05T05:40:32.000Z`.
- **Hosters:** a link is used only if Hydra's docs table and client source both support it, and ZeiLink marks it active. The provenance is in `hydra_sources/hosters.py`. ZeiGames' Filesyard, FileDitch, DataVaults, FileQ and similar mirrors are kept in the catalogue but never emitted. A record whose only links are unsupported is rejected.
- **Nothing invented:** a record with a missing title, size, date or usable link is rejected, and the reason is recorded in the report. Duplicates (by title or by link) keep the newest record.
- **Minimum:** the project requires 30 unique, fully valid downloads (Hydra itself sets no minimum). Below that, nothing is published.
- **Politeness:** requests carry a descriptive User-Agent and respect robots.txt. The client waits 1.5 s between requests to each host, uses a 30 s timeout, and retries 3 times with exponential backoff, honouring `Retry-After` in both its seconds and HTTP-date forms. Redirects are followed one hop at a time, and each destination gets its own robots.txt check and delay. It does no login, keeps no session for authentication, and does not bypass captchas or challenges.

See [PROJECT.md](PROJECT.md) for the architecture, and [docs/knowledge](docs/knowledge/README.md) for the research and decisions behind it.

## GitHub Actions

- `.github/workflows/build-source.yml` runs weekly on Monday at 03:17 UTC, or when triggered manually with optional inputs `max_minutes`, `max_topics` and `refresh`. The job limit is 350 minutes and the scrape budget is 300 minutes.
  - **First run:** a full bootstrap of about 3 hours.
  - **Weekly runs:** new and changed topics plus 400 refreshes, about 15 minutes. Every topic gets re-checked roughly every 17 weeks.
  - **Resume:** the checkpoint is restored from and saved to the Actions cache, even when a run fails.
  - **Success:** it commits `data/` and `public/source.json`, then deploys `public/` to Pages.
  - **Failure:** this covers an incomplete catalogue, fewer than 30 valid downloads, a challenge or a network error. Nothing is committed or deployed, and the report and checkpoint are uploaded as an artifact.
  - **Cache limits:** Actions cache entries are evicted after 7 days without use. If that happens, the run falls back to the committed catalogue and loses only the unpublished progress.
- `.github/workflows/tests.yml` runs the tests and validates the committed `source.json` on every push to `main` and on pull requests.

One-time repository setup: go to Settings → Pages → Build and deployment and set Source to **GitHub Actions**. Workflow permissions can stay at the default, because the build job requests `contents: write` itself. If branch protection blocks `github-actions[bot]` from pushing to `main`, allow it.
