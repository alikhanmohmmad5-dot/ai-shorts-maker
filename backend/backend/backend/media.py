import json
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import yt_dlp

from . import config

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def validate_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or parsed.hostname not in YOUTUBE_HOSTS:
        raise ValueError("Please paste a valid YouTube video URL.")
    return url.strip()


def download_youtube(url: str, job_dir: Path, on_progress) -> Path:
    def hook(d):
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d["status"] == "downloading" and total:
            on_progress(min(d["downloaded_bytes"] / total, 1.0))

    def check(info, *, incomplete):
        if info.get("is_live"):
            return "Live streams are not supported."
        if (info.get("duration") or 0) > config.MAX_DURATION_SEC:
            return "Video is too long."
        return None

    options = {
        "format": "bv*[height<=1080]+ba/b[height<=1080]",
        "merge_output_format": "mp4",
        "outtmpl": str(job_dir / "source.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "max_filesize": config.MAX_UPLOAD_MB * 1024 * 1024,
        "progress_hooks": [hook],
        "match_filter": check,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])
    except yt_dlp.utils.DownloadError as exc:
        raise RuntimeError(
            f"YouTube download failed. Upload the video file instead. ({exc})"
        ) from exc

    merged = job_dir / "source.mp4"
    if not merged.exists():
        raise RuntimeError("Download rejected: video is live, too long or too large.")
    return merged


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError("This file is not a readable video.")
    data = json.loads(result.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise RuntimeError("No video stream found.")
    if not any(s["codec_type"] == "audio" for s in data["streams"]):
        raise RuntimeError("The video has no audio track.")

    width, height = int(video["width"]), int(video["height"])
    sar = video.get("sample_aspect_ratio", "1:1")
    try:
        num, den = map(int, sar.split(":"))
        if num > 0 and den > 0:
            width = round(width * num / den)
    except ValueError:
        pass
    rotation = 0
    for side in video.get("side_data_list", []):
        rotation = int(side.get("rotation", rotation))
    if abs(rotation) % 180 == 90:
        width, height = height, width

    return {
        "width": width - width % 2,
        "height": height - height % 2,
        "duration": float(data["format"]["duration"]),
    }


def load_audio(path: Path, rate: int = 16000) -> np.ndarray:
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-ar", str(rate), "-f", "s16le", "-"],
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not read the audio track.")
    return np.frombuffer(result.stdout, np.int16).astype(np.float32) / 32768.0
