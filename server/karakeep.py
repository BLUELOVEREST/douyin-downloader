"""Karakeep adapter helpers for manifest-backed download results."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi.responses import JSONResponse

from config import ConfigLoader
from core import URLParser
from server.jobs import DownloadJob, JobStatus
from utils.logger import setup_logger
from utils.validators import is_short_url

SOURCE = "douyin"
BACKEND = "douyin-downloader"
ALLOWED_URL_TYPES = frozenset({"video", "gallery"})
RETRYABLE_REASONS = frozenset(
    {
        "SHORT_URL_RESOLVE_FAILED",
        "ANTI_BOT_BLOCKED",
        "RATE_LIMITED",
        "DOWNLOAD_FAILED",
        "UPSTREAM_ERROR",
    }
)
logger = setup_logger("Karakeep")


class KarakeepUnsupportedUrlType(RuntimeError):
    """Raised when a resolved Karakeep URL targets a non-single-item resource."""


def timestamp_to_iso(value: Optional[int]) -> Optional[str]:
    if not value:
        return None
    return datetime.fromtimestamp(int(value), tz=timezone.utc).isoformat().replace("+00:00", "Z")


async def read_manifest_records_after(path: Path, offset: int) -> List[Dict[str, Any]]:
    if not path.exists():
        return []

    with path.open("r", encoding="utf-8") as handle:
        handle.seek(offset)
        content = handle.read()
    records: List[Dict[str, Any]] = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped:
            try:
                records.append(json.loads(stripped))
            except json.JSONDecodeError:
                logger.warning("Skipping malformed Karakeep manifest line in %s", path)
    return records


def get_manifest_path(config: ConfigLoader) -> Path:
    return Path(str(config.get("path"))) / "download_manifest.jsonl"


def read_manifest_offset(path: Path) -> int:
    if not path.exists():
        return 0
    return path.stat().st_size


def classify_file(path: str, media_type: str) -> Tuple[str, str]:
    lower = path.lower()
    if lower.endswith(".mp4"):
        return "video", "video/mp4"
    if lower.endswith((".jpg", ".jpeg")):
        if media_type == "gallery" and "_cover." not in lower:
            return "image", "image/jpeg"
        return "cover", "image/jpeg"
    if lower.endswith(".png"):
        if media_type == "gallery" and "_cover." not in lower:
            return "image", "image/png"
        return "cover", "image/png"
    if lower.endswith(".webp"):
        if media_type == "gallery" and "_cover." not in lower:
            return "image", "image/webp"
        return "cover", "image/webp"
    if lower.endswith(".mp3"):
        return "audio", "audio/mpeg"
    if lower.endswith("_data.json"):
        return "metadata", "application/json"
    if lower.endswith("_comments.json"):
        return "comments", "application/json"
    return "file", "application/octet-stream"


def normalize_manifest_path(path: str, base_path: Optional[Path] = None) -> str:
    manifest_path = Path(path)
    if manifest_path.is_absolute() or base_path is None:
        return str(manifest_path)
    return str(base_path / manifest_path)


def to_karakeep_item(
    record: Dict[str, Any], base_path: Optional[Path] = None
) -> Dict[str, Any]:
    media_type = str(record.get("media_type") or "")
    file_paths = record.get("file_paths") or []
    file_names = record.get("file_names") or []

    files = []
    for index, file_path in enumerate(file_paths):
        path = normalize_manifest_path(str(file_path), base_path)
        file_type, mime_type = classify_file(path, media_type)
        name = str(file_names[index]) if index < len(file_names) else Path(path).name
        files.append(
            {
                "type": file_type,
                "path": path,
                "name": name,
                "mimeType": mime_type,
            }
        )

    return {
        "awemeId": str(record.get("aweme_id") or ""),
        "title": str(record.get("desc") or ""),
        "author": str(record.get("author_name") or ""),
        "mediaType": media_type,
        "publishedAt": timestamp_to_iso(record.get("publish_timestamp")),
        "tags": list(record.get("tags") or []),
        "files": files,
        "raw": record,
    }


def validate_karakeep_url(url: str) -> Optional[Tuple[str, str]]:
    if not url or not url.strip():
        return "INVALID_URL", "url is required"

    stripped = url.strip()
    if is_short_url(stripped):
        return None

    parsed = URLParser.parse(stripped)
    if parsed is None:
        return "INVALID_URL", "Unsupported URL"

    url_type = str(parsed.get("type") or "")
    if url_type not in ALLOWED_URL_TYPES:
        return "UNSUPPORTED_URL_TYPE", "URL type is not supported by Karakeep adapter"
    return None


def enforce_karakeep_url_type(parsed: Dict[str, Any]) -> None:
    url_type = str(parsed.get("type") or "")
    if url_type not in ALLOWED_URL_TYPES:
        raise KarakeepUnsupportedUrlType(
            "Unsupported URL type for Karakeep adapter: %s" % url_type
        )


def failure_response(
    reason: str,
    message: str,
    *,
    status_code: int = 400,
    job_id: Optional[str] = None,
    status: str = JobStatus.FAILED,
    url: str = "",
) -> JSONResponse:
    payload: Dict[str, Any] = {
        "success": False,
        "source": SOURCE,
        "backend": BACKEND,
        "jobId": job_id,
        "status": status,
        "url": url,
        "result": None,
        "reason": reason,
        "message": message,
        "retryable": reason in RETRYABLE_REASONS,
    }
    return JSONResponse(status_code=status_code, content=payload)


def create_job_response(job: DownloadJob) -> Dict[str, Any]:
    return {
        "success": True,
        "source": SOURCE,
        "backend": BACKEND,
        "jobId": job.job_id,
        "status": job.status,
        "url": job.url,
    }


def _reason_from_error(error: Optional[str]) -> str:
    if not error:
        return "DOWNLOAD_FAILED"
    normalized = error[len("RuntimeError: "):] if error.startswith("RuntimeError: ") else error
    code = normalized.split(":", 1)[0]
    if code in RETRYABLE_REASONS or code in {
        "AUTH_REQUIRED", "CONTENT_UNAVAILABLE", "UPSTREAM_ERROR", "CONFIG_ERROR", "INVALID_URL",
    }:
        return code
    lowered = error.lower()
    if "resolve short url" in lowered:
        return "SHORT_URL_RESOLVE_FAILED"
    if "login" in lowered or "cookie" in lowered or "auth" in lowered:
        return "AUTH_REQUIRED"
    if "rate" in lowered or "limit" in lowered:
        return "RATE_LIMITED"
    if "verify" in lowered or "captcha" in lowered or "anti" in lowered:
        return "ANTI_BOT_BLOCKED"
    if "unsupported url type" in lowered or "karakeepunsupportedurltype" in lowered:
        return "UNSUPPORTED_URL_TYPE"
    if "unsupported url" in lowered:
        return "INVALID_URL"
    return "DOWNLOAD_FAILED"


def job_response(job: DownloadJob) -> Dict[str, Any]:
    if job.status == JobStatus.FAILED:
        if job.success > 0 and job.failed > 0:
            reason = "PARTIAL_DOWNLOAD"
        else:
            reason = _reason_from_error(job.error)
        message = job.error or ("Partial download" if reason == "PARTIAL_DOWNLOAD" else "")
        return {
            "success": False,
            "source": SOURCE,
            "backend": BACKEND,
            "jobId": job.job_id,
            "status": job.status,
            "url": job.url,
            "result": job.result if reason == "PARTIAL_DOWNLOAD" else None,
            "error": job.error,
            "reason": reason,
            "message": message,
            "retryable": reason in RETRYABLE_REASONS,
        }

    return {
        "success": True,
        "source": SOURCE,
        "backend": BACKEND,
        "jobId": job.job_id,
        "status": job.status,
        "url": job.url,
        "result": job.result if job.status == JobStatus.SUCCESS else None,
        "error": None,
    }
