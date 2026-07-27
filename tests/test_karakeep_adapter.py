import json

import pytest

from server.jobs import DownloadJob, JobStatus
from server.karakeep import (
    classify_file,
    job_response,
    read_manifest_records_after,
    timestamp_to_iso,
    to_karakeep_item,
)


@pytest.mark.asyncio
async def test_read_manifest_records_after_reads_only_new_lines(tmp_path):
    manifest = tmp_path / "download_manifest.jsonl"
    manifest.write_text(
        json.dumps({"aweme_id": "old"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    offset = manifest.stat().st_size
    with manifest.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"aweme_id": "new"}, ensure_ascii=False) + "\n")

    records = await read_manifest_records_after(manifest, offset)

    assert records == [{"aweme_id": "new"}]


@pytest.mark.asyncio
async def test_read_manifest_records_after_skips_malformed_lines(tmp_path):
    manifest = tmp_path / "download_manifest.jsonl"
    manifest.write_text("", encoding="utf-8")
    offset = manifest.stat().st_size
    with manifest.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"aweme_id": "new"}, ensure_ascii=False) + "\n")
        handle.write("{not json}\n")

    records = await read_manifest_records_after(manifest, offset)

    assert records == [{"aweme_id": "new"}]


def test_classify_file_uses_media_type_for_gallery_images():
    assert classify_file("/downloads/a.mp4", "video") == ("video", "video/mp4")
    assert classify_file("/downloads/a_cover.jpg", "video") == ("cover", "image/jpeg")
    assert classify_file("/downloads/a.jpg", "gallery") == ("image", "image/jpeg")
    assert classify_file("/downloads/a.webp", "gallery") == ("image", "image/webp")
    assert classify_file("/downloads/a_music.mp3", "video") == ("audio", "audio/mpeg")
    assert classify_file("/downloads/a_data.json", "video") == (
        "metadata",
        "application/json",
    )
    assert classify_file("/downloads/a_comments.json", "video") == (
        "comments",
        "application/json",
    )
    assert classify_file("/downloads/a.bin", "video") == (
        "file",
        "application/octet-stream",
    )


def test_timestamp_to_iso_returns_utc_zulu_string():
    assert timestamp_to_iso(1772603315) == "2026-03-04T05:48:35Z"
    assert timestamp_to_iso(None) is None
    assert timestamp_to_iso(0) is None


def test_to_karakeep_item_converts_manifest_record():
    record = {
        "aweme_id": "7604129988555574538",
        "author_name": "作者昵称",
        "desc": "作品标题",
        "media_type": "video",
        "tags": ["tag1"],
        "file_names": ["item.mp4", "item_cover.jpg", "item_data.json"],
        "file_paths": [
            "/downloads/author/post/item.mp4",
            "/downloads/author/post/item_cover.jpg",
            "/downloads/author/post/item_data.json",
        ],
        "publish_timestamp": 1772603315,
    }

    item = to_karakeep_item(record)

    assert item["awemeId"] == "7604129988555574538"
    assert item["title"] == "作品标题"
    assert item["author"] == "作者昵称"
    assert item["mediaType"] == "video"
    assert item["publishedAt"] == "2026-03-04T05:48:35Z"
    assert item["tags"] == ["tag1"]
    assert item["files"] == [
        {
            "type": "video",
            "path": "/downloads/author/post/item.mp4",
            "name": "item.mp4",
            "mimeType": "video/mp4",
        },
        {
            "type": "cover",
            "path": "/downloads/author/post/item_cover.jpg",
            "name": "item_cover.jpg",
            "mimeType": "image/jpeg",
        },
        {
            "type": "metadata",
            "path": "/downloads/author/post/item_data.json",
            "name": "item_data.json",
            "mimeType": "application/json",
        },
    ]
    assert item["raw"] == record


def test_to_karakeep_item_absolutizes_relative_manifest_paths(tmp_path):
    record = {
        "aweme_id": "7604129988555574538",
        "media_type": "video",
        "file_names": ["item.mp4"],
        "file_paths": ["author/post/item.mp4"],
    }

    item = to_karakeep_item(record, base_path=tmp_path)

    assert item["files"][0]["path"] == str(tmp_path / "author/post/item.mp4")


def test_job_response_maps_partial_download_reason():
    job = DownloadJob(job_id="job123", url="https://www.douyin.com/video/123")
    job.status = JobStatus.FAILED
    job.total = 2
    job.success = 1
    job.failed = 1
    job.result = {"total": 2, "success": 1, "failed": 1, "skipped": 0, "items": []}

    response = job_response(job)

    assert response["success"] is False
    assert response["reason"] == "PARTIAL_DOWNLOAD"
    assert response["result"] == job.result
    assert response["retryable"] is False
