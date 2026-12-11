#!/usr/bin/env python3
"""Step 1 (setup): the library folders and a project per video.

  setup.py init                                   create the library under ~/Movies/beat-edit
  setup.py new <raw video> [--slug S] [--template default] [--brief "..."]

Library (BEAT_EDIT_HOME, default ~/Movies/beat-edit):
  raw/ references/ broll/ final/ sounds/{candidates,library,rejected}/ projects/
"""
import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import HOME, SKILL_DIR, probe, project_paths, run, save  # noqa: E402

FOLDERS = ["raw", "references", "broll", "final", "projects",
           "sounds/candidates", "sounds/library", "sounds/rejected"]


def init():
    for f in FOLDERS:
        (HOME / f).mkdir(parents=True, exist_ok=True)
    readme = HOME / "README.md"
    if not readme.exists():
        readme.write_text(
            "# beat-edit library\n\n"
            "- `raw/` raw footage to edit\n- `references/` reference videos for style\n"
            "- `broll/` your own B-roll\n- `final/` finished videos\n"
            "- `sounds/library/` approved sound effects (only these get used)\n"
            "- `sounds/candidates/` sounds waiting for your yes/no\n"
            "- `projects/` one working folder per video (safe to delete after delivery)\n")
    print(HOME)


def new(raw: str, slug: str | None, template: str, brief: str):
    init()
    src = Path(raw).expanduser().resolve()
    if not src.exists():
        raise SystemExit(f"no such file: {src}")
    if not (SKILL_DIR / "templates" / template).exists():
        raise SystemExit(f"no template '{template}' in {SKILL_DIR / 'templates'}")
    slug = slug or re.sub(r"[^a-z0-9]+", "-", src.stem.lower()).strip("-")[:40]
    proj = HOME / "projects" / f"{dt.date.today():%Y-%m-%d}-{slug}"
    proj.mkdir(parents=True, exist_ok=True)
    P = project_paths(proj)
    if P["source"].is_symlink() or P["source"].exists():
        P["source"].unlink()
    P["source"].symlink_to(src)
    info = probe(src)
    # 720p H.264 proxy: the browser editors scrub this; same timeline as the source.
    proxy = proj / "preview.mp4"
    if not proxy.exists():
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", "scale=-2:720",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-g", "15",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(proxy)])
    assets = proj / "assets"
    assets.mkdir(exist_ok=True)
    for f in (SKILL_DIR / "templates" / template).iterdir():
        if f.suffix in {".css", ".js"}:
            shutil.copy2(f, assets / f.name)
    save(P["meta"], {"slug": slug, "raw": str(src), "template": template, "brief": brief,
                     "created": dt.datetime.now().isoformat(timespec="seconds"), "source": info})
    print(proj)
    print(f"source: {info['width']}x{info['height']} @ {info['fps']:.3f} fps, {info['duration']:.1f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    n = sub.add_parser("new")
    n.add_argument("raw")
    n.add_argument("--slug")
    n.add_argument("--template", default="default")
    n.add_argument("--brief", default="")
    a = ap.parse_args()
    init() if a.cmd == "init" else new(a.raw, a.slug, a.template, a.brief)
