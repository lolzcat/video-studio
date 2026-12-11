#!/usr/bin/env python3
"""Step 4 (edit): render each beat as its own clip, then join them.

  render_beats.py <project> [--only b03,b07] [--quality draft|looks|delivery] [--jobs 2] [--force]

Each beat renders to renders/<id>.mp4. A beat is re-rendered only when something it
depends on changed (its index.html, timings.js, assets, clip.mp4, quality), so a note on
beat 7 re-renders beat 7, not the video. Then:
  edit.mp4         every beat joined (video stream-copied) + cut.mp4's audio
  review/<id>.jpg  a 6-frame contact sheet of each beat rendered in this pass,
                   for the fresh reviewer agent (see SKILL.md step 4)
  review/pass.json which beats this pass rendered
"""
import argparse
import hashlib
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import load, probe, project_paths, run, save  # noqa: E402

SKIP = {".hash", ".clip.json"}


def beat_hash(d: Path, quality: str) -> str:
    h = hashlib.sha256(quality.encode())
    for f in sorted(p for p in d.rglob("*") if p.is_file() and p.name not in SKIP
                    and ".hyperframes" not in p.parts and "renders" not in p.parts):
        h.update(str(f.relative_to(d)).encode())
        st = f.stat()
        if f.suffix in {".html", ".js", ".css", ".json"}:
            h.update(f.read_bytes())
        else:
            h.update(f"{st.st_size}:{st.st_mtime_ns}".encode())
    return h.hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--only", default="")
    ap.add_argument("--quality", default="looks")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    project = Path(a.project).expanduser().resolve()
    P = project_paths(project)
    ranges = load(P["ranges"])
    only = set(filter(None, a.only.split(",")))
    P["renders"].mkdir(exist_ok=True)
    review = project / "review"
    review.mkdir(exist_ok=True)

    todo = []
    for r in ranges:
        d = P["beats_dir"] / r["id"]
        h = beat_hash(d, a.quality)
        out = P["renders"] / f"{r['id']}.mp4"
        stamp = d / ".hash"
        fresh = out.exists() and stamp.exists() and stamp.read_text().strip() == h
        if a.force or (only and r["id"] in only) or (not only and not fresh):
            todo.append((r, h))

    def render(item):
        r, h = item
        d = P["beats_dir"] / r["id"]
        out = P["renders"] / f"{r['id']}.mp4"
        run(["hyperframes", "lint", str(d)], timeout=120)
        run(["hyperframes", "render", str(d), "-o", str(out), "--quality", a.quality,
             "--fps", f"{r['fps']:.6f}".rstrip("0").rstrip("."), "--workers", "auto"], timeout=3600)
        got = round(probe(out)["duration"] * r["fps"])
        if abs(got - r["frames"]) > 1:
            raise SystemExit(f"{r['id']}: rendered {got} frames, expected {r['frames']}")
        (d / ".hash").write_text(h)
        # contact sheet for the reviewer
        n = 6
        step = max(r["duration"] / n, 1 / r["fps"])
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vf",
             f"fps=1/{step:.4f},scale=640:-2,tile=3x2:padding=6:color=0x111111", "-frames:v", "1",
             str(review / f"{r['id']}.jpg")])
        return r["id"]

    done = []
    if todo:
        print(f"rendering {len(todo)} of {len(ranges)} beats: {', '.join(r['id'] for r, _ in todo)}")
        with ThreadPoolExecutor(max_workers=a.jobs) as ex:
            done = list(ex.map(render, todo))
    else:
        print("every beat is up to date")
    save(review / "pass.json", {"rendered": done})

    # join: video from each beat (stream copy), audio from the approved cut
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        for r in ranges:
            fh.write(f"file '{P['renders'] / (r['id'] + '.mp4')}'\n")
    joined = project / ".edit_video.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", fh.name,
         "-an", "-c", "copy", str(joined)])
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(joined), "-i", str(P["cut"]),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
         "-shortest", "-movflags", "+faststart", str(P["edit"])])
    joined.unlink()
    e, c = probe(P["edit"])["duration"], probe(P["cut"])["duration"]
    print(f"edit.mp4 {e:.3f}s (cut {c:.3f}s, drift {abs(e - c) * 1000:.0f} ms)")
    if done:
        print("review sheets: " + ", ".join(f"review/{b}.jpg" for b in done))


if __name__ == "__main__":
    main()
