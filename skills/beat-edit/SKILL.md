---
name: beat-edit
description: Staged video editor with approval gates. Raw footage → rough cut Andrew trims himself in a browser-pane editor → beat-by-beat storyboard of stills (built while he trims) → each beat rendered as its own HyperFrames clip so a note re-renders one beat → curated sound library + SFX → hardware-aware final render. Nothing renders until the stage before it is approved. Trigger on "beat edit", "/beat-edit", "staged edit", "edit this with the beat workflow", "rough cut then storyboard", or when Andrew asks for the Claude video editing workflow with a rough cut, storyboard and per-beat edit. Separate from /youtube-edit (the one-pass editor); do not mix the two.
argument-hint: "<raw video path> [creative direction]"
user-invocable: true
---

# Beat Edit

A six-stage editor where Andrew steers at the cheapest possible stage. Timing is locked
before graphics exist, graphics are approved as stills before frames are rendered, and
every beat is its own clip so a change re-renders only that beat.

**Gates are the point.** Never render beats before the rough cut AND the storyboard are
approved. Never add sound before the picture is approved. Approvals arrive as an
"approve" click on a page (written to `approvals.json`) or Andrew saying so in chat:
check `approvals.json` when he says he's done.

`SK` = this skill's folder (`~/.claude/skills/beat-edit`). Scripts are plain Python 3
(`python3 $SK/scripts/<x>.py`); `transcribe.py` re-runs itself under `~/.venvs/video`
(Python 3.12 + faster-whisper). Library = `~/Movies/beat-edit/` (`BEAT_EDIT_HOME`).

| Stage | Andrew does | Claude does | Page |
|---|---|---|---|
| 1 Setup | drops footage in `raw/`, gives direction + references | project, proxy, transcript | – |
| 2 Rough cut | trims, listens, approves | auto-cut dead air/fillers/retakes | `roughcut.html` |
| 3 Storyboard | notes per beat, approves | beats tied to words, stills (in parallel with 2) | `storyboard.html` |
| 4 Edit | scrubs, pins notes, approves picture | renders beats, fresh-agent frame check, re-renders noted beats | `edit.html` |
| 5 Sound | yes/no on sounds, listens | curated library, places SFX | `sounds.html`, `edit.html` |
| 6 Final | picks resolution | hardware check, encode, deliver to `final/` | – |

## Preflight (once per machine)
`hyperframes doctor`, `ffmpeg -version`, `~/.venvs/video/bin/python -c "import faster_whisper"`,
`~/.venvs/video/bin/earshot --version`. Missing → say what and how to install; don't improvise
around it.

## 1. Setup
```bash
python3 $SK/scripts/setup.py new <raw video> --slug <short-name> --template <name> --brief "<direction>"
python3 $SK/scripts/transcribe.py <project>          # words.json + transcript.txt (word ids!)
```
- `setup.py init` makes the library: `raw/ references/ broll/ final/ sounds/ projects/`.
  If Andrew says "my footage is in raw", look in `~/Movies/beat-edit/raw/`; references in
  `references/` (or URLs in the prompt: pull with `yt-dlp`, study with `/watch` or
  `/video-research`).
- Read the brief, any references, and `templates/<name>/template.md` (default `default`).
  If he names a template ("do it in template one"), that template's look is the spec.
- **Hooks:** if he recorded several hooks ("hook one… hook two…"), note each hook's word
  range now. Edit with hook 1; variants come after the final (see Variants).
- Look at 2–3 frames (`ffmpeg -ss T -frames:v 1`) to know the framing, face position and
  whether it's a split/screen recording.

## 2. Rough cut (timing only)
```bash
python3 $SK/scripts/roughcut.py auto <project> --max-pause 0.35 --drop <retake word ids>
python3 $SK/scripts/serve.py <project>        # background; prints its URL (port 8790, or the next free one)
```
- Read `transcript.txt`. `auto` removes fillers and silence over `--max-pause`; YOU add
  `--drop` for false starts, restarts and repeated takes (keep the last clean take). Ids
  are the `(wA-wB)` ranges in the transcript.
- Open `<server URL>/ui/roughcut.html` in the built-in browser pane (navigate)
  and tell Andrew: trim anything cut too tight, check lip sync, then click **Approve
  rough cut**. Pauses he speaks with on purpose are his call, not a bug.
- Lip sync: if audio came from a separate mic, check the clap (or a hard consonant) on
  both tracks before cutting and offset the audio; say what you found.
- Render a provisional cut so the storyboard has pictures:
  `python3 $SK/scripts/roughcut.py render <project>` — and **don't wait for approval;
  go straight to stage 3 in the same turn.**

## 3. Storyboard (in parallel, no video rendering)
1. Split the transcript into beats: one beat = one idea / one thing on screen, typically
   4–15 s (a 10-min video ≈ 40–55 beats). Write `beats.json`: `id`, `from_word` (the word
   the beat starts on), `title`, `layout` (`face|card|full|broll`), `visual` (what's on
   screen and on which word), `on_screen_text`. Beats hang off **word ids, never seconds**,
   so Andrew's trims can't break them.
2. `python3 $SK/scripts/beats.py sync <project>` → `beat_ranges.json` + one HyperFrames
   project per beat in `beats/<id>/` (template scaffold, `clip.mp4`, `timings.js`).
3. Write each beat's graphics in `beats/<id>/index.html` (load `/hyperframes:hyperframes`
   and `/hyperframes:hyperframes-animation` first). Rules:
   - Time everything with `W(<word id>)` / `WE(<id>)` from `timings.js`. Never type a time.
   - Shared look lives in the project's `assets/style.css` (copied from the template);
     beat-specific CSS stays in the beat.
   - Keep the face clear unless the layout is `full`/`broll`.
   - Many beats → split authoring across parallel subagents (≈8 beats each), each given
     the beat rows from `beat_ranges.json`, `template.md`, and the rules above.
