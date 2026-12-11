#!/usr/bin/env python3
"""Step 5 (sound): lay the planned sound effects (and an optional music bed) on the edit.

  mix.py <project>

sound_plan.json:
  {"sfx": [{"file": "whoosh-soft.wav", "at": "b03", "offset": -0.05, "gain_db": -8},
           {"file": "pop-soft-01.mp3", "at": "w:212", "gain_db": -10},
           {"file": "riser.wav", "at": 41.2}],
   "music": {"file": "bed.mp3", "gain_db": -24, "duck": true}}
`at`: a beat id ("b03", or "b03+0.4" seconds into it), a word ("w:212", when it is said
in the cut), or seconds. Files are names in sounds/library/ or absolute paths.
Writes edit_sound.mp4 (picture copied, new audio) and sfx_markers.json for the edit page.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import HOME, kept_words, load, probe, project_paths, run, save  # noqa: E402


def resolve_at(at, ranges, kept):
    if isinstance(at, (int, float)):
        return float(at)
    at = str(at)
    if at.startswith("w:"):
        wid = int(at[2:])
        w = next((w for w in kept if w["id"] == wid), None)
        if w is None:
            raise SystemExit(f"word {wid} is not in the cut (trimmed?)")
        return w["cut_start"]
    bid, _, plus = at.partition("+")
    r = next((r for r in ranges if r["id"] == bid), None)
    if r is None:
        raise SystemExit(f"no beat {bid}")
    return r["start"] + float(plus or 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    a = ap.parse_args()
    project = Path(a.project).expanduser().resolve()
    P = project_paths(project)
    plan, ranges = load(P["sound_plan"]), load(P["ranges"])
    kept = kept_words(load(P["words"]), load(P["cuts"]))
    dur = probe(P["edit"])["duration"]
    inputs, chains, mix_in, markers = ["-i", str(P["edit"])], [], ["[0:a]"], []
    lib = HOME / "sounds" / "library"
    for i, s in enumerate(plan.get("sfx", []), start=1):
        f = Path(s["file"]) if Path(s["file"]).is_absolute() else lib / s["file"]
        if not f.exists():
            raise SystemExit(f"sound not in the library: {f}")
        t = max(0.0, resolve_at(s["at"], ranges, kept) + float(s.get("offset", 0)))
        if t >= dur:
            print(f"skip {s['file']}: at {t:.2f}s is past the end")
            continue
        ms = int(round(t * 1000))
        inputs += ["-i", str(f)]
        chains.append(f"[{len(inputs) // 2 - 1}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                      f"volume={float(s.get('gain_db', -8))}dB,adelay={ms}|{ms}[s{i}]")
        mix_in.append(f"[s{i}]")
        markers.append({"t": round(t, 3), "file": s["file"], "at": s["at"]})
    music = plan.get("music")
    voice = "[0:a]"
    if music:
        f = Path(music["file"]) if Path(music["file"]).is_absolute() else lib / music["file"]
        inputs += ["-stream_loop", "-1", "-i", str(f)]
        k = len([x for x in inputs if x == "-i"]) - 1
        chains.append(f"[{k}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                      f"volume={float(music.get('gain_db', -24))}dB,atrim=0:{dur:.3f}[mraw]")
        if music.get("duck", True):
            chains.append("[0:a]asplit=2[vo][sc]")
            chains.append("[mraw][sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[m]")
            voice = "[vo]"
        else:
            chains.append("[mraw]anull[m]")
        mix_in.append("[m]")
    mix_in[0] = voice
    graph = ";".join(chains + [f"{''.join(mix_in)}amix=inputs={len(mix_in)}:duration=first:normalize=0,"
                               f"alimiter=limit=0.89[out]"])
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "0:v",
         "-map", "[out]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
         str(P["edit_sound"])])
    save(project / "sfx_markers.json", markers)
    print(f"edit_sound.mp4: {len(markers)} sfx{', music bed' if music else ''}")


if __name__ == "__main__":
    main()
