import os
import re
import shutil
import tempfile
from urllib.parse import urlparse

import yt_dlp
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, HttpUrl
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.background import BackgroundTask


def get_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return get_remote_address(request)


INFO_RATE_LIMIT = os.getenv("INFO_RATE_LIMIT", "20/minute").strip()
DOWNLOAD_RATE_LIMIT = os.getenv("DOWNLOAD_RATE_LIMIT", "10/minute").strip()

limiter = Limiter(key_func=get_client_ip)

app = FastAPI(
    title="Vixrola Backend API",
    description="Social media video downloader API for Instagram, Facebook, Pinterest, Twitter/X, and TikTok.",
    version="1.0.0",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS via ALLOWED_ORIGINS env var (comma-separated) or default to "*"
raw_origins = os.getenv("ALLOWED_ORIGINS", "*").strip()
allowed_origins = ["*"] if raw_origins == "*" else [o.strip() for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False if allowed_origins == ["*"] else True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPPORTED_PLATFORMS = {
    "instagram": ("instagram.com", "instagr.am"),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
    "pinterest": ("pinterest.com", "pin.it", "pinterest.co.uk", "pinterest.in"),
    "twitter": ("twitter.com", "x.com", "t.co"),
    "tiktok": ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com"),
}


class VideoRequest(BaseModel):
    url: HttpUrl


class DownloadRequest(BaseModel):
    url: HttpUrl
    format_id: str | None = None


def detect_platform(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]

    for platform, domains in SUPPORTED_PLATFORMS.items():
        if any(host == d or host.endswith(f".{d}") for d in domains):
            return platform

    raise HTTPException(
        status_code=400,
        detail="Unsupported URL. Supported platforms: Instagram, Facebook, Pinterest, Twitter/X, TikTok.",
    )


def sanitize_filename(name: str, fallback: str = "video") -> str:
    cleaned = re.sub(r'[^\w\s-]', '', name or '').strip()
    cleaned = re.sub(r'[-\s]+', '_', cleaned)
    return (cleaned[:80] or fallback)


def get_base_ydl_opts() -> dict:
    return {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "extractor_args": {},
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "vixrola-backend"}


@app.post("/api/info")
@limiter.limit(INFO_RATE_LIMIT)
def get_video_info(request: Request, payload: VideoRequest):
    url = str(payload.url)
    platform = detect_platform(url)

    opts = get_base_ydl_opts()
    opts["skip_download"] = True

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise HTTPException(status_code=422, detail=f"Could not extract video info: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}")

    if not info:
        raise HTTPException(status_code=404, detail="No video found at the provided URL.")

    formats = []
    seen = set()
    for fmt in info.get("formats") or []:
        fmt_url = fmt.get("url")
        if not fmt_url:
            continue
        ext = fmt.get("ext") or "mp4"
        height = fmt.get("height")
        vcodec = fmt.get("vcodec") or "none"
        acodec = fmt.get("acodec") or "none"
        has_video = vcodec != "none"
        has_audio = acodec != "none"

        if not has_video and not has_audio:
            continue

        quality = f"{height}p" if height else ("audio" if not has_video else fmt.get("format_note") or "best")
        dedupe_key = (fmt.get("format_id"), ext, quality)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        formats.append(
            {
                "format_id": fmt.get("format_id"),
                "ext": ext,
                "quality": quality,
                "has_video": has_video,
                "has_audio": has_audio,
                "filesize": fmt.get("filesize") or fmt.get("filesize_approx"),
                "url": fmt_url,
            }
        )

    return {
        "platform": platform,
        "id": info.get("id"),
        "title": info.get("title") or "Untitled Video",
        "thumbnail": info.get("thumbnail"),
        "duration": info.get("duration"),
        "uploader": info.get("uploader"),
        "webpage_url": info.get("webpage_url") or url,
        "formats": formats,
    }


@app.post("/api/download")
@limiter.limit(DOWNLOAD_RATE_LIMIT)
def download_video(request: Request, payload: DownloadRequest):
    url = str(payload.url)
    platform = detect_platform(url)

    temp_dir = tempfile.mkdtemp(prefix="vixrola_")
    output_template = os.path.join(temp_dir, "%(id)s.%(ext)s")

    opts = get_base_ydl_opts()
    opts.update(
        {
            "outtmpl": output_template,
            "format": payload.format_id or "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best/bestvideo[ext=mp4]/bestvideo",
            "merge_output_format": "mp4",
        }
    )

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            if not os.path.exists(filename):
                base, _ = os.path.splitext(filename)
                mp4_path = f"{base}.mp4"
                if os.path.exists(mp4_path):
                    filename = mp4_path
    except yt_dlp.utils.DownloadError as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=422, detail=f"Download failed: {exc}")
    except Exception as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}")

    if not os.path.exists(filename):
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail="Downloaded file not found.")

    ext = os.path.splitext(filename)[1].lstrip(".") or "mp4"
    safe_title = sanitize_filename(info.get("title"), fallback=f"{platform}_video")
    download_name = f"{safe_title}.{ext}"

    return FileResponse(
        path=filename,
        filename=download_name,
        media_type=f"video/{ext}" if ext in ("mp4", "webm", "mov") else "application/octet-stream",
        background=BackgroundTask(shutil.rmtree, temp_dir, ignore_errors=True),
    )
