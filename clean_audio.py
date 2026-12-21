#!/usr/bin/env python3
"""Reduce wind and optionally separate vocals. Video is copied, not re-encoded.
Usage: python3 clean_audio.py clip.mp4 [more clips...] [--wind 0.8] [--keep-voice]
  --wind 0..1   how hard to cut wind (default 0.8; lower it if the engine sounds thin)
  --keep-voice  skip vocal separation (wind reduction only)
Writes <name>_clean.mov next to each clip. Originals are never modified."""
import argparse, subprocess, sys, tempfile, wave
from pathlib import Path
import numpy as np

SR, N, HOP = 48000, 4096, 1024

def run(cmd):
    return subprocess.run(cmd, capture_output=True, check=True).stdout

def reduce_wind(x, strength):
    """x: (samples, 2). Engines make narrow harmonic peaks; wind is a smooth rumble.
    Below about 1 kHz, keep the peaks and turn down what lies between them."""
    win = np.hanning(N + 1)[:-1]
    pad = np.pad(x, ((N, N), (0, 0)))
    starts = range(0, len(pad) - N, HOP)
    spec = np.array([np.fft.rfft(pad[i:i + N] * win[:, None], axis=0) for i in starts])
    mag = np.abs(spec).mean(axis=2)
    freqs = np.fft.rfftfreq(N, 1 / SR)
    top = np.searchsorted(freqs, 1300)
    wide = 15
    padded = np.pad(mag[:, :top + wide], ((0, 0), (wide // 2, wide // 2)), mode="reflect")
    floor = np.median(np.lib.stride_tricks.sliding_window_view(padded, wide, axis=1), axis=2)[:, :top]
    keep = np.clip((mag[:, :top] / (floor + 1e-9) - 1.2) / 2.0, 0, 1)
    # smooth over 3 frames to avoid warbling
    keep = (keep + np.vstack([keep[:1], keep[:-1]]) + np.vstack([keep[1:], keep[-1:]])) / 3
    fade = np.clip((1300 - freqs[:top]) / 500, 0, 1)
    gain = np.ones_like(mag)
    gain[:, :top] = 1 - strength * fade * (1 - keep)
    gain *= np.clip((freqs - 30) / 25, 0, 1)  # sub-bass thumps
    spec *= gain[:, :, None]
    out = np.zeros_like(pad)
    norm = np.zeros(len(pad))
    for k, i in enumerate(starts):
        out[i:i + N] += np.fft.irfft(spec[k], N, axis=0) * win[:, None]
        norm[i:i + N] += win ** 2
    return (out / np.maximum(norm, 1e-9)[:, None])[N:N + len(x)]

def read(p):
    raw = run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:a:0", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"])
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()

def write_wav(p, x):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())

def remove_voice(wav, tmp):
    subprocess.run([sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs",
                    "-o", str(tmp / "sep"), str(wav)], check=True)
    return read(tmp / "sep" / "htdemucs" / wav.stem / "no_vocals.wav")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--wind", type=float, default=0.8)
    ap.add_argument("--keep-voice", action="store_true")
    a = ap.parse_args()
    for name in a.clips:
        src = Path(name).expanduser().resolve()
        if src.stem.endswith("_clean"):
            continue
        out = src.with_name(src.stem + "_clean.mov")
        if out.exists():
            print("skip (exists):", out.name)
            continue
        print("->", src.name)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            x = read(src)
            if not a.keep_voice:
                write_wav(tmp / "in.wav", x)
                x = remove_voice(tmp / "in.wav", tmp)
            x = reduce_wind(x, min(max(a.wind, 0), 1))
            x *= min(1.0, 0.95 / max(np.abs(x).max(), 1e-9))
            write_wav(tmp / "out.wav", x)
            run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-i", str(tmp / "out.wav"), "-map", "0:v:0", "-map", "1:a:0",
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-map_metadata", "0", str(out)])
        print("   saved", out.name)

if __name__ == "__main__":
    main()
