# DTK-backed single-item resolver

## Scope

Use the DTK 5.1.13 native signing, fingerprint and HTTP transport modules from
`Evil0ctal/Douyin_TikTok_Download_API`, pinned to commit
`ed4ec42534b1194f8d8c18be7b4ba493334f5321`. DTK is Apache-2.0 licensed;
it remains a dependency rather than copied source. No PostgreSQL, Redis,
identity-pool service or DTK API server is started.

The existing HTTP routes, job polling, config endpoint, CookieManager,
CookieCloud updates, image galleries, metadata and manifest asset paths remain
unchanged. Each job reads the current CookieManager snapshot. The CLI's existing
platform client is unchanged; REST single-item downloads use the new adapter.

## Local setup

Use Python 3.12 or 3.13 (DTK does not support other versions):

```sh
python3.12 -m venv .venv
.venv/bin/pip install '.[server,browser,resolver,dev]'
.venv/bin/python -m pytest tests/test_dtk_detail.py tests/test_server.py
.venv/bin/python run.py -c /private/local-config.yml --serve --serve-host 127.0.0.1 --serve-port 19374
```

Use a separate writable config directory and download path for local tests.
Never reuse production data or commit cookies. The container already uses
Python 3.12; its install now includes the `resolver` extra. DTK's package declares
additional service dependencies, but the adapter does not initialize those services.

## Download policy

Rank playable tiers by pixel count, then bitrate. Try every non-watermarked URL
in a tier before falling back to a lower tier. Retain the existing download
retries, encrypted-file rejection and cover/metadata persistence. Do not upscale
or promise an original file when the platform only provides transcoded streams.
HEVC/HDR streams can require additional playback support on clients.

Native details are preferred; transient transport/risk-control failures can use
the existing API/browser fallback. Explicit authentication, inaccessible-content
and malformed-response failures are reported rather than silently treated as a
successful empty download. Signed URLs, cookies and proxy credentials must not
appear in diagnostic errors.

## Verification checklist

- Mocked native response, proxy/cookie forwarding and resource cleanup.
- Native failure classification, cancellation and existing browser fallback.
- Highest-resolution order, watermark filtering, mirrors and lower-tier fallback.
- Existing server job, runtime-config and manifest compatibility tests.
- Local end-to-end downloads of both supplied links; inspect actual media files.
- No release tag, remote push or production service changes during evaluation.

## Local live verification (2026-11-27)

Both jobs were submitted through the unchanged Karakeep HTTP endpoints after
setting the cookie through `PUT /api/karakeep/v1/config`, in a temporary local
ASGI app with isolated downloads and credentials. No production writes occurred.

| Aweme ID | Downloaded video | Other assets |
| --- | --- | --- |
| `7712419798295081957` | 540x960, 1,123,648 bytes | Cover and metadata |
| `7699420663711241913` | 2160x3840, 60fps HEVC, 38,668,070 bytes | Cover and metadata |

The MP4 files were byte-identical to the previously fully decoded test samples.
Temporary credentials were removed after testing. These two public videos do
not establish live coverage of galleries, private/deleted posts or expired cookies;
those paths still need representative live fixtures before production rollout.

Regression verification: full suite 1,239 passed / 1 skipped; focused adapter,
server, proxy and Docker contract suite 37 passed (including the subsequently
added rate-limit fallback regression). Ruff and `git diff --check` passed.
No container build was performed in this local evaluation.

## QNAP Chromium package installation failure

The first Gitea image build (`v2.1.1-eric.1`, run 269) failed before Python
dependencies were installed. A disposable container using the exact failed
base digest reproduced systemd 257.13's post-installation error on QNAP
kernel `5.10.60-qnap`: copying permissions for `/etc/group` returned ENOENT.

A minimal syscall probe returned ENOENT for `fchmodat2(fd, "", 0644,
AT_EMPTY_PATH)` on QNAP, while the same call returned ENOSYS on the local
5.15 kernel. Regular `fchmod` succeeded in both environments. Systemd's
`fchmod_opath` only falls back for ENOSYS/EPERM, explaining this failure.
See the [systemd v257 implementation](https://github.com/systemd/systemd/blob/v257/src/basic/fs-util.c).

The old production resolver also used Debian 13 but had neither Chromium nor
systemd installed. Adding the browser fallback introduced this dependency path:
Chromium's dependency resolution selected `dbus-user-session`, which requires
systemd. Explicitly installing `dbus-x11` provides the alternative session bus
without systemd. This keeps `python:3.12-slim`, the Debian distribution, and
the browser fallback; it does not skip dpkg errors or alter NAS permissions.

Verification on the same QNAP host and failed-build base image digest:
installing `ca-certificates curl gcc chromium dbus-x11` succeeded, systemd was
absent, and Chromium 156 headless rendered the test HTML successfully. The
temporary container had no published ports or data mounts and was automatically
removed. The focused Docker/adapter/server/proxy regression suite passed 38 tests.
The complete resolver image still needs a new CI build; this check only verifies
the previously failing system-package layer and browser startup.
