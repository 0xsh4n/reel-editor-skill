#!/usr/bin/env python3
"""Save the audio of videos as MP3.
Usage: python extract_audio.py VIDEO_OR_FOLDER [more paths...]   Needs: ffmpeg.
Writes <name>.mp3 next to each video. Existing files are not overwritten."""
import subprocess, sys
from pathlib import Path

VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    files = []
    for a in sys.argv[1:]:
        p = Path(a).expanduser().resolve()
        files += sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO) if p.is_dir() else [p]
    for f in files:
        out = f.with_suffix(".mp3")
        if out.exists():
            print("skip (exists):", out.name)
            continue
        r = subprocess.run(["ffmpeg", "-v", "error", "-n", "-i", str(f), "-map", "0:a:0", "-c:a", "libmp3lame", "-q:a", "0", str(out)],
                           capture_output=True, text=True)
        if r.returncode:
            out.unlink(missing_ok=True)
            print("failed (no audio track or unreadable):", f.name)
        else:
            print("saved:", out.name)

if __name__ == "__main__":
    main()
