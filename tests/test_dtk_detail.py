import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from server.dtk_detail import DtkDetailClient, ResolverVideoDownloader
from server.karakeep import _reason_from_error


@pytest.mark.parametrize("kind", ["video", "gallery"])
def test_server_uses_resolver_downloader_for_single_items(kind):
    from server.app import _create_downloader

    with patch("server.app.ResolverVideoDownloader") as factory:
        assert _create_downloader(kind, "config") is factory.return_value
        factory.assert_called_once_with("config")


def test_server_preserves_factory_for_other_url_types():
    from server.app import _create_downloader

    with patch("server.app.DownloaderFactory.create") as factory:
        assert _create_downloader("user", "config") is factory.return_value
        factory.assert_called_once_with("user", "config")


@pytest.mark.asyncio
async def test_native_detail_uses_current_cookie_and_proxy():
    client = DtkDetailClient({"ttwid": "runtime-value"}, proxy="http://127.0.0.1:7890")
    client._dtk_transport = AsyncMock()
    detail = {"aweme_id": "123", "video": {}}
    client._dtk_transport.request.return_value = SimpleNamespace(
        status=200, body=json.dumps({"aweme_detail": detail}).encode()
    )
    try:
        assert await client.get_video_detail("123") == detail
        identity, request = client._dtk_transport.request.call_args.args
        assert identity.cookies["ttwid"] == "runtime-value"
        assert identity.proxy_url == client.proxy
        assert "a_bogus=" in request.url
    finally:
        await client.close()
    client._dtk_transport.close.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload, message",
    [
        ({"status_code": 2483}, "AUTH_REQUIRED"),
        ({"aweme_detail": None}, "CONTENT_UNAVAILABLE"),
        ({"aweme_detail": {"aweme_id": "999", "video": {}}}, "UPSTREAM_ERROR"),
    ],
)
async def test_native_failure_is_explicit(payload, message):
    client = DtkDetailClient({})
    client._dtk_transport = AsyncMock()
    client._dtk_transport.request.return_value = SimpleNamespace(
        status=200, body=json.dumps(payload).encode()
    )
    try:
        with pytest.raises(RuntimeError, match=message):
            await client.get_video_detail("123")
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_blocked_native_request_uses_existing_fallback():
    client = DtkDetailClient({})
    client._dtk_transport = AsyncMock()
    client._dtk_transport.request.return_value = SimpleNamespace(status=403, body=b"blocked")
    detail = {"aweme_id": "123", "video": {}}
    with patch(
        "server.browser_detail.BrowserDetailClient.get_video_detail", AsyncMock(return_value=detail)
    ) as fallback:
        assert await client.get_video_detail("123") == detail
        fallback.assert_awaited_once()
    await client.close()


@pytest.mark.asyncio
async def test_rate_limit_reason_survives_empty_fallback():
    client = DtkDetailClient({})
    client._dtk_transport = AsyncMock()
    client._dtk_transport.request.return_value = SimpleNamespace(status=429, body=b"")
    try:
        with patch(
            "server.browser_detail.BrowserDetailClient.get_video_detail",
            AsyncMock(return_value=None),
        ):
            with pytest.raises(RuntimeError, match="RATE_LIMITED"):
                await client.get_video_detail("123")
    finally:
        await client.close()


def test_quality_candidates_are_highest_first_and_include_lower_fallbacks():
    downloader = object.__new__(ResolverVideoDownloader)
    downloader.api_client = SimpleNamespace(
        headers={"User-Agent": "test"}, BASE_URL="https://www.douyin.com"
    )
    video = {
        "play_addr": {"width": 1080, "height": 1920, "url_list": ["https://cdn.example/default"]},
        "bit_rate": [
            {
                "bit_rate": 9000000,
                "play_addr": {
                    "width": 1080,
                    "height": 1920,
                    "url_list": ["https://cdn.example/1080"],
                },
            },
            {
                "bit_rate": 6000000,
                "play_addr": {
                    "width": 2160,
                    "height": 3840,
                    "url_list": ["https://cdn.example/4k", "https://cdn.example/4k-mirror"],
                },
            },
            {
                "bit_rate": 10000000,
                "play_addr": {
                    "width": 3840,
                    "height": 7680,
                    "url_list": ["https://cdn.example/watermarked?watermark=1"],
                },
            },
        ],
    }
    candidates = downloader._build_video_url_candidates({"video": video})
    assert [url for url, _ in candidates] == [
        "https://cdn.example/4k",
        "https://cdn.example/4k-mirror",
        "https://cdn.example/1080",
        "https://cdn.example/default",
    ]


@pytest.mark.asyncio
async def test_cancelled_request_is_not_retried():
    import asyncio

    client = DtkDetailClient({})
    client._dtk_transport = AsyncMock()
    client._dtk_transport.request.side_effect = asyncio.CancelledError()
    try:
        with pytest.raises(asyncio.CancelledError):
            await client.get_video_detail("123")
    finally:
        await client.close()


@pytest.mark.parametrize(
    "reason",
    [
        "AUTH_REQUIRED",
        "CONTENT_UNAVAILABLE",
        "CONFIG_ERROR",
        "UPSTREAM_ERROR",
        "ANTI_BOT_BLOCKED",
        "RATE_LIMITED",
    ],
)
def test_job_exception_prefix_preserves_native_error_reason(reason):
    assert _reason_from_error("RuntimeError: " + reason + ": detail failed") == reason


@pytest.mark.asyncio
async def test_download_tries_mirrors_then_lower_quality(tmp_path):
    from control import RetryHandler

    downloader = object.__new__(ResolverVideoDownloader)
    downloader.retry_handler = RetryHandler(max_retries=1)
    downloader._make_item_progress = lambda _: None
    downloader._download_with_retry = AsyncMock(side_effect=[False, False, True])
    candidates = [
        ("https://cdn.example/4k-a", {}),
        ("https://cdn.example/4k-b", {}),
        ("https://cdn.example/1080", {}),
    ]
    assert await downloader._download_video_with_fallback(candidates, tmp_path / "video.mp4", None)
    assert [call.args[0] for call in downloader._download_with_retry.await_args_list] == [
        url for url, _ in candidates
    ]
