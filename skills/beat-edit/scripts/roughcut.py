#!/usr/bin/env python3
"""Step 2 (rough cut): auto-cut dead air and fillers, then render the approved cut.

  roughcut.py auto   <project> [--max-pause 0.35] [--pad-in 0.08] [--pad-out 0.12] [--drop 12-18,40]
  roughcut.py render <project> [--crf 14]
  roughcut.py status <project>

cuts.json = {"segments": [{"in", "out"}], "dropped": [word ids], "settings": {...}} in
source seconds. The browser editor (ui/roughcut.html) edits the same file. `render`
snaps every edge to the source frame grid first and writes the snapped values back, so
cut.mp4 and every time computed from cuts.json agree to the frame.
"""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (cut_duration, is_filler, kept_words, load, probe, project_paths, run,  # noqa: E402
                 save, segments, snap)


def parse_ids(spec: str) -> set[int]:
    ids = set()
    for part in filter(None, (spec or "").split(",")):
        if "-" in part:
            a, b = part.split("-")
            ids.update(range(int(a), int(b) + 1))
        else:
            ids.add(int(part))
    return ids


def auto_segments(words, duration, max_pause=0.35, pad_in=0.08, pad_out=0.12, drop=()):
    """Group kept words into segments. A new segment starts where the silence between
    two kept words exceeds max_pause, or where a removed word (filler / dropped id) sits
    between them. Pads never reach into a removed word or the next segment."""
    drop = set(drop)
    removed = lambda w: w["id"] in drop or is_filler(w["text"])  # noqa: E731
    keep = [w for w in words if not removed(w)]
    groups = []
    for w in keep:
        if groups:
            last = groups[-1][-1]
            between = words[last["id"] + 1:w["id"]]
            if w["start"] - last["end"] <= max_pause and not between:
                groups[-1].append(w)
                continue
        groups.append([w])
    segs = []
    for i, g in enumerate(groups):
        lo, hi = 0.0, duration
        if i > 0:
            prev = groups[i - 1][-1]
            between = words[prev["id"] + 1:g[0]["id"]]
            lo = between[-1]["end"] if between else (prev["end"] + g[0]["start"]) / 2
        if i < len(groups) - 1:
            nxt = groups[i + 1][0]
            between = words[g[-1]["id"] + 1:nxt["id"]]
            hi = between[0]["start"] if between else (g[-1]["end"] + nxt["start"]) / 2
        segs.append({"in": round(max(lo, g[0]["start"] - pad_in), 3),
                     "out": round(min(hi, g[-1]["end"] + pad_out), 3)})
    return segs


def cmd_auto(a):
    P = project_paths(Path(a.project))
    words = load(P["words"])
    dur = probe(P["source"])["duration"]
    drop = parse_ids(a.drop)
    segs = auto_segments(words, dur, a.max_pause, a.pad_in, a.pad_out, drop)
    fillers = [w["id"] for w in words if is_filler(w["text"])]
    save(P["cuts"], {"segments": segs, "dropped": sorted(drop | set(fillers)),
                     "settings": {"max_pause": a.max_pause, "pad_in": a.pad_in, "pad_out": a.pad_out}})
    cuts = load(P["cuts"])
    print(f"{len(segs)} segments, {dur:.1f}s -> {cut_duration(cuts):.1f}s "
          f"({len(fillers)} fillers, {len(drop)} dropped words)")


def cmd_render(a):
    P = project_paths(Path(a.project))
    info = probe(P["source"])
    fps = info["fps"]
    cuts = load(P["cuts"])
    words = load(P["words"], [])
    mids = [(w["start"] + w["end"]) / 2 for w in words]
    segs = []
    for s in segments(cuts):
        i, o = snap(s["in"], fps), snap(s["out"], fps)
        wordless = not any(i <= m <= o for m in mids)
        if o - i < 1 / fps or (wordless and o - i < 0.3):
            print(f"dropped a {o - i:.2f}s segment with no words at {i:.2f}s")
            continue
        segs.append({"in": i, "out": o})
    cuts["segments"] = segs
    save(P["cuts"], cuts)
    parts, labels = [], []
    for n, s in enumerate(segs):
        d = s["out"] - s["in"]
        f = min(0.01, d / 4)
        parts.append(f"[0:v]trim=start={s['in']}:end={s['out']},setpts=PTS-STARTPTS[v{n}];")
        parts.append(f"[0:a]atrim=start={s['in']}:end={s['out']},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={f},afade=t=out:st={d - f:.6f}:d={f}[a{n}];")
        labels.append(f"[v{n}][a{n}]")
    graph = "".join(parts) + "".join(labels) + f"concat=n={len(segs)}:v=1:a=1[v][a]"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        fh.write(graph)
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(P["source"]), "-/filter_complex", fh.name,
         "-map", "[v]", "-map", "[a]", "-r", info["fps_str"], "-c:v", "libx264", "-preset", "veryfast",
         "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
         "-movflags", "+faststart", str(P["cut"])])
    got = probe(P["cut"])["duration"]
    print(f"cut.mp4: {got:.3f}s (cuts.json says {cut_duration(cuts):.3f}s), {len(segs)} segments")


def cmd_status(a):
    P = project_paths(Path(a.project))
    cuts, words = load(P["cuts"]), load(P["words"])
    kept = kept_words(words, cuts)
    print(f"segments {len(cuts['segments'])}, cut {cut_duration(cuts):.2f}s, "
          f"words kept {len(kept)}/{len(words)}, approved: {load(P['approvals'], {}).get('roughcut', False)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    au = sub.add_parser("auto")
    au.add_argument("project")
    au.add_argument("--max-pause", type=float, default=0.35)
    au.add_argument("--pad-in", type=float, default=0.08)
    au.add_argument("--pad-out", type=float, default=0.12)
    au.add_argument("--drop", default="")
    r = sub.add_parser("render")
    r.add_argument("project")
    r.add_argument("--crf", type=int, default=14)
    s = sub.add_parser("status")
    s.add_argument("project")
    a = ap.parse_args()
    {"auto": cmd_auto, "render": cmd_render, "status": cmd_status}[a.cmd](a)
