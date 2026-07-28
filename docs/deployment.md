# Docker Deployment

This project can run as a REST API sidecar container for Karakeep. The image
starts `python run.py -c /app/config.yml --serve --serve-host 0.0.0.0
--serve-port 18064` by default and exposes the health endpoint at
`/api/v1/health`.

## Build Locally

```bash
docker build -t douyin-downloader:local .
```

The Dockerfile installs the base downloader dependencies plus the `server`
extras, creates `/downloads`, exposes port `18064`, and declares only
`/downloads` as a Docker volume. Mount `config.yml` explicitly instead of
relying on an image volume for the config file.

## Minimal Config

Create a config file from the example:

```bash
cp config.example.yml config.yml
```

For container deployments, set the download path to the shared container path:

```yaml
path: /downloads
server:
  max_jobs: 500
  job_ttl_seconds: 86400
```

Cookies can be provided in `config.yml`, or through `DOUYIN_COOKIE` when you
want to keep the config file generic. `DOUYIN_PATH`, `DOUYIN_THREAD`, and
`DOUYIN_PROXY` are also supported as environment overrides.

## Run With Docker

```bash
docker run -d \
  --name douyin-downloader \
  --restart unless-stopped \
  -p 18064:18064 \
  -e DOUYIN_PATH=/downloads \
  -v "$(pwd)/config.yml:/app/config.yml:ro" \
  -v "$(pwd)/data/douyin-downloads:/downloads" \
  douyin-downloader:local
```

Check the service:

```bash
curl -fsS http://127.0.0.1:18064/api/v1/health
```

## Run With Docker Compose

Use the included example:

```bash
cp docker-compose.example.yml docker-compose.yml
docker compose up -d --build
```

The compose file maps:

- host `./config.yml` to container `/app/config.yml`
- host `./data/douyin-downloads` to container `/downloads`
- host port `18064` to container port `18064`

## Karakeep Integration

Karakeep should call the Karakeep-specific endpoints:

```text
POST http://douyin-downloader:18064/api/karakeep/v1/douyin/download
GET  http://douyin-downloader:18064/api/karakeep/v1/douyin/jobs/{jobId}
```

The first endpoint accepts JSON:

```json
{"url": "https://www.douyin.com/video/7604129988555574538"}
```

Only single video and gallery URLs are accepted. Short links are resolved by
the downloader first and then checked again, so short links that resolve to
profile, collection, music, or live URLs are rejected with
`UNSUPPORTED_URL_TYPE`.

Downloaded file paths returned to Karakeep are based on `/downloads`. Mount the
same host directory into Karakeep workers at the same container path if
Karakeep needs direct file access:

```yaml
volumes:
  - ./data/douyin-downloads:/downloads
```

## Published Images

### Current Fork Policy

Current maintained remotes:

```text
origin  Gitea code archive and Gitea Actions test builds
github  GitHub fork at git@github.com:BLUELOVEREST/douyin-downloader.git
upstream original project
```

Keep development branches synchronized to both Gitea and the GitHub fork:

```bash
git push origin karakeep-offline-archive
git push github karakeep-offline-archive
```

Gitea image builds are supported for this repository. The test tag
`v2.0.0-eric.2` was built successfully by Gitea Actions and published to:

```text
192.168.200.101:54453/zhangzhicheng/eric-douyin-downloader:v2.0.0-eric.2
192.168.200.101:54453/zhangzhicheng/eric-douyin-downloader:latest
```

The Gitea workflow builds only `linux/amd64` and uses the Tsinghua Debian and
PyPI mirrors during the Docker build. This is fast enough for the Douyin
resolver, unlike the larger Karakeep AIO image where GitHub remains the
preferred image builder.

To trigger a Gitea resolver image build, create the next `v*` tag and push it
to `origin`:

```bash
git tag v2.0.0-eric.3
git push origin v2.0.0-eric.3
```

Push tags to `github` only when you intentionally want the GitHub fork workflow
to build and publish GHCR images.

### GitHub Images

The GitHub Actions workflow publishes multi-arch images to GHCR when a tag
matching `v*` is pushed:

```bash
git tag v2.0.1
git push github v2.0.1
```

The workflow builds `linux/amd64` and `linux/arm64` images, then pushes a
multi-arch manifest:

```text
ghcr.io/<owner>/douyin-downloader:v2.0.1
ghcr.io/<owner>/douyin-downloader:latest
```

Use a published image in compose by replacing the local build block:

```yaml
services:
  douyin-downloader:
    image: ghcr.io/<owner>/douyin-downloader:v2.0.1
```

## Troubleshooting

- `401`, login, or auth failures: refresh cookies and restart the container.
- Empty Karakeep results: confirm `path: /downloads` and the `/downloads`
  volume is shared with Karakeep.
- Healthcheck fails: inspect `docker logs douyin-downloader` and confirm
  `/app/config.yml` exists in the container.
- Proxy issues: set `DOUYIN_PROXY` or `proxy` in `config.yml`.
