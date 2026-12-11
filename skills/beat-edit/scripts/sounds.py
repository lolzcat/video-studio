#!/usr/bin/env python3
"""Step 5 (sound): a small curated sound library you approve one sound at a time.

  sounds.py starter                     fill sounds/candidates/ with earshot's film set + your youtube-edit SFX
  sounds.py make "<words>" --name N [--n 3]   earshot: N takes of a sound into candidates/
  sounds.py apply                       move yes -> sounds/library/, no -> sounds/rejected/ (from the review page)
  sounds.py list                        what is in the library

Only files in sounds/library/ are used in an edit. Review page: ui/sounds.html.
"""
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import HOME, SKILL_DIR, load, run, save  # noqa: E402

EARSHOT = Path.home() / ".venvs" / "video" / "bin" / "earshot"
S = HOME / "sounds"
AUDIO = {".wav", ".mp3", ".ogg", ".m4a", ".flac", ".aiff"}


def earshot(*args):
    if not EARSHOT.exists():
        raise SystemExit('earshot missing: uv pip install --python ~/.venvs/video/bin/python '
                         '"earshot @ git+https://github.com/Leonxlnx/earshot"')
    return run([str(EARSHOT), *args], timeout=900)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def starter():
    for d in ("candidates", "library", "rejected"):
        (S / d).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        print(earshot("make", "--set", "film", "--format", "wav", "-o", tmp).strip().splitlines()[-1])
        n = 0
        for f in Path(tmp).rglob("*"):
            if f.suffix in AUDIO and not (S / "library" / f"film-{f.name}").exists():
                shutil.move(str(f), S / "candidates" / f"film-{f.name}")
                n += 1
    yt = SKILL_DIR.parent / "youtube-edit" / "assets" / "sfx"
    for f in yt.glob("*") if yt.exists() else []:
        if f.suffix in AUDIO and not (S / "library" / f.name).exists():
            shutil.copy2(f, S / "candidates" / f.name)
            n += 1
    print(f"{n} candidates in {S / 'candidates'}: review them on the sounds page")


def make(want, name, n):
    (S / "candidates").mkdir(parents=True, exist_ok=True)
    out = S / "candidates" / f"{slug(name or want)}.wav"
    args = ["make", want, "-o", str(out)] + (["--n", str(n)] if n > 1 else [])
    print(earshot(*args).strip())


def apply():
    review = load(S / "review.json", {})
    moved = {"library": 0, "rejected": 0}
    for key, verdict in list(review.items()):
        in_lib = key.startswith("lib:")
        name = key[4:] if in_lib else key
        src = S / ("library" if in_lib else "candidates") / name
        if not src.exists() or verdict not in ("yes", "no"):
            continue
        dest = "library" if verdict == "yes" else "rejected"
        if in_lib and dest == "library":
            continue
        shutil.move(str(src), S / dest / name)
        moved[dest] += 1
        del review[key]
    save(S / "review.json", review)
    print(f"to library {moved['library']}, rejected {moved['rejected']}; library now {len(_ls('library'))} sounds")


def _ls(d):
    p = S / d
    return sorted(f.name for f in p.iterdir() if f.suffix in AUDIO) if p.exists() else []


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("starter")
    m = sub.add_parser("make")
    m.add_argument("want")
    m.add_argument("--name")
    m.add_argument("--n", type=int, default=1)
    sub.add_parser("apply")
    sub.add_parser("list")
    a = ap.parse_args()
    if a.cmd == "starter":
        starter()
    elif a.cmd == "make":
        make(a.want, a.name, a.n)
    elif a.cmd == "apply":
        apply()
    else:
        print("\n".join(_ls("library")) or "(library empty)")
