from functools import lru_cache

import numpy as np
from fastembed import TextEmbedding

from . import config

CATEGORIES = {
    "Funny": "a hilarious joke that makes people laugh",
    "Emotional": "a deeply emotional, touching personal story",
    "Important": "an important lesson, key insight or valuable advice",
    "Interesting": "a surprising fact or shocking revelation",
    "Engaging": "an exciting, dramatic moment or bold controversial opinion",
}
BORING = "routine introduction, sponsor advertisement, asking to like and subscribe"
SAMPLE_RATE = 16000


@lru_cache(maxsize=1)
def _model() -> TextEmbedding:
    return TextEmbedding(config.EMBED_MODEL)


def _embed(texts):
    vectors = np.array(list(_model().embed(texts)))
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def _candidates(segments):
    words = [w for s in segments for w in s["words"]]
    segment_ends = [s["end"] for s in segments]
    last_start = -10.0

    for seg in segments:
        start = seg["start"]
        if start - last_start < 5:
            continue
        low, high = start + config.MIN_CLIP, start + config.MAX_CLIP
        ends = [e for e in segment_ends if low <= e <= high]
        if not ends:
            ends = [w["end"] for w in words if low <= w["end"] <= high]
        if not ends:
            continue
        end = min(ends, key=lambda e: abs(e - start - config.TARGET_CLIP))
        inside = [w for w in words if w["start"] >= start and w["end"] <= end]
        if len(inside) < 25:
            continue
        last_start = start
        yield {
            "start": start,
            "end": end,
            "text": " ".join(w["text"] for w in inside),
            "rate": len(inside) / (end - start),
        }


def _zscore(values):
    values = np.asarray(values, dtype=float)
    return (values - values.mean()) / (values.std() + 1e-6)


def find_highlights(segments, audio, count):
    candidates = list(_candidates(segments))
    if not candidates:
        raise RuntimeError("Not enough continuous speech to build a 30-45s clip.")

    names = list(CATEGORIES)
    prototypes = _embed([CATEGORIES[n] for n in names] + [BORING])
    similarity = _embed([c["text"] for c in candidates]) @ prototypes.T

    loudness, variation = [], []
    for c in candidates:
        chunk = audio[int(c["start"] * SAMPLE_RATE):int(c["end"] * SAMPLE_RATE)]
        frames = chunk[: len(chunk) // 1600 * 1600].reshape(-1, 1600)
        rms = np.sqrt((frames ** 2).mean(axis=1)) if len(frames) else np.zeros(1)
        loudness.append(rms.mean())
        variation.append(rms.std())

    semantic = similarity[:, :-1].max(axis=1) - 0.5 * similarity[:, -1]
    scores = (
        1.0 * _zscore(semantic)
        + 0.35 * _zscore(loudness)
        + 0.45 * _zscore(variation)
        + 0.25 * _zscore([c["rate"] for c in candidates])
        + 0.15 * _zscore([c["text"].count("?") + c["text"].count("!")
                          for c in candidates])
    )
    category_scores = np.column_stack(
        [_zscore(similarity[:, i]) for i in range(len(names))]
    )

    chosen = []
    for i in np.argsort(scores)[::-1]:
        c = candidates[i]
        if any(c["start"] < o["end"] and c["end"] > o["start"] for o in chosen):
            continue
        c["category"] = names[int(category_scores[i].argmax())]
        c["score"] = int(round(100 / (1 + np.exp(-scores[i]))))
        chosen.append(c)
        if len(chosen) == count:
            break
    return chosen
