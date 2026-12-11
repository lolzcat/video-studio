#!/usr/bin/env python3
"""Steps 3-4 plumbing: beats tied to words -> per-beat HyperFrames projects.

  beats.py sync  <project>            resolve beat times from cuts.json, write beat_ranges.json,
                                      scaffold missing beats, refresh timings.js / assets / clip.mp4
  beats.py stills <project> [--only b03,b07] [--jobs 4]
                                      storyboard stills (no video render) + storyboard/manifest.json
  beats.py show  <project>            print the beat table

beats.json (Claude writes it from the transcript):
  {"beats": [{"id": "b01", "from_word": 0, "title": "Hook", "layout": "face|card|full|broll",
              "visual": "what is on screen and when", "on_screen_text": "..."}]}
A beat runs from its from_word to the next beat's from_word. Because beats hang off word
ids, trimming the rough cut moves them; nothing has to be re-typed. Beat 1 starts at 0 and
the last beat ends at the end of the cut, so beats always tile the whole video.
"""
import argparse
import json
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import math

from lib import (SKILL_DIR, cut_duration, kept_words, load, probe, project_paths, run,  # noqa: E402
                 save, snap)


def floor_snap(t, fps):
    """Beat edges round DOWN to a frame so a beat never starts after its first word."""
    return round(math.floor(t * fps + 1e-6) / fps, 6)


def resolve(project: Path) -> list[dict]:
    P = project_paths(project)
    words, cuts, spec = load(P["words"]), load(P["cuts"]), load(P["beats"])
    fps = probe(P["cut"])["fps"] if P["cut"].exists() else load(P["meta"])["source"]["fps"]
    kept = kept_words(words, cuts)
    beats = spec["beats"]
    ids = [b["id"] for b in beats]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate beat ids in beats.json")
    froms = [b["from_word"] for b in beats]
    if froms != sorted(froms):
        raise SystemExit("beats.json: from_word must increase beat to beat")
    total = snap(cut_duration(cuts), fps)
    rows = []
    for i, b in enumerate(beats):
        hi = beats[i + 1]["from_word"] if i + 1 < len(beats) else 10 ** 9
        ws = [w for w in kept if b["from_word"] <= w["id"] < hi]
        rows.append({**b, "_words": ws})
    live = [r for r in rows if r["_words"]]
    out = []
    for i, r in enumerate(live):
        start = 0.0 if i == 0 else floor_snap(r["_words"][0]["cut_start"], fps)
        end = total if i == len(live) - 1 else floor_snap(live[i + 1]["_words"][0]["cut_start"], fps)
        out.append({"id": r["id"], "title": r.get("title", ""), "layout": r.get("layout", ""),
                    "visual": r.get("visual", ""), "on_screen_text": r.get("on_screen_text", ""),
                    "start": start, "end": end, "duration": round(end - start, 6),
                    "frames": round((end - start) * fps), "fps": fps,
                    "words": [w["id"] for w in r["_words"]],
                    "text": " ".join(w["text"] for w in r["_words"]),
                    "w": {str(w["id"]): {"t": round(max(0.0, w["cut_start"] - start), 3),
                                         "end": round(w["cut_end"] - start, 3), "text": w["text"]}
                          for w in r["_words"]}})
    empty = [r["id"] for r in rows if not r["_words"]]
    if empty:
        print(f"note: beats with every word trimmed are skipped: {', '.join(empty)}")
    return out


def _sync_durations(html: str, dur: float) -> str:
    def fix(m):
        tag = m.group(0)
        return re.sub(r'data-duration="[^"]*"', f'data-duration="{dur:.6f}"', tag)
    return re.sub(r"<[^>]*\bdata-beat-dur\b[^>]*>", fix, html)


