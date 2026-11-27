"""Single-item page fallback; keep platform browser logic outside Karakeep."""

import asyncio
import json
import os
from urllib.parse import urlparse

from core.api_client import DouyinAPIClient
from utils.logger import setup_logger

logger = setup_logger("BrowserDetail")


class BrowserVerificationRequired(RuntimeError):
    def __init__(self):
        super().__init__(
            "Douyin browser requires captcha verification; complete verification in a trusted browser and retry"
        )


def find_aweme_detail(payload, aweme_id):
    pending = [payload]
    visited = 0
    while pending and visited < 50000:
        node = pending.pop()
        visited += 1
        if isinstance(node, dict):
            if str(node.get("aweme_id", "")) == aweme_id and (
                isinstance(node.get("video"), dict) or isinstance(node.get("images"), list)
            ):
                return node
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return None


class BrowserDetailClient(DouyinAPIClient):
    def __init__(self, *args, browser_enabled=True, browser_semaphore=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.browser_enabled = browser_enabled
        self.browser_semaphore = browser_semaphore or asyncio.Semaphore(1)

    async def get_video_detail(self, aweme_id, *, suppress_error=False):
        detail = await super().get_video_detail(aweme_id, suppress_error=suppress_error)
        if detail or not self.browser_enabled:
            return detail
        if not str(aweme_id).isdigit():
            return None
        logger.info("Single-item API unavailable; trying browser page for aweme_id=%s", aweme_id)
        try:
            async with self.browser_semaphore:
                return await asyncio.wait_for(self._browser_detail(str(aweme_id)), timeout=90)
        except asyncio.CancelledError:
            raise
        except BrowserVerificationRequired:
            raise
        except Exception as exc:
            # Browser errors can embed signed URLs and credentials; log only their type.
            logger.warning("Browser detail fallback failed: %s", type(exc).__name__)
            return None

    async def _browser_detail(self, aweme_id):
        from playwright.async_api import async_playwright

        async with async_playwright() as playwright:
            options = {"headless": True}
            executable = os.environ.get("DOUYIN_BROWSER_EXECUTABLE")
            if executable:
                options["executable_path"] = executable
            if self.proxy:
                options["proxy"] = {"server": self.proxy}
            browser = await playwright.chromium.launch(**options)
            try:
                context = await browser.new_context(
                    user_agent=self.headers["User-Agent"], locale="zh-CN"
                )
                await context.add_cookies(
                    [
                        {"name": name, "value": value, "domain": ".douyin.com", "path": "/"}
                        for name, value in self.cookies.items()
                        if value
                    ]
                )
                page = await context.new_page()
                detail = None
                tasks = set()

                async def capture(response):
                    nonlocal detail
                    parsed = urlparse(response.url)
                    if parsed.hostname not in ("www.douyin.com", "www.iesdouyin.com"):
                        return
                    if "/aweme/" not in parsed.path or response.status != 200:
                        return
                    if int(response.headers.get("content-length", "0")) > 8 * 1024 * 1024:
                        return
                    raw = await response.body()
                    if len(raw) <= 8 * 1024 * 1024:
                        detail = find_aweme_detail(json.loads(raw), aweme_id) or detail

                def on_response(response):
                    async def guarded():
                        try:
                            await capture(response)
                        except Exception:
                            pass

                    task = asyncio.create_task(guarded())
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)

                page.on("response", on_response)
                try:
                    await page.goto(
                        "https://www.douyin.com/video/" + aweme_id,
                        wait_until="domcontentloaded",
                        timeout=45000,
                    )
                    for _ in range(25):
                        if detail:
                            return detail
                        title = await page.title()
                        if "验证码" in title or "captcha" in title.lower():
                            raise BrowserVerificationRequired()
                        payloads = await page.evaluate("""() => [
                          ...['RENDER_DATA','__NEXT_DATA__'].map(id => document.getElementById(id)?.textContent),
                          JSON.stringify(window._ROUTER_DATA || null),
                          JSON.stringify(window.__INITIAL_STATE__ || null)
                        ].filter(v => v && v.length <= 8388608)""")
                        from urllib.parse import unquote

                        for raw in payloads:
                            try:
                                try:
                                    payload = json.loads(raw)
                                except ValueError:
                                    payload = json.loads(unquote(raw))
                                detail = find_aweme_detail(payload, aweme_id)
                                if detail:
                                    return detail
                            except (ValueError, TypeError):
                                continue
                        await asyncio.sleep(1)
                    logger.warning(
                        "Browser returned no matching item; login or verification may be required"
                    )
                    return None
                finally:
                    page.remove_listener("response", on_response)
                    for task in list(tasks):
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    await context.close()
            finally:
                await browser.close()
