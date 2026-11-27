import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from server.browser_detail import (
    BrowserDetailClient,
    BrowserVerificationRequired,
    find_aweme_detail,
)
from server.karakeep import _reason_from_error


def test_only_accepts_requested_complete_item():
    detail = {
        "aweme_id": "123",
        "desc": "test",
        "video": {"play_addr": {"url_list": ["https://example.com/video"]}},
    }
    assert find_aweme_detail({"data": {"aweme_detail": detail}}, "123") == detail
    assert find_aweme_detail({"aweme_detail": detail}, "456") is None
    assert find_aweme_detail({"aweme_id": "123"}, "123") is None


@pytest.mark.asyncio
async def test_browser_only_runs_after_api_failure():
    client = BrowserDetailClient({}, browser_enabled=True)
    client._browser_detail = AsyncMock(return_value={"aweme_id": "123"})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "core.api_client.DouyinAPIClient.get_video_detail", AsyncMock(return_value=None)
        )
        assert await client.get_video_detail("123") == {"aweme_id": "123"}
    client._browser_detail.assert_awaited_once_with("123")


@pytest.mark.asyncio
async def test_api_success_never_launches_browser():
    detail = {"aweme_id": "123"}
    client = BrowserDetailClient({}, browser_enabled=True)
    client._browser_detail = AsyncMock()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "core.api_client.DouyinAPIClient.get_video_detail", AsyncMock(return_value=detail)
        )
        assert await client.get_video_detail("123") == detail
    client._browser_detail.assert_not_awaited()


@pytest.mark.asyncio
async def test_disabled_fallback_does_not_launch():
    client = BrowserDetailClient({}, browser_enabled=False)
    client._browser_detail = AsyncMock()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "core.api_client.DouyinAPIClient.get_video_detail", AsyncMock(return_value=None)
        )
        assert await client.get_video_detail("123") is None
    client._browser_detail.assert_not_awaited()


@pytest.mark.asyncio
async def test_captcha_is_explicit_and_classified():
    client = BrowserDetailClient({})
    client._browser_detail = AsyncMock(side_effect=BrowserVerificationRequired())
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "core.api_client.DouyinAPIClient.get_video_detail", AsyncMock(return_value=None)
        )
        with pytest.raises(BrowserVerificationRequired) as caught:
            await client.get_video_detail("123")
    assert _reason_from_error(str(caught.value)) == "ANTI_BOT_BLOCKED"


@pytest.mark.asyncio
async def test_browser_error_never_exposes_credentials(caplog):
    client = BrowserDetailClient({})
    client._browser_detail = AsyncMock(side_effect=RuntimeError("PRIVATE-COOKIE"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "core.api_client.DouyinAPIClient.get_video_detail", AsyncMock(return_value=None)
        )
        assert await client.get_video_detail("123") is None
    assert "PRIVATE-COOKIE" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("captcha", [False, True])
async def test_page_extraction_and_cleanup(monkeypatch, captcha):
    detail = {
        "aweme_id": "123",
        "video": {"play_addr": {"url_list": ["https://example.com/a%2Fb?sign=a%2Bb"]}},
    }
    page = SimpleNamespace(
        on=MagicMock(),
        remove_listener=MagicMock(),
        goto=AsyncMock(),
        title=AsyncMock(return_value="验证码中间页" if captcha else "Douyin"),
        evaluate=AsyncMock(return_value=[json.dumps({"aweme_detail": detail})]),
    )
    context = SimpleNamespace(
        add_cookies=AsyncMock(), new_page=AsyncMock(return_value=page), close=AsyncMock()
    )
    browser = SimpleNamespace(new_context=AsyncMock(return_value=context), close=AsyncMock())
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(
        return_value=SimpleNamespace(
            chromium=SimpleNamespace(launch=AsyncMock(return_value=browser))
        )
    )
    manager.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setitem(
        sys.modules, "playwright.async_api", SimpleNamespace(async_playwright=lambda: manager)
    )
    client = BrowserDetailClient({"sessionid": "private"})
    if captcha:
        with pytest.raises(BrowserVerificationRequired):
            await client._browser_detail("123")
    else:
        assert await client._browser_detail("123") == detail
    context.close.assert_awaited_once()
    browser.close.assert_awaited_once()
    assert context.add_cookies.await_args.args[0][0]["domain"] == ".douyin.com"
