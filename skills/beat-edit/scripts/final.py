#!/usr/bin/env python3
"""Step 6 (final): check this machine, then make the deliverable.

  final.py check  <project>                     hardware + recommended settings (run this first)
  final.py render <project> [--res keep|1080p|4k] [--codec h264|hevc] [--encoder auto|videotoolbox|x264]
                            [--lufs -14] [--version N]

render: takes edit_sound.mp4 (or edit.mp4), normalises loudness in two passes (default
-14 LUFS, true peak -1.5 dB (headroom so it measures under -1)), encodes, and writes <library>/final/<slug>_vN.mp4.
"""
import argparse
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import HOME, load, probe, project_paths, run  # noqa: E402


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def hardware():
    hw = {"os": platform.platform(), "arch": platform.machine(),
          "chip": sh(["sysctl", "-n", "machdep.cpu.brand_string"]),
          "cores": int(sh(["sysctl", "-n", "hw.ncpu"]) or 0),
          "perf_cores": int(sh(["sysctl", "-n", "hw.perflevel0.physicalcpu"]) or 0),
          "ram_gb": round(int(sh(["sysctl", "-n", "hw.memsize"]) or 0) / 2 ** 30)}
    gpu = sh(["system_profiler", "SPDisplaysDataType"])
    m = re.search(r"Total Number of Cores:\s*(\d+)", gpu)
    hw["gpu_cores"] = int(m.group(1)) if m else None
    enc = sh(["ffmpeg", "-hide_banner", "-encoders"])
    hw["videotoolbox"] = [e for e in ("h264_videotoolbox", "hevc_videotoolbox") if e in enc]
    return hw


def recommend(hw, edit):
    apple = hw["arch"] == "arm64" and "Apple" in hw["chip"]
    rec = {"encoder": "videotoolbox" if apple and hw["videotoolbox"] else "x264",
           "beat_jobs": max(1, min(4, hw["perf_cores"] // 3 or 1, hw["ram_gb"] // 8 or 1))}
    rec["why"] = []
    if rec["encoder"] == "videotoolbox":
        rec["why"].append("Apple Silicon media engine: hardware H.264/HEVC encode, many times faster than x264 "
                          "on the CPU; use a high bitrate so quality holds (set below).")
    else:
        rec["why"].append("no hardware encoder found: x264 on the CPU, preset medium.")
    rec["why"].append(f"render beats {rec['beat_jobs']} at a time (render_beats.py --jobs {rec['beat_jobs']}); "
                      "each HyperFrames worker is a Chrome process.")
    if edit and edit.get("height", 0) >= 2160:
        rec["why"].append("4K edit: prefer HEVC for upload size; YouTube accepts both.")
    return rec


def bitrate(h, codec):
    base = {2160: 45, 1440: 24, 1080: 14, 720: 8}.get(min((2160, 1440, 1080, 720), key=lambda x: abs(x - h)), 14)
    return f"{int(base * (0.65 if codec == 'hevc' else 1))}M"


def cmd_check(a):
    P = project_paths(Path(a.project))
    hw = hardware()
    edit = probe(P["edit_sound"] if P["edit_sound"].exists() else P["edit"]) if P["edit"].exists() else None
    src = load(P["meta"])["source"]
    rec = recommend(hw, edit)
    print(json.dumps({"hardware": hw, "source": src, "edit": edit, "recommendation": rec}, indent=2))


def cmd_render(a):
    project = Path(a.project).expanduser().resolve()
    P = project_paths(project)
    inp = P["edit_sound"] if P["edit_sound"].exists() else P["edit"]
    info = probe(inp)
    hw = hardware()
    enc = recommend(hw, info)["encoder"] if a.encoder == "auto" else a.encoder
    h = {"keep": info["height"], "1080p": 1080, "4k": 2160}[a.res]
    if h > info["height"]:
        print(f"warning: {info['height']}p edit scaled up to {h}p; sharper to render the beats at {h}p instead")
    vf = [] if h == info["height"] else [f"scale=-2:{h}:flags=lanczos"]
    # pass 1: measure loudness
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(inp), "-vn", "-af",
                          f"loudnorm=I={a.lufs}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = json.loads(out[out.rindex("{"):out.rindex("}") + 1])
    ln = (f"loudnorm=I={a.lufs}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    if enc == "videotoolbox":
        v = ["-c:v", f"{a.codec}_videotoolbox", "-b:v", bitrate(h, a.codec), "-allow_sw", "1"]
    else:
        v = ["-c:v", "libx265" if a.codec == "hevc" else "libx264", "-preset", "medium", "-crf", "18"]
    if a.codec == "hevc":
        v += ["-tag:v", "hvc1"]
    slug = load(P["meta"])["slug"]
    final_dir = HOME / "final"
    final_dir.mkdir(parents=True, exist_ok=True)
    n = a.version or 1 + max([int(m_.group(1)) for f in final_dir.glob(f"{slug}_v*.mp4")
                              if (m_ := re.search(r"_v(\d+)\.mp4$", f.name))] or [0])
    dest = final_dir / f"{slug}_v{n}.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(inp)]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += [*v, "-pix_fmt", "yuv420p", "-af", ln + ",aresample=48000", "-c:a", "aac", "-b:a", "320k",
            "-movflags", "+faststart", str(dest)]
    run(cmd, timeout=7200)
    got = probe(dest)
    print(f"{dest}\n{got['width']}x{got['height']} {got['fps']:.3f}fps {got['duration']:.2f}s via {v[1]}, "
          f"loudness {m['input_i']} -> {a.lufs} LUFS")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("project")
    r = sub.add_parser("render")
    r.add_argument("project")
    r.add_argument("--res", default="keep", choices=["keep", "1080p", "4k"])
    r.add_argument("--codec", default="h264", choices=["h264", "hevc"])
    r.add_argument("--encoder", default="auto", choices=["auto", "videotoolbox", "x264"])
    r.add_argument("--lufs", type=float, default=-14)
    r.add_argument("--version", type=int)
    a = ap.parse_args()
    cmd_check(a) if a.cmd == "check" else cmd_render(a)
