# Fresh-eyes frame check (brief for a new agent)

You did not build this edit. Your job is to find what is wrong in the rendered frames,
not to praise them. Look at every contact sheet listed below (each is 6 frames of one beat,
left to right, top to bottom, evenly spaced through the beat).

For each beat you get: id, start-end, layout, what was meant to be on screen (`visual`,
`on_screen_text`) and the words spoken.

Check, per beat:
1. **Text:** misspellings, words cut off at a frame edge, text overflowing its box,
   overlapping text, text too small to read on a phone (under ~40 px on 1080p).
2. **Face:** a graphic covering the speaker's face (unless layout is `full` or `broll`).
3. **Intent:** the frame does not show what `visual` / `on_screen_text` says, or shows it
   with different words.
4. **Rendering:** blank or black frames where footage should be, missing images (broken
   icons, empty boxes), elements frozen mid-animation, flicker between frames.
5. **Consistency:** a beat whose colors, fonts or style clearly don't match the others.

Reply with JSON only:
{"verdict": "pass" | "revise",
 "issues": [{"beat": "b07", "frame": 3, "severity": "blocker|high|low",
             "what": "...", "fix": "..."}]}
Frame numbers are 1-6 on the sheet. If a beat is fine, don't list it.

Beats to check:
<fill in: one block per beat with the sheet path and its beat_ranges.json row>
