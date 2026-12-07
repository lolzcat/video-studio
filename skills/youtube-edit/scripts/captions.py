#!/usr/bin/env python3
"""Burned-in captions: chunk words_cut.json into short caption groups for the composition.

Usage: captions.py <workdir> [--max-words 4] [--max-s 2.2] [--gap 0.45]

Reads <workdir>/words_cut.json (ASR of the cut) and the optional "captions" block of
<workdir>/overlays.json:
  "captions": {
    "y": 1310,                       # centre line of the caption band (px); default 68% of height
    "fixes": {"revers": "roofers", "Reune": "Reoon"},   # ASR spelling fixes (case-insensitive)
    "emphasis": ["Lumrid", "free"],  # words shown in the accent colour (numbers always are)
    "max_words": 4,
    "glue": ["US", "ripped"],        # never end a caption on these here ("US / Open")
    "max_merge": 4,                  # short groups merge up to this many words (default max_words+3)
    "max_chars": 22,                 # one line only: break/merge by characters (76px Inter ≈ 22)
    "plain": true,                   # no accent words at all
    "phrase_fixes": {"times our money": "tons of money"},  # verified wording for a run of ASR words
    "style": "bold"                  # bold word captions: 1-3 heavy uppercase words, each pops in
  }                                  # as spoken (defaults max_words 3, max_chars 16, gap 0.35)
Writes:
  <workdir>/public/captions.js   window.__CAPS = [{in, out, words: [{t, em}]}]   (composition reads it)
  <workdir>/captions.srt         the same captions as a subtitle file for platform upload
Grouping (after HyperFrames' caption-grouping rules, tightened for short-form): new group at a
pause >= --gap, at . ? !, at a comma followed by a pause, or when a group hits --max-words
words or --max-s seconds. One group on screen at a time; filler (um/uh) is dropped.
"""
import json, os, re, sys

FILLER = {"um", "uh", "erm", "uhh", "umm", "hmm"}
# A caption shouldn't end on a word that leans on the next one ("The problem with these / lists").
WEAK = {"the", "a", "an", "to", "of", "with", "for", "in", "on", "at", "and", "or", "but", "so", "is",
        "are", "was", "that", "these", "those", "this", "our", "my", "your", "we", "i", "i'm", "we're",
        "gonna", "be", "if", "as", "from", "about", "really", "very", "some", "use"}


def arg(name, default):
    return type(default)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def tidy(word, fixes):
    core = re.sub(r"^[^\w$]+|[^\w%]+$", "", word)
    tail = word[len(word.rstrip(".,!?;:")):]
    fixed = fixes.get(core.lower())
    if fixed:   # a fix that brings its own punctuation replaces the tail ("portfolio" -> "portfolio.")
        word = fixed if fixed[-1:] in ".,!?;:" else fixed + tail
    m = re.fullmatch(r"(\$?)(\d{4,})([.,!?]?)", word)
    if m:  # 1100 -> 1,100
        word = f"{m[1]}{int(m[2]):,}{m[3]}"
    return word


def phrase_fix(words, fixes):
    """"phrase_fixes": {"times our money": "tons of money"} — replace a run of ASR words with the
    verified wording (spread over the same time span). Survives every re-cut, unlike hand edits."""
    norm = lambda t: re.sub(r"[^\w']", "", t).lower()
    for bad, good in fixes.items():
        pat, rep_words = [norm(x) for x in bad.split()], good.split()
        i = 0
        while i + len(pat) <= len(words):
            if [norm(w["text"]) for w in words[i:i + len(pat)]] == pat:
                old = words[i:i + len(pat)]
                if len(rep_words) < len(old):
                    # fewer words: they keep the timing of the LAST spoken words ("So Alex" -> "Alex"
                    # lands on "Alex", not on the dropped "So", which may sit on the previous shot)
                    new = [{**w, "text": t} for w, t in zip(old[len(old) - len(rep_words):], rep_words)]
                else:
                    a, b = old[0]["start"], old[-1]["end"]
                    step = (b - a) / len(rep_words)
                    new = [{**old[0], "text": t, "start": round(a + k * step, 3), "end": round(a + (k + 1) * step, 3)}
                           for k, t in enumerate(rep_words)]
                words[i:i + len(pat)] = new
                i += len(new)
            else:
                i += 1
    return words


