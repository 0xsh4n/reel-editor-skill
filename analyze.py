#!/usr/bin/env python3
"""Scan a media folder and write a report, beat estimates and contact sheets."""
import json, subprocess, sys
from pathlib import Path
import numpy as np

VIDEO = {".mp4", ".mov", ".m4v", ".mkv"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".flac"}

def run(cmd):
    return subprocess.run(cmd, capture_output=True, check=True).stdout

def probe(p):
    return json.loads(run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(p)]))

def rate(s):
    a, b = s.split("/")
    return float(a) / float(b) if float(b) else 0.0

def frames(p, fps):
    """Sample grayscale frames with a consistent size for relative scoring."""
    vf = f"fps={fps}:start_time=0,scale=480:480:force_original_aspect_ratio=decrease:force_divisible_by=2,format=gray"
    first = run(["ffmpeg", "-v", "error", "-i", str(p), "-vf", vf, "-frames:v", "1", "-f", "image2pipe", "-c:v", "pgm", "-"])
    w, h = map(int, first.split(b"\n")[1].split())
    raw = run(["ffmpeg", "-v", "error", "-i", str(p), "-vf", vf, "-f", "rawvideo", "-"])
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)

def sharpness(f):
    lap = -4 * f[1:-1, 1:-1] + f[:-2, 1:-1] + f[2:, 1:-1] + f[1:-1, :-2] + f[1:-1, 2:]
    return float(lap.var())

def video_info(p, sheets):
    d = probe(p)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    dur = float(d["format"]["duration"])
    w, h = v["width"], v["height"]
    rot = next((x.get("rotation", 0) for x in v.get("side_data_list", []) if "rotation" in x), 0)
    if abs(int(rot)) % 180 == 90:
        w, h = h, w
    fps = max(1 / dur, min(2, 120 / dur))
    fr = frames(p, fps)
    sh = np.array([sharpness(f) for f in fr])
    luma = np.array([f.mean() for f in fr])
    clipped = np.array([(f >= 250).mean() for f in fr])
    # best 2-second windows: sharp and well exposed
    n = max(1, min(len(fr), int(2 * fps)))
    score = sh * np.clip(1 - np.abs(luma - 115) / 140, 0.2, 1) * (1 - clipped)
    win = np.convolve(score, np.ones(n) / n, mode="valid")
    best = []
    for i in np.argsort(win)[::-1]:
        if all(abs(i - j) >= n for j in best):
            best.append(int(i))
        if len(best) == 3:
            break
    sheet = sheets / f"{p.stem}_{p.suffix[1:]}.jpg"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-vf",
         f"fps={12/dur:.8f}:start_time=0,scale=270:-2,tile=4x3", "-frames:v", "1", str(sheet)])
    flags = []
    if min(w, h) < 1080: flags.append("below 1080p: will look soft, use briefly or skip")
    if w > h: flags.append("landscape")
    if h > w: flags.append("portrait")
    if luma.mean() < 60: flags.append("dark")
    if clipped.mean() > 0.05: flags.append("blown highlights")
    hdr = v.get("color_transfer") in ("arib-std-b67", "smpte2084")
    return {"file": p.name, "seconds": round(dur, 2), "size": f"{w}x{h}", "fps": round(rate(v["avg_frame_rate"]), 2),
            "codec": v["codec_name"], "mbps": round(int(d["format"].get("bit_rate", 0)) / 1e6, 1), "hdr": hdr,
            "sharpness": round(float(np.median(sh)), 1), "brightness": round(float(luma.mean())),
            "best_start_seconds": [round(i / fps, 2) for i in best], "flags": flags,
            "contact_sheet": sheet.name,
            "contact_times_seconds_approx": [round(i * dur / 12, 2) for i in range(12)]}

def music_info(p):
    sr, hop, size = 22050, 512, 1024
    x = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]), np.float32)
    out = {"file": p.name, "seconds": round(len(x) / sr, 2)}
    if len(x) < sr * 4:
        return out
    win = np.hanning(size)
    mag = np.array([np.abs(np.fft.rfft(x[i:i + size] * win)) for i in range(0, len(x) - size, hop)])
    flux = np.maximum(np.diff(np.log1p(mag), axis=0), 0).sum(axis=1)
    flux = np.maximum(flux - flux.mean(), 0)
    if flux.max() == 0:
        return out
    rate_ = sr / hop
    lo, hi = int(rate_ * 60 / 180), int(rate_ * 60 / 70)
    ac = np.array([np.dot(flux[:-l], flux[l:]) / (len(flux) - l) for l in range(lo, hi + 1)])
    base = lo + int(ac.argmax())
    # refine to a fractional period so the grid does not drift over a long track
    best = (-1, base, 0)
    for period in np.arange(base - 1, base + 1, 0.02):
        for phase in range(int(period)):
            idx = np.arange(phase, len(flux) - 1, period).round().astype(int)
            s = flux[idx].mean()
            if s > best[0]:
                best = (s, period, phase)
    _, period, phase = best
    offset = size / 2 / sr
    out["bpm"] = round(float(60 * rate_ / period), 1)
    out["beats_seconds"] = [round(float(i / rate_ + offset), 2) for i in np.arange(phase, len(flux), period)]
    return out

def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python analyze.py MEDIA_DIR")
    root = Path(sys.argv[1]).expanduser().resolve()
    out = root / "_analysis"
    out.mkdir(exist_ok=True)
    clips, music, failed = [], [], []
    for p in sorted(root.iterdir()):
        ext = p.suffix.lower()
        try:
            if ext in VIDEO:
                print("clip ", p.name); clips.append(video_info(p, out))
            elif ext in AUDIO:
                print("music", p.name); music.append(music_info(p))
        except Exception as e:
            failed.append(f"{p.name}: {type(e).__name__}")
    (out / "plan_data.json").write_text(json.dumps({"clips": clips, "music": music, "failed": failed}, indent=1), encoding="utf-8")
    md = ["# Footage report", "", "| Clip | Sec | Size | FPS | Mbps | HDR | Sharpness | Brightness | Best starts (s) | Notes |", "|" + "---|" * 10]
    for c in clips:
        md.append(f"| {c['file']} | {c['seconds']} | {c['size']} | {c['fps']} | {c['mbps']} | {'yes' if c['hdr'] else 'no'} | {c['sharpness']} | {c['brightness']} | {', '.join(map(str, c['best_start_seconds']))} | {'; '.join(c['flags'])} |")
    for m in music:
        md += ["", f"**{m['file']}**: {m['seconds']} s, about {m.get('bpm', '?')} BPM (estimate; full beat list in plan_data.json)"]
    if failed:
        md += ["", "Could not read: " + "; ".join(failed)]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("Done ->", out)

if __name__ == "__main__":
    main()
