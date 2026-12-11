#!/usr/bin/env python3
"""Local server for the review pages, shown in the Claude app's browser pane.

  serve.py <project> [--port 8790]   (next free port if taken; prints the URL)

  /                     -> /ui/roughcut.html
  /ui/<file>            the skill's ui/ folder (roughcut, storyboard, edit, sounds pages)
  /p/<path>             the project folder (video, json, stills); supports Range for seeking
  /lib/<path>           the library (sounds)
  /api/list?dir=lib:sounds/candidates   list audio files in a library folder
  POST /api/save?file=cuts.json          write JSON into the project (whitelisted names)
  POST /api/save?file=lib:sounds/review.json   write JSON into the library (whitelisted)
"""
import argparse
import json
import mimetypes
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).parent))
from lib import HOME, SKILL_DIR  # noqa: E402

PROJECT_FILES = {"cuts.json", "approvals.json", "notes.json", "storyboard_notes.json"}
LIB_FILES = {"sounds/review.json"}
AUDIO = {".wav", ".mp3", ".ogg", ".m4a", ".flac", ".aiff"}
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("audio/ogg", ".ogg")


def safe_join(root: Path, rel: str) -> Path | None:
    p = (root / unquote(rel)).resolve()
    root = root.resolve()
    if p == root or root in p.parents:
        return p
    # allow the project's source.mp4 symlink to point outside the project
    lp = root / unquote(rel)
    if lp.is_symlink() and lp.parent.resolve() == root:
        return p
    return None


class H(BaseHTTPRequestHandler):
    project: Path

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="text/plain", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, path: Path | None):
        if not path or not path.is_file():
            return self._send(404, b"not found")
        size = path.stat().st_size
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        if rng and (m := re.match(r"bytes=(\d*)-(\d*)", rng)):
            start = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2)))
            end = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
            end = min(end, size - 1)
            if start > end:
                return self._send(416, b"", extra={"Content-Range": f"bytes */{size}"})
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with path.open("rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(1 << 20, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(chunk)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as fh:
            try:
                while chunk := fh.read(1 << 20):
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        if path in ("/", ""):
            return self._send(302, b"", extra={"Location": "/ui/roughcut.html"})
        if path.startswith("/ui/"):
            return self._file(safe_join(SKILL_DIR / "ui", path[4:]))
        if path.startswith("/p/"):
            return self._file(safe_join(self.project, path[3:]))
        if path.startswith("/lib/"):
            return self._file(safe_join(HOME, path[5:]))
        if path == "/api/list":
            d = parse_qs(u.query).get("dir", [""])[0]
            root, rel = (HOME, d[4:]) if d.startswith("lib:") else (self.project, d)
            folder = safe_join(root, rel)
            files = sorted(f.name for f in folder.iterdir() if f.suffix.lower() in AUDIO) \
                if folder and folder.is_dir() else []
            return self._send(200, json.dumps(files).encode(), "application/json")
        if path == "/api/project":
            return self._send(200, json.dumps({"project": str(self.project), "name": self.project.name}).encode(),
                              "application/json")
        self._send(404, b"not found")

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api/save":
            return self._send(404, b"not found")
        name = parse_qs(u.query).get("file", [""])[0]
        if name.startswith("lib:") and name[4:] in LIB_FILES:
            target = HOME / name[4:]
        elif name in PROJECT_FILES:
            target = self.project / name
        else:
            return self._send(403, b"file not allowed")
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            return self._send(400, b"bad json")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():  # keep the previous version next to it
            bak = target.parent / ".history"
            bak.mkdir(exist_ok=True)
            (bak / f"{target.stem}-{time.strftime('%Y%m%d-%H%M%S')}.json").write_bytes(target.read_bytes())
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp, target)
        self._send(200, b'{"ok":true}', "application/json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--port", type=int, default=8790)
    a = ap.parse_args()
    H.project = Path(a.project).expanduser().resolve()
    for port in range(a.port, a.port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), H)
            break
        except OSError:
            continue
    else:
        raise SystemExit(f"no free port in {a.port}-{a.port + 19}")
    a.port = port
    print(f"http://127.0.0.1:{a.port}/  (project {H.project})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
