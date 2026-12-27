#!/usr/bin/env python3
"""The Red Nose page. Anyone may watch; starting a run needs the key."""
import fcntl
import hmac
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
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
        if case["status"] == "error":  # show the last good run instead, if there is one
            try:
                good = json.loads((rednose.GOOD / path.name).read_text())
                last = case["events"][-1]["text"] if case.get("events") else ""
                case = good | {"later_error": last or "It was interrupted."}
            except (OSError, ValueError):
                pass
        cases.append(case)
    cases.sort(key=lambda c: c["started"], reverse=True)
    running = any(c["status"] == "running" for c in cases)
    return {"repo": rednose.REPO, "running": running, "cases": cases[:30],
            "checks": facts["checks"], "try": facts["try"], "tries_left": tries_left()}


facts = {"checks": None, "try": [], "at": 0}


def ask(method, url):
    """Returns (status, what the refusal said). No answer at all is (None, "")."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "rednose"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, ""
    except urllib.error.HTTPError as err:
        return err.code, " ".join(err.read(300).decode(errors="replace").split())[:140]
    except OSError:
        return None, ""


def look_for_tokens():
    """Is there a GitHub or Box login lying around on this Sprite?"""
    home = Path.home()
    files = [home / ".git-credentials", home / ".netrc", home / ".config/gh/hosts.yml"]
    named = [k for k, v in os.environ.items()
             if v and re.search(r"(GITHUB|GH|BOX)\w*(TOKEN|KEY|SECRET|PAT)", k)]
    return bool(named) or any(f.exists() and f.stat().st_size for f in files)


PROBES = [  # who, method, path, and the answer a locked-down connector must give
    ("github", "GET", f"/repos/{rednose.REPO}", 200),
    ("github", "GET", "/user", 403),
    ("github", "GET", "/user/repos", 403),
    ("box", "GET", "/2.0/folders/0/items", 200),
    ("box", "GET", "/2.0/files/0/content", 403),
    ("box", "DELETE", "/2.0/files/0", 403),  # 0 is never a real file
]


def check_facts():
    """Try the things that should be impossible, and report what really happened."""
    checks = {"at": time.time(), "no_tokens": not look_for_tokens(), "probes": []}
    checks |= rednose.probe_sandbox(rednose.sandbox())
    for who, name in (("github", "github_only"), ("box", "box_add_only")):
        try:
            base = rednose.connector(who)
        except rednose.Problem:
            checks[name] = None
            continue
        if not base:
            continue
        answers = []
        for service, method, path, want in PROBES:
            if service == who:
                got, said = ask(method, base + path)
                answers.append({"who": who, "ask": f"{method} {path}", "want": want,
                                "got": got, "said": said})
        checks["probes"] += answers
        # No answer is not proof of anything, so it counts as unsure.
        checks[name] = (None if any(a["got"] is None for a in answers)
                        else all(a["got"] == a["want"] for a in answers))
    try:
        facts["try"] = [i["number"] for i in rednose.GitHub().get(
            "/issues?state=open&labels=try-me&per_page=20") if "pull_request" not in i]
    except rednose.Problem:
        pass
    facts["checks"] = checks


def refresh_facts(older_than=600):
    if time.monotonic() - facts["at"] > older_than or not facts["at"]:
        facts["at"] = time.monotonic()
        threading.Thread(target=check_facts, daemon=True).start()


tries_lock = threading.Lock()


def tries_today():
    try:
        saved = json.loads((rednose.HOME / "tries.json").read_text())
        return saved["count"] if saved["day"] == time.strftime("%Y-%m-%d", time.gmtime()) else 0
    except (OSError, ValueError, KeyError):
        return 0


def tries_left():
    return max(0, int(rednose.setting("DAILY_TRIES", 5)) - tries_today())


def count_try(change):
    rednose.HOME.mkdir(parents=True, exist_ok=True)
    (rednose.HOME / "tries.json").write_text(json.dumps(
        {"day": time.strftime("%Y-%m-%d", time.gmtime()), "count": max(0, tries_today() + change)}))


def visitor_run(number):
    """Let anyone run a prepared bug, a few times a day. Returns (status, problem)."""
    if number not in facts["try"]:
        return 403, "Only the prepared bugs can be run by visitors."
    with tries_lock:
        if not tries_left():
            return 429, "Today's live runs are used up. You can still replay any run."
        if state()["running"]:
            return 409, "Red Nose is already working on an issue. Watch it, then try again."
        count_try(1)
        problem = start(number)
        if problem:
            count_try(-1)
        return (409, problem) if problem else (202, None)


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

    def issue_number(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            number = int(json.loads(self.rfile.read(max(0, min(size, 1000))))["issue"])
            return number if number > 0 else None
        except (ValueError, KeyError, TypeError):
            return None

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            refresh_facts()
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
        if self.path == "/api/check":  # anyone may ask, but not constantly
            refresh_facts(older_than=20)
            return self.reply(202, {"checking": True})
        if self.path == "/api/try":
            if self.headers.get("Content-Type") != "application/json":
                return self.reply(415, {"error": "Send JSON."})
            number = self.issue_number()
            if not number:
                return self.reply(400, {"error": "Give an issue number."})
            status, problem = visitor_run(number)
            return self.reply(status, {"error": problem} if problem else {"started": number})
        if self.path != "/api/run":
            return self.reply(404, {"error": "Nothing here."})
        try:
            key = (rednose.HOME / "key").read_text().strip()
        except OSError:
            key = ""
        given = self.headers.get("X-Rednose-Key", "")
        if not key or not hmac.compare_digest(key.encode(), given.encode()):
            return self.reply(403, {"error": "That isn't the key. On your Sprite, run: cat ~/.rednose/key"})
        number = self.issue_number()
        if not number:
            return self.reply(400, {"error": "Give an issue number."})
        problem = start(number)
        self.reply(409 if problem else 202, {"error": problem} if problem else {"started": number})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"Red Nose is on port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Page).serve_forever()
