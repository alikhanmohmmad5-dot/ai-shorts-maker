from pathlib import Path

from deep_translator import GoogleTranslator

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Noto Sans Devanagari,76,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,70,70,620,1
Style: Sub,Noto Sans Devanagari,48,&H00F5D0E9,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,80,80,300,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def _clean(text: str) -> str:
    return text.replace("\\", "").replace("{", "").replace("}", "").replace("\n", " ")


def _event(start, end, style, text):
    return f"Dialogue: 0,{_time(start)},{_time(end)},{style},,0,0,0,,{text}\n"


def build_subtitles(segments, language, start, end, output: Path):
    """Create animated ASS subtitles. Returns a list of warnings."""
    lines, warnings = [], []
    inside = [s for s in segments if s["end"] > start and s["start"] < end]
    targets = [t for t in ("hi", "en") if t != language]
    translations = {}
    for target in targets:
        try:
            translator = GoogleTranslator(source="auto", target=target)
            translations[target] = [translator.translate(s["text"]) or ""
                                    for s in inside]
        except Exception as exc:
            name = "Hindi" if target == "hi" else "English"
            warnings.append(f"{name} translation unavailable: {exc}")

    for index, seg in enumerate(inside):
        words = [w for w in seg["words"] if w["start"] >= start and w["end"] <= end]
        for i in range(0, len(words), 4):
            group = words[i:i + 4]
            for j, word in enumerate(group):
                begin = word["start"] - start
                if j + 1 < len(group):
                    finish = group[j + 1]["start"] - start
                else:
                    finish = word["end"] - start
                parts = []
                for k, other in enumerate(group):
                    text = _clean(other["text"])
                    if k == j:
                        text = "{\\c&H00E5FF&}" + text + "{\\c&HFFFFFF&}"
                    parts.append(text)
                pop = ("{\\fad(80,0)\\fscx85\\fscy85\\t(0,120,\\fscx100\\fscy100)}"
                       if j == 0 else "")
                lines.append(_event(begin, finish, "Main", pop + " ".join(parts)))

        extra = [_clean(translations[t][index]) for t in targets if t in translations]
        if extra:
            lines.append(_event(
                max(seg["start"], start) - start,
                min(seg["end"], end) - start,
                "Sub", "{\\fad(150,100)}" + "\\N".join(extra),
            ))

    output.write_text(HEADER + "".join(lines), encoding="utf-8")
    return warnings
