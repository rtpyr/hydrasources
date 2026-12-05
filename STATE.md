# Project checkpoint

**Objective:** Publish a valid Hydra Launcher download source (`zeigames.json`) covering **all** ZeiGames game listings on GitHub Pages. Check for changes hourly, run a full refresh daily, and support on-demand runs, and publish only when every listed topic is covered and at least 30 unique, fully valid downloads exist. The owner has confirmed rights to the catalogue's download links and to public hosting.

**Verified work and evidence (2026-12-05):**
- The pipeline in `hydra_sources/` includes the polite scraper, incremental planner, converter, validator, sitemap quick mode, CLI and GitHub Actions. See [PROJECT.md](PROJECT.md), [README.md](README.md), and the [research](docs/knowledge/research/2026-12-05-zeigames-and-hydra-format.md) and [policy](docs/knowledge/decisions/2026-12-05-hoster-and-validation-policy.md) notes.
- **Full bootstrap deployed:** manual run [47491679379](https://github.com/rtpyr/hydrasources/actions/runs/47491679379) succeeded after 2h40m. Its committed report records **6,770 listed, 6,770 recorded, 0 pending**, full coverage, and 3 permanently failing/rejected pages. Converter emitted **3,434 unique valid downloads**, with zero validation errors or duplicates (minimum 30). 3,336 records were rejected for missing/invalid required data or supported active downloads; no entries or links were invented.
- The deployed file `https://rtpyr.github.io/hydrasources/zeigames.json` returned **HTTP 200**, 787,233 bytes and valid JSON. The top-level keys are exactly `name` and `downloads`; all 3,434 entries pass the local strict validator.
- **Schedule:** hourly quick updates check the sitemap and scrape only newly listed/edited games; the daily full run at 17:00 UTC (midnight Thailand) checks the full index and sitemap and rotates through 150 unchanged topics. The first queued schedule run [47503462972](https://github.com/rtpyr/hydrasources/actions/runs/47503462972) passed tests and correctly skipped publication because it had no complete source at its checkout.
- **Tests:** the current `main` branch test workflow passed with **109 tests**. Earlier bounded live smoke run covered 5/6,769 topics and verified checkpoint behavior. The project test set covers bootstrap/resume, work budgets, new/changed/removed/refresh handling, sitemap updates, index shrink guard, transient vs permanent errors, last-good records, publishing gates, URL/hoster validation and atomic outputs.
- Hydra documentation still does not specify a 30-game minimum; the project enforces it as a publishing rule. Hydra Neo's source is not public, so Neo-specific matching remains unverified.

**Repository:** https://github.com/rtpyr/hydrasources (public, branch `main`, Pages set to GitHub Actions). The requested source filename was changed to `zeigames.json`; the current public URL is `https://rtpyr.github.io/hydrasources/zeigames.json`.

**Open question:** a coordinator note asked to rename the repo to `hydra-sources`. The owner's latest request uses the `hydrasources` URL, so the rename is on hold until the owner confirms. Renaming would change the Pages URL.

**Blockers:**
- Hydra has not yet been opened to add the URL and confirm its title matching; source publication and JSON validation are complete.
- Hydra Neo's source is not public, so Neo-specific parsing could not be verified.

**Next action:** In Hydra, open Settings â†’ Download sources â†’ Add source and paste `https://rtpyr.github.io/hydrasources/zeigames.json`; confirm the source matches titles and displays download options.
