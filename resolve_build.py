"""Build a new DaVinci Resolve project from a reel-toolkit plan.

Run with --help for external scripting. For in-app use, see README.md.
This integration requires Resolve's scripting API and is version dependent.
"""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reelkit import canvas, dimensions, grade_settings, load_plan, probe, source_path, video_stream, write_lut


def build(app, plan_path, media_dir, lut_dir, name=None):
    plan = load_plan(plan_path)
    root = Path(media_dir).resolve()
    cuts = plan["cuts"]
    if not cuts:
        raise ValueError("The plan needs at least one cut")
    paths = list(dict.fromkeys(source_path(root, c["file"]) for c in cuts))
    w, h = canvas(plan, [dimensions(video_stream(probe(p))) for p in paths])
    fps = int(plan.get("fps", 30))
    manager = app.GetProjectManager()
    existing = set(manager.GetProjectListInCurrentFolder())
    base = name or plan.get("name", "Reel toolkit project")
    title, suffix = base, 2
    while title in existing:
        title, suffix = f"{base} {suffix}", suffix + 1
    project = manager.CreateProject(title)
    if not project:
        raise RuntimeError("Could not create project")
    project.SetSetting("timelineFrameRate", str(fps))
    project.SetSetting("timelineResolutionWidth", str(w))
    project.SetSetting("timelineResolutionHeight", str(h))
    pool = project.GetMediaPool()
    timeline = pool.CreateEmptyTimeline(base)
    if not timeline:
        raise RuntimeError("Could not create timeline")
    project.SetCurrentTimeline(timeline)
    music = source_path(root, plan["music"]) if plan.get("music") else None
    imports = pool.ImportMedia([str(p) for p in paths + ([music] if music else [])])
    if not imports:
        raise RuntimeError("Media import failed")
    media = {Path(item.GetClipProperty("File Path")).resolve(): item for item in imports}
    # Use a unique subfolder so existing user LUTs are never overwritten.
    lut_root = Path(tempfile.mkdtemp(prefix="ReelToolkit_", dir=lut_dir)).resolve()
    warnings = []
    for i, cut in enumerate(cuts):
        path = source_path(root, cut["file"])
        item = media[path]
        source_fps = float(item.GetClipProperty("FPS"))
        first = round(float(cut["start"]) * source_fps)
        last = first + round(float(cut["duration"]) * source_fps) - 1
        added = pool.AppendToTimeline([{"mediaPoolItem": item, "startFrame": first,
                                        "endFrame": last, "mediaType": 1}])
        if not added:
            raise RuntimeError(f"Could not append {path.name}")
        lut = lut_root / f"shot_{i:04}.cube"
        write_lut(lut, grade_settings(plan, cut))
        project.RefreshLUTList()
        graph = added[0].GetNodeGraph()
        if not graph or not graph.SetLUT(1, str(lut)):
            warnings.append(f"Could not apply LUT for {path.name}. Apply {lut} manually.")
    if music:
        first = round(float(plan.get("music_start", 0)) * fps)
        length = round(sum(float(c["duration"]) for c in cuts) * fps)
        if not pool.AppendToTimeline([{"mediaPoolItem": media[music], "startFrame": first,
                                       "endFrame": first + length - 1, "mediaType": 2,
                                       "recordFrame": timeline.GetStartFrame()}]):
            warnings.append("Could not append music.")
    manager.SaveProject()
    print("Created project:", title)
    for warning in warnings:
        print("Warning:", warning)
    print("Check timing, framing, audio levels and optional subtitles in Resolve.")
    return project


def connect():
    try:
        return bmd.scriptapp("Resolve")
    except NameError:
        import DaVinciResolveScript as dvr
        return dvr.scriptapp("Resolve")


if __name__ == "__main__":
    if "PLAN_PATH" in globals():
        plan_path = PLAN_PATH
        media_dir = globals().get("MEDIA_DIR", str(Path(plan_path).parent))
        lut_dir = RESOLVE_LUT_DIR
        name = globals().get("PROJECT_NAME")
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--plan", required=True, type=Path)
        parser.add_argument("--media-dir", required=True, type=Path)
        parser.add_argument("--lut-dir", required=True, type=Path,
                            help="An existing Resolve LUT directory")
        parser.add_argument("--name")
        args = parser.parse_args()
        plan_path, media_dir, lut_dir, name = args.plan, args.media_dir, args.lut_dir, args.name
    app = connect()
    if not app:
        raise RuntimeError("Resolve scripting connection unavailable. See README.md.")
    if not Path(lut_dir).is_dir():
        raise ValueError("The Resolve LUT directory must already exist")
    build(app, plan_path, media_dir, lut_dir, name)