def cut_times(workdir):
    """Jump-cut times on the cut timeline, from edl_tight.json (written by cut.py)."""
    p = os.path.join(workdir, "edl_tight.json")
    if not os.path.exists(p):
        return []
    edl = json.load(open(p))
    speed = 1.0
    src = os.path.join(workdir, "edl.json")
    if os.path.exists(src):
        speed = float(json.load(open(src)).get("speed", 1.0))
    out, t = [], 0.0
    segs = edl["segments"]
    for i, s in enumerate(segs[:-1]):
        t += s["out"] - s["in"]
        if segs[i + 1].get("join") == "soft":
            t -= 0.1
        out.append(t / speed)
    return out


def srt_time(t):
    h, rem = divmod(max(0.0, t), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"


def main():
    workdir = sys.argv[1]
    words = json.load(open(os.path.join(workdir, "words_cut.json")))
    ov_path = os.path.join(workdir, "overlays.json")
    cfg = (json.load(open(ov_path)).get("captions", {}) if os.path.exists(ov_path) else {})
    fixes = {k.lower(): v for k, v in cfg.get("fixes", {}).items()}
    emph = {re.sub(r"[^\w$%']", "", e).lower() for e in cfg.get("emphasis", [])}
    style = cfg.get("style", "default")
    bold = style == "bold"   # short punchy groups; caps-layer.js pops each word on its own start time
    max_w = arg("--max-words", int(cfg.get("max_words", 3 if bold else 4)))
    max_s, gap = arg("--max-s", 1.5 if bold else 2.2), arg("--gap", 0.35 if bold else 0.45)
    # "glue": words that must stay with the next one for this video ("US" Open, "ripped" jeans)
    weak = WEAK | {g.lower() for g in cfg.get("glue", [])}
    # a too-short group merges into a neighbour up to this many words (default allows a 2-line
    # caption; set it to max_words to keep every caption on one line)
    max_merge = int(cfg.get("max_merge", max_w if bold else max_w + 3))
    # "max_chars": keep every caption on one line — break a group before it would pass this many
    # characters, and never merge past it (~22 for 76px Inter across 940px)
    max_chars = cfg.get("max_chars", 15 if bold else None)   # bold 900 @100px ~ 60px/char; 940px room
    # "plain": no accent words at all (K2: a headline card owns the accent colour)
    plain = bool(cfg.get("plain", False))

    def chars(g):
        return len(" ".join(tidy(x["text"], fixes) for x in g))

    def fits(g):
        return max_chars is None or chars(g) <= int(max_chars)

    words = [w for w in words if re.sub(r"\W", "", w["text"]).lower() not in FILLER]
    words = phrase_fix(words, cfg.get("phrase_fixes", {}))
    groups, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        pause = (nxt["start"] - w["end"]) if nxt else 99
        end_sent = tidy(w["text"], fixes)[-1:] in ".?!"   # a fix can add the full stop
        comma_pause = w["text"].endswith(",") and pause >= 0.25
        long = len(cur) >= max_w or (w["end"] - cur[0]["start"]) >= max_s \
            or (nxt is not None and not fits(cur + [nxt]))
        if not nxt or pause >= gap or end_sent or comma_pause:
            groups.append(cur)
            cur = []
        elif long:
            carry = []  # forced break: don't strand weak words at the end of the line
            while len(cur) > 2 and re.sub(r"[^\w']", "", tidy(cur[-1]["text"], fixes)).lower() in weak:
                carry.insert(0, cur.pop())
            groups.append(cur)
            cur = carry
    # Nothing may flash by: a group under 0.5s merges into its neighbour (next first, so the
    # phrase reads forward, up to max_w + 3 words = two lines), else into the previous one.
    def dur(g):
        return g[-1]["end"] - g[0]["start"]

    merged = list(groups)
    changed = True
    while changed:
        changed = False
        for i, g in enumerate(merged):
            if dur(g) >= 0.5 or len(merged) == 1:
                continue
            nxt = merged[i + 1] if i + 1 < len(merged) else None
            prv = merged[i - 1] if i > 0 else None
            if nxt and len(g) + len(nxt) <= max_merge and fits(g + nxt) and nxt[0]["start"] - g[-1]["end"] < gap \
                    and g[-1]["text"][-1:] not in ".?!":
                merged[i:i + 2] = [g + nxt]
            elif prv and len(prv) + len(g) <= max_merge - 1 and fits(prv + g) and g[0]["start"] - prv[-1]["end"] < gap:
                merged[i - 1:i + 1] = [prv + g]
            else:
                continue
            changed = True
            break

    if bold:
        # Regroup each phrase (a run of words between sentence ends / pauses) by the split that reads
        # best: 1-3 words a group, groups end on content words ("how in / six months" is worse than
        # "how in six / months" is worse than "in six months"), no flashes, one line wide.
        isweak = lambda w: re.sub(r"[^\w']", "", tidy(w["text"], fixes)).lower() in weak
        flat = [w for g in merged for w in g]
        runs, cur = [], []
        for k, w in enumerate(flat):
            cur.append(w)
            nxt = flat[k + 1] if k + 1 < len(flat) else None
            if nxt is None or tidy(w["text"], fixes)[-1:] in ".?!" or nxt["start"] - w["end"] >= gap \
                    or (w["text"].endswith(",") and nxt["start"] - w["end"] >= 0.25):
                runs.append(cur)
                cur = []

        def cost(g, last, until):
            c = 0.0
            if not last and isweak(g[-1]):
                c += 10
            if isweak(g[0]) and len(g) == 1:
                c += 6                       # a lone small word
            d = until - g[0]["start"]          # how long it stays up: until the next group appears
            if d < 0.35:
                c += 30                      # a flash nobody can read
            elif d < 0.5:
                c += 4
            if len(g) == 1 and not last:
                c += 3
            if chars(g) > (max_chars or 99) + 1:
                c += 100                     # wider than one line at full size: it would shrink to fit
            if len(g) > 1 and all(isweak(w) for w in g):
                c += 12                      # "of a": small words leaning on nothing
            c += abs(len(g) - 2) * 0.5       # prefer 2-3 words over 1
            if len(g) > max_w:
                c += 6                       # a 4th word only when it saves a flash
            return c

        merged = []
        for r in runs:
            n = len(r)
            best = [0.0] + [float("inf")] * n
            back = [0] * (n + 1)
            for j in range(1, n + 1):
                for k in range(max(0, j - max_w - 1), j):   # max_w + 1 allowed at a cost, never wider than one line
                    until = r[j]["start"] if j < n else r[-1]["end"] + 0.35
                    v = best[k] + cost(r[k:j], j == n, until)
                    if v < best[j]:
                        best[j], back[j] = v, k
            parts, j = [], n
            while j > 0:
                parts.append(r[back[j]:j])
                j = back[j]
            merged.extend(reversed(parts))

    caps = []
    for k, g in enumerate(merged):
        t_in = max(0.0, g[0]["start"] - 0.06)
        nxt_in = merged[k + 1][0]["start"] - 0.06 if k + 1 < len(merged) else g[-1]["end"] + 0.5
        t_out = g[-1]["end"] + 0.35
        if t_out >= nxt_in - 0.25:  # short gap: hold until the next group (a 1-frame blank reads as flicker)
            t_out = nxt_in
        ws = []
        for w in g:
            t = tidy(w["text"], fixes)
            bare = re.sub(r"[^\w$%']", "", t).lower()
            ws.append({"t": t, "em": not plain and (bool(re.search(r"\d", t)) or bare in emph), "s": round(w["start"], 3)})
        # A cut that starts mid-sentence ("[Regarding the] dress code…") still opens a sentence on screen.
        if ws and (not caps or re.search(r"[.?!]$", caps[-1]["words"][-1]["t"])):
            ws[0]["t"] = ws[0]["t"][:1].upper() + ws[0]["t"][1:]
        caps.append({"in": round(t_in, 3), "out": round(min(max(t_out, t_in + 0.3), nxt_in), 3), "words": ws})

    # A caption never crosses a cut it doesn't belong to. ASR word times run 0.1-0.2s off around
    # joins, so a group could appear on the outgoing shot before its word is spoken (mouth closed),
    # or hang over the incoming one (reviewer, six-months v1).
    for c_t in cut_times(workdir):
        for k, c in enumerate(caps):
            if not c["words"]:
                continue   # emptied by an earlier cut (its one word joined the caption before it)
            first, last = c["words"][0], c["words"][-1]
            if c["in"] < c_t <= first["s"] + 0.15:
                if k > 0 and re.search(r"[.?!]$", first["t"]) and len(caps[k - 1]["words"]) < 4:
                    # a sentence's last word, timed onto the cut: it was said BEFORE the cut, so it
                    # joins the caption before it and both end on the cut ("actually did / that?")
                    for w in c["words"][:1]:
                        w["s"] = round(min(w["s"], c_t - 0.12), 3)
                    caps[k - 1]["words"] += c["words"][:1]
                    caps[k - 1]["out"] = round(c_t, 3)
                    c["words"] = c["words"][1:]
                    if not c["words"]:
                        c["out"] = c["in"]
                        continue
                    first = c["words"][0]
                c["in"] = round(c_t, 3)                   # its first word is after the cut
                first["s"] = max(first["s"], round(c_t, 3))
            elif c["in"] < c_t < c["out"] and last["s"] < c_t - 0.05 and c["out"] - c_t < 0.45:
                c["out"] = round(c_t, 3)                  # its last word is before the cut
    caps = [c for c in caps if c["words"] and c["out"] - c["in"] > 0.05]

    cut = os.path.join(workdir, "cut.mp4")  # no cue may outlast the video (last one gets +0.5s)
    if os.path.exists(cut) and caps:
        import subprocess
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                    "csv=p=0", cut], capture_output=True, text=True).stdout.strip() or 0)
        if dur:
            for c in caps:
                c["out"] = round(min(c["out"], dur - 0.05), 3)

    pub = os.path.join(workdir, "public")
    os.makedirs(pub, exist_ok=True)
    with open(os.path.join(pub, "captions.js"), "w") as f:
        f.write("window.__CAPS = " + json.dumps(caps, ensure_ascii=False) + ";\n")
        f.write(f"window.__CAPS_Y = {int(cfg.get('y', 0)) or 'null'};\n")
        f.write(f"window.__CAPS_STYLE = {json.dumps(style)};\n")
    with open(os.path.join(workdir, "captions.srt"), "w") as f:
        for n, c in enumerate(caps, 1):
            f.write(f"{n}\n{srt_time(c['in'])} --> {srt_time(c['out'])}\n{' '.join(w['t'] for w in c['words'])}\n\n")
    print(f"{len(caps)} caption groups from {len(words)} words -> {pub}/captions.js, {workdir}/captions.srt")
    for c in caps:
        print(f"  {c['in']:6.2f}-{c['out']:6.2f}  " + " ".join(("*" + w["t"] + "*") if w["em"] else w["t"] for w in c["words"]))


if __name__ == "__main__":
    main()
