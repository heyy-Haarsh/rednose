#!/usr/bin/env python3
"""The Red Nose page. Anyone may watch; starting a run needs the key."""
import fcntl
import hmac
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import rednose

HERE = Path(__file__).resolve().parent
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/knit.js": ("knit.js", "text/javascript"), "/style.css": ("style.css", "text/css"), "/og.png": ("og.png", "image/png"),
         "/fonts/archivo.woff2": ("fonts/archivo.woff2", "font/woff2"),
         "/fonts/martian-mono.woff2": ("fonts/martian-mono.woff2", "font/woff2")}
CSP = ("default-src 'none'; script-src 'self'; connect-src 'self'; img-src 'self' blob: data:; "
       "style-src 'self' 'unsafe-inline'; "
       "font-src 'self'; base-uri 'none'; frame-ancestors 'none'")


def busy():
    try:
        with open(rednose.HOME / "lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except FileNotFoundError:
        return False


def state():
    running, cases = busy(), []
    for path in rednose.CASES.glob("*.json"):
        try:
            case = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if case["status"] == "running" and not running:
            case["status"] = "error"  # the run was killed before it could finish
        cases.append(case)
    cases.sort(key=lambda c: c["started"], reverse=True)
    running = any(c["status"] == "running" for c in cases)
    return {"repo": rednose.REPO, "running": running, "cases": cases[:30]}


last_look = 0


def look_for_bugs():
    """While someone is watching, pick up new issues without being asked."""
    global last_look
    if time.monotonic() - last_look < 30 and last_look:
        return
    last_look = time.monotonic()
    run = subprocess.Popen([sys.executable, str(HERE / "rednose.py"), "--new"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=run.wait, daemon=True).start()


def start(number):
    run = subprocess.Popen([sys.executable, str(HERE / "rednose.py"), str(number)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:  # quick refusals (wrong number, already running) come back to the page
        _, err = run.communicate(timeout=4)
        return err.strip().removeprefix("Red Nose stopped: ") if run.returncode else None
    except subprocess.TimeoutExpired:
        threading.Thread(target=run.communicate, daemon=True).start()
        return None


class Page(BaseHTTPRequestHandler):
    def reply(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        for name, value in {"Content-Type": f"{kind}; charset=utf-8",
                            "Content-Length": str(len(body)), "Cache-Control": "no-cache",
                            "X-Content-Type-Options": "nosniff",
                            "Referrer-Policy": "no-referrer",
                            "Content-Security-Policy": CSP}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            now = state()
            self.reply(200, now)
            if not now["running"]:
                look_for_bugs()
        elif path in FILES:
            name, kind = FILES[path]
            self.reply(200, (HERE / "web" / name).read_bytes(), kind)
        else:
            self.reply(404, {"error": "Nothing here."})

    def do_POST(self):
        if self.path != "/api/run":
            return self.reply(404, {"error": "Nothing here."})
        try:
            key = (rednose.HOME / "key").read_text().strip()
        except OSError:
            key = ""
        given = self.headers.get("X-Rednose-Key", "")
        if not key or not hmac.compare_digest(key.encode(), given.encode()):
            return self.reply(403, {"error": "That isn't the key. On your Sprite, run: cat ~/.rednose/key"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            number = int(json.loads(self.rfile.read(min(size, 1000)))["issue"])
            if number < 1:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "Give an issue number."})
        problem = start(number)
        self.reply(409 if problem else 202, {"error": problem} if problem else {"started": number})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"Red Nose is on port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Page).serve_forever()
