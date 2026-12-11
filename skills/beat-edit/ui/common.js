// Shared helpers for the beat-edit review pages.
const api = {
  async json(path) { const r = await fetch(path, {cache: "no-store"}); return r.ok ? r.json() : null; },
  p(path) { return api.json("/p/" + path); },
  async save(file, data) {
    const r = await fetch("/api/save?file=" + encodeURIComponent(file), {method: "POST",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)});
    if (!r.ok) throw new Error(await r.text());
  },
  async approve(stage, value = true) {
    const a = (await api.p("approvals.json")) || {};
    a[stage] = value ? new Date().toISOString() : false;
    await api.save("approvals.json", a);
    return a;
  },
};
function fmt(t) { if (t == null || isNaN(t)) return "–"; const m = Math.floor(t / 60); return m + ":" + (t - m * 60).toFixed(2).padStart(5, "0"); }
function segs(cuts) { return [...cuts.segments].sort((a, b) => a.in - b.in); }
function cutDur(cuts) { return segs(cuts).reduce((s, g) => s + g.out - g.in, 0); }
function srcToCut(t, cuts) { let acc = 0; for (const s of segs(cuts)) { if (t >= s.in && t <= s.out) return acc + t - s.in; acc += s.out - s.in; } return null; }
function cutToSrc(c, cuts) { let acc = 0; for (const s of segs(cuts)) { const d = s.out - s.in; if (c <= acc + d) return s.in + (c - acc); acc += d; } const l = segs(cuts).at(-1); return l ? l.out : 0; }
function stepsNav(on) {
  const steps = [["roughcut", "2 rough cut"], ["storyboard", "3 storyboard"], ["edit", "4 edit"], ["sounds", "5 sounds"]];
  return `<nav class="steps">${steps.map(([k, l]) => `<a href="/ui/${k}.html" class="${k === on ? "on" : ""}">${l}</a>`).join("")}</nav>`;
}
function flash(el, text, bad) { el.textContent = text; el.style.color = bad ? "var(--bad)" : "var(--ok)"; clearTimeout(el._t); el._t = setTimeout(() => { el.style.color = ""; }, 2500); }
