# ZeiGames structure and Hydra source format

**Question:** How does ZeiGames expose game downloads today, and what exactly does Hydra accept in a download source?

## Sources (fetched 2026-12-05)

- ZeiGames index: https://zeigames.com/all-games/ (one page, ~6,766 game topics)
- ZeiGames topic example: https://zeigames.com/topic/12780-harma-free-download-v07310/
- ZeiGames robots.txt: https://zeigames.com/robots.txt
- ZeiLink container page: https://zeilink.net/c/i03n36sh and its API https://zeilink.net/api/public/container/i03n36sh
- ZeiLink robots.txt: https://zeilink.net/robots.txt
- Hydra docs: https://hydralauncher.gg/docs/download-sources (docs.hydralauncher.gg now redirects here; the docs say they describe "Hydra Neo")
- Hydra client source: https://github.com/hydralauncher/hydra at `1582ab8490bf43945539c292f5cb305cb7e67f20` (release v4.4.3, 2026-12-02)
  - `src/shared/index.ts` `getDownloadersForUri`
  - `src/shared/repack-uri-groups.ts` (multi-part groups, feature flag)
  - `src/types/index.ts` `GameRepack`
- `github.com/hydralauncher/hydra-neo` (linked from the docs) returns 404 to the API, so it is private or not yet published. Its source could not be checked.

## Findings

### ZeiGames
- The site runs Invision Community. `/all-games/` lists every topic as `a.zg__i` with the name in `.zg__n` and the month in `time.zg__d`.
- Topic pages carry the title in `h1[data-ips-hook=title]`, e.g. `HARMA Free Download (v0.7.3.10)`, and JSON-LD `DiscussionForumPosting` with `datePublished` and `dateModified`. The first post (`[data-first-post=true] [data-role=commentContent]`) holds a "Game Details" block (Release Name, Game Version, Release Date, Publisher, Developer, Based On), a "Game Overview", and a "DOWNLOAD AREA" with the total size and one `https://zeilink.net/c/<slug>` link.
- robots.txt disallows profile, search, login and `?do=download` paths. `/all-games/` and `/topic/...` are allowed.
- ZeiLink is a client-rendered Next.js page. Its JS calls `GET /api/public/container/<slug>` with no auth and no captcha. The JSON lists `hosts[].links[]` with `url`, `fileName`, `fileSize`, `isActive`, plus `requiresPassword`. Hosts seen in a sample across topic ids 5267–12780: filesyard, vikingfile, datanodes, filekeeper, fileditch, datavaults, fileq, cloudfam. Some links are `isActive: false`. Every sampled host had one link, so no multi-part posts were seen.
- ZeiLink robots.txt allows `/` for `*`, sets `Content-Signal: search=yes,ai-train=no,use=reference`, and blocks named AI crawlers. Our client sends its own User-Agent, which is not on that list.

### Hydra format (docs)
Top level `{name: string, downloads: array}`. Each download is `{title: string, fileSize: string ("Shown as written, for example 6.98 GB"), uris: string[], uploadDate: string (ISO 8601; the newest download is listed first)}`. The file must be served at a stable `http(s)://` URL with no spaces. The docs give no minimum entry count.

Supported hosters, quoted from the docs table: `magnet:` Torrent; `https://gofile.io`; `https://pixeldrain.com`; `https://www.mediafire.com`; `https://fuckingfast.co`; `https://www.rootz.so`; `https://archive.org/download/`; `https://datanodes.to` (needs "A Hydra account."); `https://vikingfile.com` (needs "Hydra Cloud."); `https://1fichier.com` (needs "Real-Debrid."). "Plain direct links to a file and links to .torrent files are ignored."

### Hydra client source
`getDownloadersForUri` also accepts `https://fuckingfast.net`, `https://vik1ngfile.site` and `https://filekeeper.net/`. `repack-uri-groups.ts` marks fuckingfast.net and filekeeper.net as usable only behind the `MULTIPART_HOSTER_DOWNLOADS` feature. `GameRepack` has an optional `uriGroups?: string[][]`, but the docs do not document it for source files.

## Uncertainty
- Hydra Neo (Rust) may parse sources differently from the Electron client source checked here, and its code is not public.
- Hydra matches titles to its catalogue on its own servers. Match quality for titles like `Name (v1.2 + DLC)` was not tested.
- VikingFile needs Hydra Cloud and Datanodes needs a Hydra account, so some users cannot use every emitted link.
