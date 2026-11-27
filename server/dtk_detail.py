"""DTK native detail transport behind the existing resolver contract."""

import asyncio
import json

from core.video_downloader import VideoDownloader
from server.browser_detail import BrowserDetailClient
from utils.logger import setup_logger

logger = setup_logger("DtkDetail")


class DtkDetailClient(BrowserDetailClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._dtk_transport = None

    async def close(self):
        try:
            if self._dtk_transport is not None:
                await self._dtk_transport.close()
        finally:
            await super().close()

    async def _native_detail(self, aweme_id):
        from dtk.core.types import Platform
        from dtk.identity.minting.native import chrome_fingerprint
        from dtk.platforms.douyin.params import content_detail_params, profile_for
        from dtk.signing import NativeSigner, RequestSpec, SigningSession, StaticFingerprint
        from dtk.transport.base import RequestSpec as HttpSpec
        from dtk.transport.base import TransportIdentity
        from dtk.transport.wreq_transport import WreqTransport

        fingerprint = chrome_fingerprint(timezone="Asia/Shanghai")
        identity = TransportIdentity(
            "karakeep-job",
            Platform.DOUYIN,
            fingerprint,
            proxy_url=self.proxy or None,
            cookies=dict(self.cookies),
        )
        params = content_detail_params(aweme_id=aweme_id, profile=profile_for(fingerprint))
        spec = RequestSpec.get("https://www.douyin.com/aweme/v1/web/aweme/detail/", params)
        signed = await NativeSigner(Platform.DOUYIN).sign(
            spec, StaticFingerprint.of(fingerprint), SigningSession(cookies=identity.cookies)
        )
        if self._dtk_transport is None:
            self._dtk_transport = WreqTransport(default_timeout=30)
        response = await self._dtk_transport.request(
            identity,
            HttpSpec(
                spec.url + "?" + signed.query,
                headers={"Referer": "https://www.douyin.com/"},
                endpoint="content_detail",
            ),
        )
        if response.status == 401:
            raise RuntimeError("AUTH_REQUIRED: Douyin login is required")
        if response.status != 200:
            reason = "RATE_LIMITED" if response.status == 429 else "ANTI_BOT_BLOCKED"
            if response.status >= 500:
                reason = "UPSTREAM_ERROR"
            raise RuntimeError(reason + ": Douyin detail HTTP " + str(response.status))
        payload = json.loads(response.body)
        if not isinstance(payload, dict):
            raise RuntimeError("UPSTREAM_ERROR: Invalid detail response")
        if payload.get("status_code") == 2483:
            raise RuntimeError("AUTH_REQUIRED: Douyin login is required")
        if payload.get("status_code") not in (None, 0):
            raise RuntimeError("UPSTREAM_ERROR: Douyin rejected the detail request")
        detail = payload.get("aweme_detail")
        if detail is None:
            raise RuntimeError("CONTENT_UNAVAILABLE: Douyin returned no accessible detail")
        if not isinstance(detail, dict) or str(detail.get("aweme_id")) != aweme_id:
            raise RuntimeError("UPSTREAM_ERROR: Detail does not match requested item")
        logger.info("DTK detail succeeded: aweme_id=%s", aweme_id)
        return detail

    async def get_video_detail(self, aweme_id, *, suppress_error=False):
        if not str(aweme_id).isdigit():
            raise RuntimeError("INVALID_URL: Invalid Douyin item ID")
        failure_reason = "UPSTREAM_ERROR"
        try:
            return await self._native_detail(str(aweme_id))
        except asyncio.CancelledError:
            raise
        except ImportError:
            raise RuntimeError(
                "CONFIG_ERROR: Install the resolver extra with Python 3.12 or 3.13"
            ) from None
        except RuntimeError as exc:
            reason = str(exc).split(":", 1)[0]
            if reason in ("AUTH_REQUIRED", "CONTENT_UNAVAILABLE", "UPSTREAM_ERROR"):
                raise
            safe_reason = (
                reason if reason in ("RATE_LIMITED", "ANTI_BOT_BLOCKED") else "TRANSPORT_ERROR"
            )
            if reason in ("RATE_LIMITED", "ANTI_BOT_BLOCKED"):
                failure_reason = reason
            logger.warning("DTK detail unavailable: aweme_id=%s reason=%s", aweme_id, safe_reason)
        except Exception as exc:
            # Transport errors can contain signed URLs or proxy credentials.
            logger.warning(
                "DTK request failed: aweme_id=%s error_type=%s", aweme_id, type(exc).__name__
            )
        detail = await super().get_video_detail(aweme_id, suppress_error=suppress_error)
        if detail:
            return detail
        raise RuntimeError(failure_reason + ": Native and fallback detail requests failed")


class ResolverVideoDownloader(VideoDownloader):
    """Highest resolution first; exhaust its mirrors before trying lower tiers."""

    def _build_video_url_candidates(self, aweme_data):
        video = aweme_data.get("video") or {}
        streams = list(video.get("bit_rate") or [])
        streams.append({"play_addr": video.get("play_addr") or {}})

        def score(entry):
            addr = entry.get("play_addr") or {}
            _, pixels = self._resolution_metrics(entry, addr)
            try:
                bitrate = int(entry.get("bit_rate") or 0)
            except (TypeError, ValueError):
                bitrate = 0
            return pixels, bitrate

        streams = [entry for entry in streams if isinstance(entry, dict)]
        streams.sort(key=score, reverse=True)
        candidates = []
        seen = set()
        best = None
        for entry in streams:
            addr = entry.get("play_addr") or {}
            urls = [
                url
                for url in addr.get("url_list", [])
                if isinstance(url, str) and not self._is_watermarked_media_url(url)
            ]
            direct, play, _ = self._partition_video_candidates(urls)
            sources = direct + ([self._sign_play_candidate(play)] if play else [])
            if sources and best is None:
                best = entry
            for url, headers in sources:
                if url not in seen:
                    seen.add(url)
                    candidates.append((url, headers))
        if candidates:
            logger.info(
                "Video quality candidates: aweme_id=%s pixels=%s bitrate=%s mirrors=%s",
                aweme_data.get("aweme_id"),
                score(best)[0],
                score(best)[1],
                len(candidates),
            )
            return candidates
        return super()._build_video_url_candidates(aweme_data)

    async def _maybe_promote_original_candidate(self, aweme_data, candidates, session):
        # A synthetic ratio=default URL must not replace a verified 4K tier.
        return candidates
