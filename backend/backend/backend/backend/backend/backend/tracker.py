import subprocess
from pathlib import Path

import cv2
import numpy as np

SAMPLE_FPS = 4
COMMAND_FPS = 15


def crop_size(width: int, height: int):
    if width / height >= 9 / 16:
        crop_w, crop_h = int(height * 9 / 16), height
    else:
        crop_w, crop_h = width, int(width * 16 / 9)
    return crop_w - crop_w % 2, crop_h - crop_h % 2


def _face_centres(source: Path, start: float, length: float, info: dict):
    scale = min(1.0, 640 / info["width"])
    w = int(info["width"] * scale) // 2 * 2
    h = int(info["height"] * scale) // 2 * 2
    process = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
         "-i", str(source), "-vf", f"fps={SAMPLE_FPS},scale={w}:{h}",
         "-pix_fmt", "gray", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    detector = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    centres, previous = [], None
    while True:
        raw = process.stdout.read(w * h)
        if len(raw) < w * h:
            break
        frame = np.frombuffer(raw, np.uint8).reshape(h, w)
        faces = detector.detectMultiScale(frame, 1.1, 6, minSize=(36, 36))
        if len(faces):
            def rank(face):
                x, y, fw, fh = face
                centre = (x + fw / 2) / w
                penalty = abs(centre - previous[0]) if previous else 0
                return fw * fh / (w * h) - 0.15 * penalty

            x, y, fw, fh = max(faces, key=rank)
            previous = ((x + fw / 2) / w, (y + fh / 2) / h)
        centres.append(previous)
    process.stdout.close()
    process.wait()
    return centres


def write_crop_commands(source, start, length, info, commands_path: Path):
    """Write an FFmpeg sendcmd file that moves the crop window with the face."""
    crop_w, crop_h = crop_size(info["width"], info["height"])
    centres = _face_centres(source, start, length, info) or [None]
    first = next((c for c in centres if c), (0.5, 0.5))

    path, last = [], first
    for c in centres:
        last = c or last
        path.append(last)

    smooth, current = [], np.array(first)
    for target in path:
        delta = np.array(target) - current
        # Dead zone prevents jitter from small head movements.
        current = current + np.where(np.abs(delta) > 0.03, delta * 0.25, 0)
        smooth.append(current)
    smooth = np.array(smooth)

    times = np.arange(len(smooth)) / SAMPLE_FPS
    steps = np.arange(0, length, 1 / COMMAND_FPS)
    xs = np.interp(steps, times, smooth[:, 0]) * info["width"] - crop_w / 2
    ys = np.interp(steps, times, smooth[:, 1]) * info["height"] - crop_h / 2
    xs = np.clip(xs, 0, info["width"] - crop_w).astype(int)
    ys = np.clip(ys, 0, info["height"] - crop_h).astype(int)

    commands_path.write_text(
        "".join(f"{t:.3f} crop x {x}, crop y {y};\n"
                for t, x, y in zip(steps, xs, ys)),
        encoding="utf-8",
    )
    return crop_w, crop_h, int(xs[0]), int(ys[0])
