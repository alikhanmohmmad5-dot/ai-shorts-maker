import logging
import re
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, media, pipeline

app = FastAPI(title="AI Shorts Maker")
executor = ThreadPoolExecutor(max_workers=1)
jobs: dict = {}
log = logging.getLogger("shorts")


def cleanup():
    now = time.time()
    for folder in config.DATA_DIR.iterdir():
        job = jobs.get(folder.name)
        active = job and job["status"] in ("queued", "processing")
        if folder.is_dir() and not active and now - folder.stat().st_mtime > config.JOB_TTL_SEC:
            shutil.rmtree(folder, ignore_errors=True)
            jobs.pop(folder.name, None)


def worker(job, job_dir, url, upload, count):
    job.update(status="processing", stage="Starting")
    try:
        pipeline.run(job, job_dir, url, upload, count)
        job.update(status="done", stage="Done", progress=100)
    except Exception as exc:
        log.exception("Job %s failed", job["id"])
        job.update(status="error", error=str(exc))


@app.post("/api/jobs", status_code=202)
def create_job(
    url: str = Form(""),
    count: int = Form(3),
    file: UploadFile | None = File(None),
):
    cleanup()
    has_file = file is not None and bool(file.filename)
    if bool(url.strip()) == has_file:
        raise HTTPException(400, "Provide either a YouTube URL or a video file.")
    if not 1 <= count <= 6:
        raise HTTPException(400, "Number of shorts must be between 1 and 6.")
    if sum(j["status"] in ("queued", "processing") for j in jobs.values()) >= config.MAX_QUEUE:
        raise HTTPException(429, "Server is busy. Please try again shortly.")

    if url.strip():
        try:
            url = media.validate_url(url)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    else:
        url = ""
        extension = Path(file.filename).suffix.lower()
        if extension not in config.ALLOWED_EXT:
            raise HTTPException(400, "Unsupported video format.")

    job_id = uuid.uuid4().hex
    job_dir = config.DATA_DIR / job_id
    job_dir.mkdir()
    upload = None

    if has_file:
        upload = job_dir / f"source{extension}"
        size = 0
        with upload.open("wb") as target:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > config.MAX_UPLOAD_MB * 1024 * 1024:
                    break
                target.write(chunk)
        if size > config.MAX_UPLOAD_MB * 1024 * 1024:
            shutil.rmtree(job_dir)
            raise HTTPException(413, f"File exceeds {config.MAX_UPLOAD_MB} MB.")

    job = {"id": job_id, "status": "queued", "stage": "Waiting in queue",
           "progress": 0, "clips": [], "warnings": [], "error": None}
    jobs[job_id] = job
    executor.submit(worker, job, job_dir, url, upload, count)
    return {"id": job_id}


def get_job_or_404(job_id: str) -> dict:
    if job_id not in jobs:
        raise HTTPException(404, "Job not found or expired.")
    return jobs[job_id]


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    return get_job_or_404(job_id)


@app.get("/api/jobs/{job_id}/clips/{name}")
def get_clip(job_id: str, name: str, download: bool = False):
    get_job_or_404(job_id)
    path = config.DATA_DIR / job_id / name
    if not re.fullmatch(r"short_\d+\.mp4", name) or not path.is_file():
        raise HTTPException(404, "Clip not found.")
    return FileResponse(path, media_type="video/mp4",
                        filename=name if download else None)


@app.get("/api/jobs/{job_id}/download-all")
def download_all(job_id: str):
    job = get_job_or_404(job_id)
    path = config.DATA_DIR / job_id / "all_shorts.zip"
    if job["status"] != "done" or not path.is_file():
        raise HTTPException(409, "Shorts are not ready yet.")
    return FileResponse(path, media_type="application/zip", filename="all_shorts.zip")


@app.get("/api/health")
def health():
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None}


if config.FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
