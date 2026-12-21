"""Shared media, framing and color helpers for the reel toolkit."""
import json
import math
import subprocess
from pathlib import Path

VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
DEFAULT_GRADE = dict(exposure=0, contrast=1, saturation=1, warmth=0, sharpen=0, denoise=0)


def probe(path):
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)
    ]))


def video_stream(data):
    return next(s for s in data["streams"] if s["codec_type"] == "video")


def dimensions(stream):
    w, h = stream["width"], stream["height"]
    rotation = next((s["rotation"] for s in stream.get("side_data_list", []) if "rotation" in s),
                    stream.get("tags", {}).get("rotate", 0))
    return (h, w) if abs(int(float(rotation))) % 180 == 90 else (w, h)


def rate(value):
    if "/" in str(value):
        a, b = map(float, str(value).split("/"))
        return a / b if b else 0
    return float(value)


def load_plan(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def source_path(root, name):
    return (Path(root) / name).resolve()


def canvas(plan, sizes):
    """Choose the first source in the majority orientation for auto framing."""
    aspect = plan.get("aspect", "auto")
    if not sizes:
        raise ValueError("No video sources in plan")
    if aspect == "auto":
        portrait = sum(h > w for w, h in sizes) > len(sizes) / 2
        w, h = next(((w, h) for w, h in sizes if (h > w) == portrait), sizes[0])
        ratio = w / h
    else:
        a, b = map(float, aspect.split(":"))
        if min(a, b) <= 0:
            raise ValueError("Aspect ratio must be positive")
        ratio = a / b
    edge = int(plan.get("long_edge", 1920))
    if edge < 2:
        raise ValueError("long_edge must be at least 2")
    even = lambda n: max(2, round(n / 2) * 2)
    return (even(edge), even(edge / ratio)) if ratio >= 1 else (even(edge * ratio), even(edge))


def grade_settings(plan, cut):
    grade = dict(DEFAULT_GRADE)
    grade.update(plan.get("grade", {}))
    grade.update(cut.get("grade", {}))
    limits = {"exposure": (-3, 3), "contrast": (0.5, 1.5), "saturation": (0, 2),
              "warmth": (-0.2, 0.2), "sharpen": (0, 0.3), "denoise": (0, 2)}
    for key, (low, high) in limits.items():
        grade[key] = float(grade[key])
        if not math.isfinite(grade[key]) or not low <= grade[key] <= high:
            raise ValueError(f"{key} must be between {low} and {high}")
    return grade


def write_lut(path, grade):
    """Write a display-referred Rec.709 look, shared with Resolve."""
    def transform(rgb):
        # Approximate exposure in linear light using a 2.4 display gamma.
        rgb = [max(0, v ** 2.4 * 2 ** grade["exposure"]) ** (1 / 2.4) for v in rgb]
        rgb = [(v - 0.5) * grade["contrast"] + 0.5 for v in rgb]
        luma = sum(v * w for v, w in zip(rgb, (0.2126, 0.7152, 0.0722)))
        rgb = [luma + (v - luma) * grade["saturation"] for v in rgb]
        mid = 4 * max(0, min(1, luma)) * (1 - max(0, min(1, luma)))
        rgb[0] += grade["warmth"] * mid
        rgb[2] -= grade["warmth"] * mid
        return [max(0, min(1, v)) for v in rgb]

    with Path(path).open("w", encoding="ascii") as f:
        f.write('TITLE "Reel toolkit Rec709"\nLUT_3D_SIZE 33\n')
        for b in range(33):
            for g in range(33):
                for r in range(33):
                    f.write(" ".join(f"{v:.7f}" for v in transform((r/32, g/32, b/32))) + "\n")
