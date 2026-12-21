# Reel Toolkit

A local video-editing workflow for analyzing footage, planning cuts with an AI assistant, rendering with FFmpeg and optionally creating a DaVinci Resolve project. It supports landscape, portrait and custom aspect ratios.

## Requirements

- Python 3.10 or newer
- FFmpeg and ffprobe on PATH, with libx264 support
- NumPy for analysis and optional audio cleanup
- Optional Resolve scripting access for the Resolve handoff
- Optional FFmpeg `subtitles` filter for burned-in subtitles and `zscale` / `tonemap` for HDR-to-SDR conversion

Install FFmpeg using your system package manager. Create a virtual environment and install the Python dependency:

```sh
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux instead
# source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Workflow

1. Put original videos and optional music in a separate media folder. Keep only the intended inputs there.
2. Analyze them.

   ```sh
   python analyze.py MEDIA_DIR
   ```

   Results go to `MEDIA_DIR/_analysis/`. The report, JSON and contact sheets are intended for review. Contact times and beats are estimates. Inspect the footage and listen before committing to cuts.

3. Use the prompts in [PROMPTS.md](PROMPTS.md) with the report and sheets. Copy [examples/plan.json](examples/plan.json) to a local plan and replace the placeholder filenames and timings.
4. Render a preview, then the final export.

   ```sh
   python make_reel.py MEDIA_DIR local-plan.json --output output/preview.mp4 --preview
   python make_reel.py MEDIA_DIR local-plan.json --output output/final.mp4
   ```

   Existing outputs are protected unless you pass `--overwrite`. Source files are never overwritten.

5. Review on a phone and choose the upload settings for the destination. For Instagram, check its current Help Center guidance and enable the highest-quality upload setting when available. Transfer the original export without messaging-app compression.

## Plan settings

| Field | Meaning |
|---|---|
| `fps` | Integer output frame rate, default 30 |
| `aspect` | `auto`, or a ratio such as `16:9`, `9:16`, `1:1` |
| `long_edge` | Output long dimension in pixels, default 1920 |
| `framing` | `fit` preserves the entire frame with padding if needed; `fill` crops |
| `cuts` | Ordered objects with `file`, `start`, `duration` in seconds |
| `zoom`, `focus_x`, `focus_y` | Per-cut fill settings, zoom 1–1.1 and focus 0–1 |
| `music`, `music_start` | Optional audio filename and starting offset in seconds |
| `music_volume`, `clip_volume` | Linear gain for music and source audio |
| `subtitles` | Optional SRT filename relative to the media folder, burned into the render |
| `grade` | Global grade, optionally overridden by a cut's `grade` |

Grade values use exposure in stops (-3 to 3), contrast and saturation multipliers (neutral 1), warmth (-0.2 to 0.2), sharpen (0 to 0.3) and spatial denoise (0 to 2). Neutral settings are the default. The LUT assumes display-referred Rec.709. Tagged HDR is tone-mapped to SDR with FFmpeg. Check color management for log footage and untagged sources before using the look.

The renderer quantizes cumulative cuts to output frames. It uses hard cuts and fits mixed orientations by default. Auto selects the first source in the majority orientation, counting each distinct source once. A tie favors landscape. Explicit `fill` can crop substantially when aspect ratios differ.

## DaVinci Resolve

The optional [resolve_build.py](resolve_build.py) creates a new project using the Resolve scripting API, imports video and music, and attempts to apply the matching LUTs. It requires a running Resolve instance and working scripting access. External scripting availability depends on the Resolve edition and preferences. It never changes an existing project.

Set up the Resolve Python module following Blackmagic's installed scripting documentation. Choose an existing Resolve LUT directory and run:

```sh
python resolve_build.py --plan local-plan.json --media-dir MEDIA_DIR --lut-dir RESOLVE_LUT_DIR
```

For an in-app Python console, run the script with explicit paths using `runpy`:

```python
import runpy
runpy.run_path("/path/to/resolve_build.py", run_name="__main__", init_globals={
    "PLAN_PATH": "/path/to/local-plan.json",
    "MEDIA_DIR": "/path/to/media",
    "RESOLVE_LUT_DIR": "/path/to/resolve/lut",
})
```

Use absolute paths for the console. The script writes LUTs to a new subfolder of the specified LUT directory. Check the resulting timeline and LUT warnings. The handoff uses video-only source clips and optional music. Set source audio, levels, framing, denoise, sharpening and subtitles in Resolve as needed. Import SRT through Resolve's subtitle import UI. Resolve color management can affect LUT appearance. The integration is version dependent and needs verification in your installation.

## Optional audio cleanup

```sh
python -m pip install -r requirements-audio.txt
python clean_audio.py INPUT_VIDEO --wind 0.5
python clean_audio.py INPUT_VIDEO --keep-voice
python extract_audio.py INPUT_VIDEO_OR_FOLDER
```

Vocal separation uses Demucs and may download model weights on first use. It can alter ambience. Listen to the result. Wind processing is designed for short clips and can use substantial memory. Cleaned video is copied without re-encoding. Existing outputs are skipped.

## Quality comparison

```sh
python check_quality.py REFERENCE_VIDEO COMPARISON_VIDEO
```

Use aligned versions of the same edit. SSIM and optional VMAF are sensitive to timing and resizing. Edge strength can increase from noise or sharpening. A downloaded social-media copy may differ from the stream viewers receive.

## Tests

```sh
python -m unittest discover -s tests -v
```

The render test generates temporary synthetic footage when FFmpeg is available. Resolve integration requires manual verification with a running installation.

## Before publishing this repository

The included `.gitignore` excludes common media, outputs, environments and caches. Keep private footage, local plans and credentials outside the repository. Review `git status` before committing. Add your preferred license and attribution for any assets you choose to distribute.
