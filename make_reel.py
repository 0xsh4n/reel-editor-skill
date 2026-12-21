#!/usr/bin/env python3
"""Render a configurable, native-or-custom-aspect reel with FFmpeg."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from reelkit import (canvas, dimensions, grade_settings, load_plan, probe,
                     source_path, video_stream, write_lut)


def run(command, cwd):
    subprocess.run(command, cwd=cwd, check=True)


def framing_filter(w, h, cut, framing):
    if framing == "fit":
        return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:"
                f"flags=lanczos:in_color_matrix=bt709:out_color_matrix=bt709,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    if framing != "fill":
        raise ValueError("framing must be fit or fill")
    zoom = float(cut.get("zoom", 1))
    x, y = float(cut.get("focus_x", 0.5)), float(cut.get("focus_y", 0.5))
    if not (1 <= zoom <= 1.1 and 0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("fill requires zoom 1–1.1 and focus values 0–1")
    zw, zh = round(w * zoom / 2) * 2, round(h * zoom / 2) * 2
    return (f"scale={zw}:{zh}:force_original_aspect_ratio=increase:force_divisible_by=2:"
            f"flags=lanczos:in_color_matrix=bt709:out_color_matrix=bt709,"
            f"crop={w}:{h}:(iw-ow)*{x}:(ih-oh)*{y},setsar=1")


def render(root, plan, output, preview=False, overwrite=False):
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} exists. Choose another output or pass --overwrite.")
    cuts = plan["cuts"]
    if not cuts:
        raise ValueError("The plan needs at least one cut")
    files = list(dict.fromkeys(source_path(root, c["file"]) for c in cuts))
    protected = files + ([source_path(root, plan["music"])] if plan.get("music") else [])
    if plan.get("subtitles"):
        protected.append(source_path(root, plan["subtitles"]))
    if output.resolve() in protected:
        raise ValueError("Output must not be a source file")
    data = {p: probe(p) for p in files}
    sizes = [dimensions(video_stream(data[p])) for p in files]
    settings = dict(plan)
    if preview:
        settings["long_edge"] = min(int(plan.get("long_edge", 1920)), 960)
    w, h = canvas(settings, sizes)
    fps = int(plan.get("fps", 30))
    if fps < 1:
        raise ValueError("fps must be a positive integer")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="reelkit_") as temp:
        work = Path(temp)
        captions = plan.get("subtitles")
        if captions:
            shutil.copyfile(source_path(root, captions), work / "captions.srt")
        elapsed = 0
        seconds = 0.0
        segments = []
        luts = {}
        for i, cut in enumerate(cuts):
            src = source_path(root, cut["file"])
            stream = video_stream(data[src])
            start, duration = float(cut["start"]), float(cut["duration"])
            if start < 0 or duration <= 0:
                raise ValueError("Cut start must be nonnegative and duration positive")
            seconds += duration
            target = round(seconds * fps)
            count = target - elapsed
            if count < 1:
                raise ValueError("Each cut must span at least one output frame")
            duration = count / fps
            source_duration = float(data[src]["format"]["duration"])
            if start + duration > source_duration + 0.05:
                raise ValueError(f"Cut exceeds source duration: {src.name}")
            grade = grade_settings(plan, cut)
            key = tuple(grade[k] for k in ("exposure", "contrast", "saturation", "warmth"))
            if key not in luts:
                name = f"grade_{len(luts)}.cube"
                write_lut(work / name, grade)
                luts[key] = name
            filters = [f"fps={fps}"]
            if stream.get("color_transfer") in ("smpte2084", "arib-std-b67"):
                filters += ["zscale=t=linear:npl=100", "format=gbrpf32le",
                            "zscale=p=bt709", "tonemap=tonemap=hable:desat=0",
                            "zscale=t=bt709:m=bt709:r=tv"]
            filters += [framing_filter(w, h, cut, plan.get("framing", "fit")),
                        "format=gbrp16le", f"lut3d=file={luts[key]}:interp=tetrahedral",
                        "scale=out_color_matrix=bt709", "format=yuv420p"]
            if grade["denoise"]:
                d = grade["denoise"]
                filters.append(f"hqdn3d={d}:{1.5*d}:0:0")
            if grade["sharpen"]:
                filters.append(f"unsharp=5:5:{grade['sharpen']}:3:3:0")
            if captions:
                filters += [f"setpts=PTS+{elapsed}/{fps}/TB", "subtitles=captions.srt",
                            "setpts=PTS-STARTPTS"]
            segment = work / f"shot_{i:04}.mp4"
            cmd = ["ffmpeg", "-v", "error", "-y", "-filter_threads", "2", "-ss", str(start),
                   "-threads", "4", "-i", str(src)]
            audio = any(s["codec_type"] == "audio" for s in data[src]["streams"])
            if audio:
                cmd += ["-map", "0:v:0", "-map", "0:a:0", "-af",
                        f"aresample=48000,aformat=channel_layouts=stereo,"
                        f"volume={float(plan.get('clip_volume', 0.2))},apad,atrim=duration={duration},"
                        f"afade=t=in:d=0.03,afade=t=out:st={max(0,duration-0.03)}:d=0.03"]
            else:
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                        "-map", "0:v:0", "-map", "1:a:0"]
            cmd += ["-vf", ",".join(filters), "-frames:v", str(count), "-t", str(duration),
                    "-c:v", "libx264", "-preset", "veryfast" if preview else "slow",
                    "-crf", "23" if preview else "17", "-threads", "4",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(segment)]
            print(f"Rendering {i+1}/{len(cuts)}", flush=True)
            run(cmd, work)
            segments.append(segment.name)
            elapsed = target
        (work / "concat.txt").write_text("".join(f"file '{s}'\n" for s in segments), encoding="ascii")
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt"]
        if plan.get("music"):
            music = source_path(root, plan["music"])
            cmd += ["-ss", str(plan.get("music_start", 0)), "-i", str(music), "-filter_complex",
                    f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
                    f"volume={float(plan.get('music_volume', 0.65))},apad,atrim=duration={elapsed/fps},"
                    f"afade=t=out:st={max(0,elapsed/fps-0.5)}:d=0.5[m];"
                    "[0:a][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0[a]",
                    "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k"]
        else:
            cmd += ["-c", "copy"]
        cmd += ["-t", str(elapsed/fps), "-movflags", "+faststart", str(output)]
        run(cmd, work)
    print("Saved", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media_dir", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    render(args.media_dir.resolve(), load_plan(args.plan), args.output.resolve(),
           args.preview, args.overwrite)


if __name__ == "__main__":
    main()