4. `python3 $SK/scripts/beats.py stills <project>` → 3 stills per beat (start, middle,
   late) with HyperFrames snapshot. Look at a few yourself before showing him.
5. Point him at `<server URL>/ui/storyboard.html`. He notes beats ("b10 too
   dark", "b11 not full-screen face") and approves.
6. Notes → edit those beats → `beats.py stills <project> --only b10,b11`. Repeat.

When the rough cut gets approved after the storyboard was built: `roughcut.py render`
then `beats.py sync` (timings follow the words) and re-run stills only if a beat's
length changed a lot.

## 4. Edit (render beat by beat)
Only when `approvals.json` has `roughcut` and `storyboard`.
```bash
python3 $SK/scripts/roughcut.py render <project>     # if cuts.json changed since the last render
python3 $SK/scripts/beats.py sync <project>
python3 $SK/scripts/render_beats.py <project> --jobs <from final.py check> --quality looks
```
- Only beats whose files changed are rendered; `edit.mp4` = all beats joined + the cut's
  audio. Check the printed drift is under one frame.
- **Fresh-eyes check (never skip):** send a NEW `Agent` (general-purpose) the brief in
  [references/reviewer-brief.md](references/reviewer-brief.md) with the paths of
  `review/<id>.jpg` for every beat rendered this pass and their rows from
  `beat_ranges.json`. Give it nothing of your own opinion. Fix every real issue it finds,
  re-render just those beats, and check again (max 3 rounds).
- Open `<server URL>/ui/edit.html`. He scrubs, pins notes at exact seconds and
  clicks **Approve picture** — or prompts you in chat.
- "I left notes": read `notes.json` (`status: open`). Each note has `beat` and `beat_t`.
  Edit those beats only, `render_beats.py` (it skips the rest), fresh-eyes check the
  re-rendered beats, then set each note `status: applied` with a one-line `reply` (or
  `skipped` + why). Never delete his notes.
- A timing note ("cut that pause") is a rough-cut change: edit `cuts.json` (or ask him to
  in the rough-cut page), `roughcut.py render`, `beats.py sync`, `render_beats.py`.
- Vocabulary help: the HyperFrames catalog (hyperframes.heygen.com/catalog) names
  transitions, camera moves and effects; use those names when you describe options.

## 5. Sound
Only when `approvals.json` has `edit`.
1. Library first. If `sounds/library/` is thin: `python3 $SK/scripts/sounds.py starter`
   (earshot's film set + the youtube-edit SFX) and/or `sounds.py make "<words>" --name <n> --n 3`.
   Never generate one-off SFX straight into an edit.
2. He curates on `<server URL>/ui/sounds.html`: yes / no per sound. Then
   `python3 $SK/scripts/sounds.py apply`. Aim for a library of ~10–20 sounds he likes.
3. Write `sound_plan.json` from the approved beats: SFX land on the visual (`"at": "b07"`
   or `"b07+0.4"`), or on a word (`"w:212"`); whooshes lead by ~0.05 s (`offset`). Sparse:
   a sound must mark something that happens on screen. Optional music bed, ducked.
4. `python3 $SK/scripts/mix.py <project>` → `edit_sound.mp4`; he listens on the edit page
   (green ticks = SFX) and approves or notes. Sound notes → change `sound_plan.json`, re-mix
   (no re-render).

## 6. Final
```bash
python3 $SK/scripts/final.py check <project>          # hardware + recommendation; tell him what it found
python3 $SK/scripts/final.py render <project> --res keep|1080p|4k --codec h264|hevc
```
Ask which resolution only if he hasn't said. Beats are rendered at the source canvas; for a
true 4K deliverable from 1080p graphics, re-render beats at a 4K canvas rather than
upscaling (say so). Deliver: path in `final/`, duration raw → final, beats, notes applied,
SFX count, reviewer rounds, anything left open. Version files `_v1`, `_v2`; never overwrite.

## Templates (gets better every video)
After a video he's happy with, offer: "save this look as a template?" Then copy the
project's `assets/style.css` (+ any reusable beat snippets) to `$SK/templates/<name>/`,
write its `template.md` (palette, type, motion, layouts, density, and what he corrected
this time), and commit. Next time "use template <name>" starts from it; after the next
video, upgrade the same template with his new notes instead of starting another.

## Variants
- **Hooks:** for hook N, copy the project folder, swap the hook-1 word range for hook N in
  `cuts.json`, `roughcut.py render`, edit the hook beats' `from_word`, `beats.py sync`,
  `render_beats.py`. Body beats are unchanged, so they don't re-render.
- **Recolors:** a new template palette over the same edit is cheap here (CSS change → every
  beat re-renders, no re-authoring). Note it conflicts with the youtube-edit daily-mode rule
  "never three versions of one video; near-duplicates split reach": ask Andrew which rule
  wins before making recolor variants.

## Files (per project)
`source.mp4` (link) · `preview.mp4` (720p proxy for the pages) · `words.json` ·
`transcript.txt` · `cuts.json` · `cut.mp4` · `beats.json` · `beat_ranges.json` ·
`beats/<id>/` · `storyboard/` · `renders/<id>.mp4` · `review/` · `edit.mp4` ·
`notes.json` · `sound_plan.json` · `edit_sound.mp4` · `approvals.json`.
The pages save JSON through `serve.py` and keep every previous version in `.history/`.

## Changing the scripts
Run `cd ~/projects/video-studio/tests && python3 -m unittest discover .` before committing.
