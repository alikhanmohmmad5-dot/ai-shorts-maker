import subprocess
import zipfile
from pathlib import Path

from . import config, highlights, media, subtitles, tracker, transcriber


def _render(source, job_dir: Path, index, clip, info, on_progress):
    start, length = clip["start"], clip["end"] - clip["start"]
    commands = f"crop_{index}.txt"
    subs = f"subs_{index}.ass"
    name = f"short_{index}.mp4"
    cw, ch, x, y = tracker.write_crop_commands(
        source, start, length, info, job_dir / commands
    )
    out_w, out_h = (1080, 1920) if min(info["width"], info["height"]) >= 1080 else (720, 1280)
    filters = (
        f"scale={info['width']}:{info['height']},setsar=1,"
        f"sendcmd=f={commands},crop={cw}:{ch}:{x}:{y},"
        f"scale={out_w}:{out_h}:flags=lanczos,ass={subs}"
    )
    log = job_dir / f"ffmpeg_{index}.log"
    with log.open("w") as errors:
        process = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-nostats", "-progress", "pipe:1",
             "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", source.name,
             "-map", "0:v:0", "-map", "0:a:0", "-vf", filters,
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", name],
            cwd=job_dir, stdout=subprocess.PIPE, stderr=errors, text=True,
        )
        for line in process.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and value.isdigit():
                on_progress(min(int(value) / 1e6 / length, 1.0))
        process.wait()
    if process.returncode != 0:
        raise RuntimeError("Rendering failed: " + log.read_text()[-400:])
    return name


def run(job: dict, job_dir: Path, url, upload: Path, count: int):
    def update(stage, percent):
        job.update(stage=stage, progress=int(percent))

    if url:
        update("Downloading video", 1)
        source = media.download_youtube(
            url, job_dir, lambda f: update("Downloading video", 1 + f * 14)
        )
    else:
        source = upload

    info = media.probe(source)
    if info["duration"] < config.MIN_CLIP:
        raise RuntimeError("Video must be at least 30 seconds long.")
    if info["duration"] > config.MAX_DURATION_SEC:
        raise RuntimeError("Video is too long.")

    update("Loading speech model", 15)
    segments, language = transcriber.transcribe(
        source, info["duration"],
        lambda f: update("Transcribing speech", 15 + f * 40),
    )

    update("Finding the best moments", 56)
    clips = highlights.find_highlights(segments, media.load_audio(source), count)

    step = 38 / len(clips)
    for i, clip in enumerate(clips, 1):
        base = 60 + (i - 1) * step
        label = f"Creating short {i} of {len(clips)}"
        update(label, base)
        warnings = subtitles.build_subtitles(
            segments, language, clip["start"], clip["end"],
            job_dir / f"subs_{i}.ass",
        )
        job["warnings"] = sorted(set(job["warnings"] + warnings))
        name = _render(source, job_dir, i, clip, info,
                       lambda f: update(label, base + f * step))
        job["clips"].append({
            "name": name,
            "start": round(clip["start"], 1),
            "duration": round(clip["end"] - clip["start"], 1),
            "category": clip["category"],
            "score": clip["score"],
            "preview": clip["text"][:140],
        })

    update("Packaging downloads", 99)
    with zipfile.ZipFile(job_dir / "all_shorts.zip", "w", zipfile.ZIP_STORED) as archive:
        for clip in job["clips"]:
            archive.write(job_dir / clip["name"], clip["name"])