def sync(project: Path) -> list[dict]:
    P = project_paths(project)
    if not P["cut"].exists():
        raise SystemExit("no cut.mp4: run roughcut.py render first (a provisional cut is fine)")
    meta = load(P["meta"])
    tpl = SKILL_DIR / "templates" / meta.get("template", "default")
    canvas = load(P["beats"]).get("canvas") or [meta["source"]["width"], meta["source"]["height"]]
    ranges = resolve(project)
    save(P["ranges"], ranges)
    for r in ranges:
        d = P["beats_dir"] / r["id"]
        (d / "assets").mkdir(parents=True, exist_ok=True)
        idx = d / "index.html"
        if not idx.exists():
            html = (tpl / "beat.html").read_text()
            for k, val in {"{{ID}}": r["id"], "{{TITLE}}": r["title"], "{{W}}": str(canvas[0]),
                           "{{H}}": str(canvas[1]), "{{DUR}}": f"{r['duration']:.6f}"}.items():
                html = html.replace(k, val)
            idx.write_text(html)
        else:
            idx.write_text(_sync_durations(idx.read_text(), r["duration"]))
        if not (d / "hyperframes.json").exists():
            shutil.copy2(tpl / "hyperframes.json", d / "hyperframes.json")
        # shared look: project assets/ (style.css, gsap) + any beat-specific files stay put
        for f in (project / "assets").iterdir():
            if f.is_file():
                shutil.copy2(f, d / "assets" / f.name)
        (d / "timings.js").write_text("window.__B = " + json.dumps(
            {k: r[k] for k in ("id", "start", "end", "duration", "fps", "w")}) + ";\n")
        _clip(P["cut"], d, r)
    print(f"{len(ranges)} beats synced, cut {ranges[-1]['end'] if ranges else 0:.2f}s")
    return ranges


def _clip(cut: Path, d: Path, r: dict):
    """beats/<id>/clip.mp4 = this beat's slice of cut.mp4, exact frame count, no audio
    (audio comes from cut.mp4 when beats are joined, so it never seams)."""
    stamp = d / ".clip.json"
    want = {"start": r["start"], "frames": r["frames"], "cut_mtime": cut.stat().st_mtime}
    if (d / "clip.mp4").exists() and stamp.exists() and json.loads(stamp.read_text()) == want:
        return
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{r['start']:.6f}", "-i", str(cut),
         "-frames:v", str(r["frames"]), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-pix_fmt", "yuv420p", str(d / "clip.mp4")])
    stamp.write_text(json.dumps(want))


def stills(project: Path, only: set[str] | None, jobs: int):
    P = project_paths(project)
    ranges = load(P["ranges"])
    out_dir = P["storyboard"]
    out_dir.mkdir(exist_ok=True)

    def one(r):
        d = out_dir / r["id"]
        if d.exists():
            shutil.rmtree(d)
        dur = r["duration"]
        ts = sorted({round(min(dur - 0.05, 0.3), 2), round(dur * 0.5, 2), round(max(0.0, dur * 0.85), 2)})
        try:
            run(["hyperframes", "snapshot", str(P["beats_dir"] / r["id"]), "--at", ",".join(map(str, ts)),
                 "--no-end", "--keep", "-o", str(d)], timeout=240)
        except SystemExit as e:
            return r["id"], [], str(e).splitlines()[-1]
        pngs = sorted(d.glob("*.png"), key=lambda p: float(re.sub(r"[^0-9.]", "", p.stem.split("at-")[-1]) or 0))
        return r["id"], [str(p.relative_to(project)) for p in pngs], None

    todo = [r for r in ranges if not only or r["id"] in only]
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(one, todo))
    man_path = out_dir / "manifest.json"
    manifest = load(man_path, {}) if only else {}
    errors = []
    for bid, files, err in results:
        manifest[bid] = files
        if err:
            errors.append(f"{bid}: {err}")
    save(man_path, manifest)
    print(f"stills for {len(todo)} beats -> {out_dir}")
    for e in errors:
        print("FAILED", e)


def show(project: Path):
    for r in load(project_paths(project)["ranges"]):
        print(f"{r['id']:>5} {r['start']:7.2f}-{r['end']:7.2f} {r['layout']:<6} {r['title'][:28]:<28} {r['text'][:60]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("sync", "show"):
        sub.add_parser(n).add_argument("project")
    s = sub.add_parser("stills")
    s.add_argument("project")
    s.add_argument("--only", default="")
    s.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    proj = Path(a.project).expanduser().resolve()
    if a.cmd == "sync":
        sync(proj)
    elif a.cmd == "stills":
        stills(proj, set(filter(None, a.only.split(","))) or None, a.jobs)
    else:
        show(proj)
