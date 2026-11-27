# Upstream Merge and Single-Item Browser Fallback

## Scope

Merged upstream `5e1e134` (CLI 2.1.1) into the Karakeep resolver fork. Upstream rewrote history; duplicate add/add conflicts were resolved using upstream core, authentication, configuration, storage and their tests, while preserving the fork's server protocol, runtime cookie API, manifest adapter, Docker/Gitea workflows and deployment documentation.

Intentional differences from upstream remain `server/app.py`, `server/jobs.py`, `server/karakeep.py`, the new `server/browser_detail.py`, related tests and deployment files. The desktop sibling mentioned by upstream is not present in this workspace. No desktop repository was changed.

## Behavior

The server uses the regular HTTP API first. If it returns no single-item details, it launches an isolated Playwright Chromium context with the current runtime cookies and visits the canonical video page. It captures matching JSON responses or embedded page state. Only the requested numeric item ID with video/gallery metadata is accepted; downloading and manifest generation still use the existing downloader.

`browser_fallback.enabled: false` disables this path. `DOUYIN_BROWSER_EXECUTABLE` optionally selects Chromium; the resolver image installs Debian Chromium and sets `/usr/bin/chromium`. Cookies are supplied in memory, no shared persistent browser profile is used. Browser work has a 90-second deadline and closes its context/browser after each call. No CAPTCHA solving is implemented. A verification page returns an explicit CAPTCHA error classified as `ANTI_BOT_BLOCKED`.

The server shares a one-browser semaphore across requests to limit memory pressure. The 90-second deadline applies after acquiring the browser slot, not to ordinary HTTP retries or the queue wait. Karakeep's caller-side crawler timeout remains independent; cancellation of a polling client does not cancel an already submitted resolver job.

The single-item server fallback is intentionally distinct from upstream's desktop page bridge. It does not implement user-feed browser scraping, proxy rotation, stealth modifications or automated verification. Browser responses still depend on platform risk controls; fresh cookies alone do not guarantee success.

## Live Check (2026-11-27)

Input: `https://v.douyin.com/wxq1JsFZs5U/`, item ID `7712419798295081957`. Used the production CookieCloud-synchronized cookie through a private pipe in an isolated local test, without creating bookmarks or changing production services.

The API returned HTTP 403 with `Blocked by ArgusSecurityPlugin Uifid Not Found`. The browser page returned HTTP 200 but was titled `验证码中间页`, contained no video element and yielded no matching detail response. Therefore this item was **not downloaded successfully**. Upstream merging plus fallback must not be reported as a proven production fix. Interactive verification or further investigation on the production network remains necessary.

## Verification

- Full pytest regression: 1222 passed, 1 skipped (117.87 seconds), using an isolated Python environment and a 120-second per-test timeout. The initial 15-second cap was too short for the upstream database property test; that test independently passed in 34.43 seconds.
- API/video core subset: 160 passed. Resolver/browser/protocol/container subset: 38 passed. Browser extraction tests cover encoded media URLs, matching IDs, API-first/disabled behavior, verification errors, error redaction and context/browser cleanup.
- Scoped Ruff and `git diff --check` passed; no unresolved merge entries remain. Sandbox file/SQLite thread tests stalled, so the full regression ran outside the sandbox with disposable test files.
- No release tag, image build, remote push or production container change was performed. The live check did not create a Karakeep bookmark or save production credentials into the repository.
