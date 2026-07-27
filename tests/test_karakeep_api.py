import asyncio
from typing import Any, Dict

import httpx
import pytest

from config import ConfigLoader
from server.app import build_app


def _build_test_app(tmp_path):
    config = ConfigLoader(None)
    config.update(path=str(tmp_path), thread=1)
    return build_app(config)


@pytest.mark.asyncio
async def test_karakeep_download_endpoint_creates_job(tmp_path):
    app = _build_test_app(tmp_path)

    async def fake_executor(url: str) -> Dict[str, Any]:
        return {"total": 0, "success": 0, "failed": 0, "skipped": 0, "items": []}

    app.state.karakeep_job_manager.executor = fake_executor

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/karakeep/v1/douyin/download",
            json={"url": "https://www.douyin.com/video/123"},
        )

    data = response.json()
    assert response.status_code == 200
    assert data["success"] is True
    assert data["source"] == "douyin"
    assert data["backend"] == "douyin-downloader"
    assert data["jobId"]
    assert data["status"] in ("pending", "running", "success")
    assert data["url"] == "https://www.douyin.com/video/123"

    await app.state.karakeep_job_manager.shutdown()
    await app.state.job_manager.shutdown()


@pytest.mark.asyncio
async def test_karakeep_job_endpoint_returns_completed_result(tmp_path):
    app = _build_test_app(tmp_path)
    result = {
        "total": 1,
        "success": 1,
        "failed": 0,
        "skipped": 0,
        "items": [{"awemeId": "123", "files": []}],
    }

    async def fake_executor(url: str) -> Dict[str, Any]:
        return result

    app.state.karakeep_job_manager.executor = fake_executor

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        created = await client.post(
            "/api/karakeep/v1/douyin/download",
            json={"url": "https://www.douyin.com/video/123"},
        )
        job_id = created.json()["jobId"]
        job = await app.state.karakeep_job_manager.get(job_id)
        await asyncio.wait_for(job._task, timeout=2.0)

        response = await client.get(f"/api/karakeep/v1/douyin/jobs/{job_id}")

    data = response.json()
    assert response.status_code == 200
    assert data["success"] is True
    assert data["jobId"] == job_id
    assert data["status"] == "success"
    assert data["result"] == result
    assert data["error"] is None

    await app.state.karakeep_job_manager.shutdown()
    await app.state.job_manager.shutdown()


@pytest.mark.asyncio
async def test_karakeep_short_link_rejects_resolved_batch_url(tmp_path, monkeypatch):
    app = _build_test_app(tmp_path)

    class FakeAPIClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def resolve_short_url(self, url: str) -> str:
            return "https://www.douyin.com/user/MS4wLjABAAAA"

    class FakeDownloader:
        async def download(self, parsed):
            class Result:
                total = 1
                success = 1
                failed = 0
                skipped = 0

            return Result()

    def fake_create(*args, **kwargs):
        return FakeDownloader()

    monkeypatch.setattr("server.app.DouyinAPIClient", FakeAPIClient)
    monkeypatch.setattr("server.app.DownloaderFactory.create", fake_create)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        created = await client.post(
            "/api/karakeep/v1/douyin/download",
            json={"url": "https://v.douyin.com/abc123/"},
        )
        job_id = created.json()["jobId"]
        job = await app.state.karakeep_job_manager.get(job_id)
        await asyncio.wait_for(job._task, timeout=2.0)

        response = await client.get(f"/api/karakeep/v1/douyin/jobs/{job_id}")

    data = response.json()
    assert response.status_code == 200
    assert data["success"] is False
    assert data["reason"] == "UNSUPPORTED_URL_TYPE"
    assert data["retryable"] is False

    await app.state.karakeep_job_manager.shutdown()
    await app.state.job_manager.shutdown()


@pytest.mark.asyncio
async def test_karakeep_download_endpoint_rejects_user_batch_url(tmp_path):
    app = _build_test_app(tmp_path)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/karakeep/v1/douyin/download",
            json={"url": "https://www.douyin.com/user/MS4wLjABAAAA"},
        )

    data = response.json()
    assert response.status_code == 400
    assert data["success"] is False
    assert data["reason"] == "UNSUPPORTED_URL_TYPE"
    assert data["retryable"] is False

    await app.state.karakeep_job_manager.shutdown()
    await app.state.job_manager.shutdown()


@pytest.mark.asyncio
async def test_karakeep_job_endpoint_maps_failed_job(tmp_path):
    app = _build_test_app(tmp_path)

    async def fake_executor(url: str) -> Dict[str, Any]:
        raise RuntimeError("Failed to get video detail")

    app.state.karakeep_job_manager.executor = fake_executor

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        created = await client.post(
            "/api/karakeep/v1/douyin/download",
            json={"url": "https://www.douyin.com/video/123"},
        )
        job_id = created.json()["jobId"]
        job = await app.state.karakeep_job_manager.get(job_id)
        await asyncio.wait_for(job._task, timeout=2.0)

        response = await client.get(f"/api/karakeep/v1/douyin/jobs/{job_id}")

    data = response.json()
    assert response.status_code == 200
    assert data["success"] is False
    assert data["status"] == "failed"
    assert data["result"] is None
    assert data["reason"] == "DOWNLOAD_FAILED"
    assert data["message"] == "RuntimeError: Failed to get video detail"
    assert data["retryable"] is True

    await app.state.karakeep_job_manager.shutdown()
    await app.state.job_manager.shutdown()
