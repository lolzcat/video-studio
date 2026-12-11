"""Shared helpers for beat-edit: paths, JSON IO, and the source -> cut time map.

Everything downstream of the rough cut is tied to WORD IDS from words.json, never to
seconds. Seconds are derived from cuts.json each time, so a trim in the rough-cut editor
moves every beat, still and sound that hangs off a word without anyone editing them.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("BEAT_EDIT_HOME") or Path.home() / "Movies" / "beat-edit")
VENV_PY = Path.home() / ".venvs" / "video" / "bin" / "python"
FILLERS = {"um", "uh", "erm", "er", "ah", "uhm", "umm", "hmm", "mm"}


def load(path, default=None):
    p = Path(path)
    if not p.exists():
        if default is not None:
            return default
        raise SystemExit(f"missing: {p}")
    return json.loads(p.read_text())


def save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(p)


def norm(word: str) -> str:
    return re.sub(r"[^a-z']", "", word.lower())


def is_filler(word: str) -> bool:
    return norm(word) in FILLERS


def run(cmd, **kw):
    """Run a command, raising with its stderr tail on failure."""
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-15:]
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(map(str, cmd))}\n" + "\n".join(tail))
    return r.stdout


def probe(path) -> dict:
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)])
    d = json.loads(out)
    st = d["streams"][0] if d.get("streams") else {}
    num, den = (st.get("r_frame_rate") or "30/1").split("/")
    return {"width": st.get("width"), "height": st.get("height"),
            "fps": float(num) / float(den or 1), "fps_str": st.get("r_frame_rate", "30/1"),
            "duration": float(d["format"]["duration"])}


def snap(t: float, fps: float) -> float:
    return round(round(t * fps) / fps, 6)


# ---------- time map ----------

def segments(cuts: dict) -> list[dict]:
    return sorted(cuts["segments"], key=lambda s: s["in"])


def cut_duration(cuts: dict) -> float:
    return round(sum(s["out"] - s["in"] for s in segments(cuts)), 6)


def src_to_cut(t: float, cuts: dict):
    """Source second -> cut second, or None if t falls in a removed span."""
    acc = 0.0
    for s in segments(cuts):
        if s["in"] <= t <= s["out"]:
            return round(acc + (t - s["in"]), 6)
        acc += s["out"] - s["in"]
    return None


def kept_words(words: list[dict], cuts: dict) -> list[dict]:
    """Words whose midpoint survives the cut, with cut-timeline start/end added."""
    out = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        c = src_to_cut(mid, cuts)
        if c is None:
            continue
        cs = src_to_cut(max(w["start"], _seg_of(mid, cuts)["in"]), cuts)
        ce = src_to_cut(min(w["end"], _seg_of(mid, cuts)["out"]), cuts)
        out.append({**w, "cut_start": cs, "cut_end": ce})
    return out


def _seg_of(t, cuts):
    for s in segments(cuts):
        if s["in"] <= t <= s["out"]:
            return s
    return None


def project_paths(project: Path) -> dict:
    p = Path(project)
    return {k: p / v for k, v in {
        "source": "source.mp4", "words": "words.json", "transcript": "transcript.txt",
        "cuts": "cuts.json", "cut": "cut.mp4", "beats": "beats.json",
        "ranges": "beat_ranges.json", "beats_dir": "beats", "renders": "renders",
        "storyboard": "storyboard", "edit": "edit.mp4", "edit_sound": "edit_sound.mp4",
        "notes": "notes.json", "sb_notes": "storyboard_notes.json",
        "approvals": "approvals.json", "sound_plan": "sound_plan.json", "meta": "project.json",
    }.items()}


def approved(project: Path, stage: str) -> bool:
    return bool(load(project_paths(project)["approvals"], {}).get(stage))


def require_tool(name: str):
    if not shutil.which(name):
        raise SystemExit(f"{name} not found on PATH")
