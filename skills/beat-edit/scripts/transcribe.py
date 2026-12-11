#!/usr/bin/env python3
"""Transcribe with faster-whisper, word timings on. Runs itself under ~/.venvs/video.

  transcribe.py <project> [--model small.en] [--media source.mp4] [--out words.json]

Writes words.json ([{id, text, start, end, prob}], source seconds) and transcript.txt
(one line per phrase: [start-end] (wFIRST-wLAST) text, with GAP and FILLER flags).
"""
import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from lib import VENV_PY, is_filler, project_paths, save  # noqa: E402

if Path(sys.executable).resolve() != VENV_PY.resolve() and VENV_PY.exists() \
        and not os.environ.get("BEAT_EDIT_NO_REEXEC"):
    os.execv(str(VENV_PY), [str(VENV_PY), __file__, *sys.argv[1:]])

# Whisper tidies speech by default and drops "um"; a disfluent prompt keeps them in,
# which the rough cut needs so it can cut them.
PROMPT = "Um, so, uh, I was like, you know, I mean, uh, let me, um, start again."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--model", default="small.en")
    ap.add_argument("--media")
    ap.add_argument("--out")
    ap.add_argument("--language", default="en")
    a = ap.parse_args()
    P = project_paths(Path(a.project))
    media = Path(a.media) if a.media else P["source"]
    out = Path(a.out) if a.out else P["words"]

    from faster_whisper import WhisperModel
    model = None
    for device, ct in (("auto", "int8"), ("cpu", "int8")):
        try:
            model = WhisperModel(a.model, device=device, compute_type=ct)
            break
        except Exception as e:  # noqa: BLE001
            print(f"model on {device} failed: {e}", file=sys.stderr)
    if model is None:
        raise SystemExit("could not load faster-whisper model")
    segs, info = model.transcribe(str(media), word_timestamps=True, language=a.language,
                                  initial_prompt=PROMPT, condition_on_previous_text=False)
    words, lines = [], []
    for s in segs:
        first = len(words)
        for w in s.words or []:
            words.append({"id": len(words), "text": w.word.strip(), "start": round(w.start, 3),
                          "end": round(w.end, 3), "prob": round(w.probability, 3)})
        if len(words) > first:
            lines.append((first, len(words) - 1))
    save(out, words)
    txt = []
    prev_end = 0.0
    for a_, b_ in lines:
        ws = words[a_:b_ + 1]
        gap = ws[0]["start"] - prev_end
        if gap > 0.6:
            txt.append(f"  -- GAP {gap:.2f}s --")
        flags = " FILLER" if any(is_filler(w["text"]) for w in ws) else ""
        low = [w["text"] for w in ws if w["prob"] < 0.5]
        if low:
            flags += f" LOWCONF[{', '.join(low)}]"
        txt.append(f"[{ws[0]['start']:.2f}-{ws[-1]['end']:.2f}] (w{a_}-w{b_}) "
                   f"{' '.join(w['text'] for w in ws)}{flags}")
        prev_end = ws[-1]["end"]
    (out.parent / ("transcript.txt" if out.name == "words.json" else out.stem + ".txt")).write_text("\n".join(txt) + "\n")
    print(f"{len(words)} words, {info.duration:.1f}s -> {out}")


if __name__ == "__main__":
    main()
