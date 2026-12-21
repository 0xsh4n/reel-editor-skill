#!/usr/bin/env python3
"""Compare aligned versions of the same video.
Usage: python check_quality.py REFERENCE_VIDEO COMPARISON_VIDEO"""
import re, subprocess, sys, tempfile
from pathlib import Path
from analyze import probe, rate, frames, sharpness

def specs(p):
    d = probe(p)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    return {"width": v["width"], "height": v["height"], "fps": round(rate(v["avg_frame_rate"]), 2), "codec": v["codec_name"],
            "Mbps": round(int(d["format"]["bit_rate"]) / 1e6, 1), "transfer": v.get("color_transfer", "untagged"),
            "seconds": round(float(d["format"]["duration"]), 2)}

def compare(ref, new, metric):
    r = specs(ref)
    graph = (f"[0:v]scale={r['width']}:{r['height']}:flags=bicubic,fps={r['fps']},setpts=PTS-STARTPTS[a];"
             f"[1:v]fps={r['fps']},setpts=PTS-STARTPTS[b];[a][b]{metric}")
    res = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(new), "-i", str(ref), "-lavfi", graph, "-f", "null", "-"],
                         capture_output=True, text=True)
    m = re.search(r"VMAF score: ([\d.]+)|All:([\d.]+)", res.stderr)
    return float(m.group(1) or m.group(2)) if m else None

def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    ref, new = (Path(a).expanduser() for a in sys.argv[1:])
    a, b = specs(ref), specs(new)
    print(f"{'':10}{'export':>14}{'compared':>14}")
    for k in a:
        print(f"{k:10}{str(a[k]):>14}{str(b[k]):>14}")
    sa = frames(ref, 1); sb = frames(new, 1)
    x, y = (sum(map(sharpness, f)) / len(f) for f in (sa, sb))
    print(f"\nEdge detail kept: {100 * y / x:.0f}% (above 100% can mean added sharpening or noise, not real detail)")
    print(f"SSIM: {compare(ref, new, 'ssim')}  (1.0 = identical)")
    v = compare(ref, new, "libvmaf")
    print(f"VMAF: {v}  (100 = identical)" if v is not None else "VMAF: not available in this ffmpeg build")
    if abs(a["seconds"] - b["seconds"]) > 0.5:
        print("WARNING: lengths differ, so SSIM/VMAF are not reliable.")

if __name__ == "__main__":
    main()
