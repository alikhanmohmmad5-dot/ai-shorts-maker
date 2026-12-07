from functools import lru_cache
from pathlib import Path

from faster_whisper import WhisperModel

from . import config


@lru_cache(maxsize=1)
def _model() -> WhisperModel:
    return WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")


def _run(path: Path, language):
    return _model().transcribe(
        str(path), language=language, word_timestamps=True,
        vad_filter=True, beam_size=5,
    )


def transcribe(path: Path, duration: float, on_progress):
    segments, info = _run(path, None)
    language = info.language
    # Spoken Hindi is often detected as Urdu; force Devanagari output.
    if language == "ur":
        language = "hi"
        segments, info = _run(path, language)

    output = []
    for seg in segments:
        words = [
            {"start": w.start, "end": w.end, "text": w.word.strip()}
            for w in (seg.words or []) if w.word.strip()
        ]
        if words:
            output.append({
                "start": words[0]["start"],
                "end": words[-1]["end"],
                "text": seg.text.strip(),
                "words": words,
            })
        on_progress(min(seg.end / duration, 1.0))

    if not output:
        raise RuntimeError("No speech was detected in this video.")
    return output, language
