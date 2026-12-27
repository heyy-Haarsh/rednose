import base64
import hashlib
import http.server
import json
import subprocess
import threading

import pytest

import rednose

SHOP = "def ships_free(amount):\n    \"\"\"Free from 500.\"\"\"\n    return amount > 500\n"
SHOP_TEST = "from shop import ships_free\n\ndef test_big():\n    assert ships_free(900)\n"
RED = "```python\nfrom shop import ships_free\n\ndef test_edge():\n    assert ships_free(500)\n```"
PASSES = RED.replace("(500)", "(900)")
BROKEN = "```python\nfrom shop import nope\n```"
SNEAKY = "```python\nimport os\n\ndef test_x():\n    assert os.environ == 1\n```"
FIX = "FILE: shop.py\n```python\n" + SHOP.replace("> 500", ">= 500") + "```"
BAD_FIX = "FILE: shop.py\n```python\n" + SHOP.replace("> 500", "== 500") + "```"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A real git repo, a pretend GitHub, and an AI that reads from a script."""
    repo = tmp_path / "origin"
    repo.mkdir()
    (repo / "shop.py").write_text(SHOP)
    (repo / "test_shop.py").write_text(SHOP_TEST)
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    calls, providers = [], ["github"]
    issue = {"number": 2, "title": "500 is charged", "body": "Should be free",
             "author_association": "OWNER", "user": {"login": "me"}, "labels": []}

    class Hub(http.server.BaseHTTPRequestHandler):
        def answer(self, data):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def do_GET(self):
            port = self.server.server_address[1]
            if self.path.endswith("/list"):
                self.answer([{"gateway_base_url": f"http://127.0.0.1:{port}/gateway/{p}/c1"}
                             for p in providers])
            elif "/2.0/folders/0/items" in self.path:
                self.answer({"entries": []})
            elif "/issues?" in self.path:
                self.answer([issue, {**issue, "number": 3, "author_association": "NONE"},
                             {**issue, "number": 4, "pull_request": {}}])
            elif "/issues/" in self.path:
                self.answer(issue)
            elif "/git/ref/" in self.path:
                self.answer({"object": {"sha": "head"}})
            elif "/git/commits/" in self.path:
                self.answer({"tree": {"sha": "tree"}})
            else:
                self.answer({"default_branch": "main"})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            if "/gateway/box/" in self.path:
                calls.append((self.path.split("/c1")[-1], raw))
                if self.path.endswith("/2.0/folders"):
                    return self.answer({"id": "77"})
                mark = raw.split(b"\r\n")[0]
                sent = raw.split(b"\r\n\r\n", 2)[2].rsplit(b"\r\n" + mark, 1)[0]
                sha = "wrong" if "corrupt" in providers else hashlib.sha1(sent).hexdigest()
                return self.answer({"entries": [{"id": "88", "sha1": sha}]})
            body = json.loads(raw)
            what = self.path.split("rednose-demo")[-1]
            calls.append((what, body))
            self.answer({"sha": "new", "html_url": "https://example.test" + what})

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(rednose, "GATEWAY", f"http://127.0.0.1:{server.server_address[1]}/gateway")
    monkeypatch.setattr(rednose, "CLONE_URL", str(repo))
    monkeypatch.setattr(rednose, "HOME", tmp_path / "home")
    monkeypatch.setattr(rednose, "CASES", tmp_path / "home" / "cases")

    def play(*replies):
        left = list(replies)
        monkeypatch.setattr(rednose, "ask_ai", lambda prompt: left.pop(0))
        return rednose.work_on(2)

    play.calls, play.issue, play.providers = calls, issue, providers
    yield play
    server.shutdown()


def test_red_then_green_opens_a_draft(world):
    case = world(RED, FIX)
    assert case["status"] == "fixed"
    assert "+    return amount >= 500" in case["proof"]["fix_diff"]
    sent = dict(world.calls)
    assert sent["/pulls"]["draft"] is True
    assert {e["path"] for e in sent["/git/trees"]["tree"]} == {"shop.py", "test_rednose_issue_2.py"}
    assert "🟢" in sent["/issues/2/comments"]["body"]


def test_rejects_tests_that_pass_or_break_or_reach_out(world):
    case = world(PASSES, BROKEN, SNEAKY)
    assert case["status"] == "not_reproduced"
    assert [path for path, _ in world.calls] == ["/issues/2/comments"]


def test_a_fix_that_breaks_other_tests_is_never_proposed(world):
    case = world(RED, BAD_FIX, BAD_FIX, BAD_FIX)
    assert case["status"] == "reproduced"
    assert not any(path == "/pulls" for path, _ in world.calls)


def test_second_try_can_succeed(world):
    assert world(PASSES, RED, BAD_FIX, FIX)["status"] == "fixed"


def test_not_a_bug_gives_the_reason(world):
    world("NOT_A_BUG: shipping is documented.")
    assert "shipping is documented" in world.calls[0][1]["body"]


def test_strangers_need_the_label(world):
    world.issue["author_association"] = "NONE"
    with pytest.raises(rednose.Problem, match="label"):
        world(RED, FIX)
    world.issue["labels"] = [{"name": "rednose"}]
    assert world(RED, FIX)["status"] == "fixed"


def test_new_issues_skips_strangers_pulls_and_finished_work(world):
    assert rednose.new_issues() == [2]
    world(RED, FIX)
    assert rednose.new_issues() == []


STRONG = RED.replace("ships_free(500)", "ships_free(500)\n    assert not ships_free(499)")


def test_breaks_cover_the_fixed_line():
    ways = rednose.ways_to_break(SHOP, SHOP.replace("> 500", ">= 500"))
    assert ("amount >= 500", "amount > 500") in [(w["was"], w["now"]) for w in ways]
    assert all(compile(w["code"], "x", "exec") for w in ways)
    assert len({w["code"] for w in ways}) == len(ways)


def test_a_fix_that_only_deletes_still_gets_tested():
    before = "def f(a):\n    a = a + 1\n    return a * 2\n"
    assert rednose.ways_to_break(before, "def f(a):\n    return a * 2\n")


def test_every_break_is_caught_without_asking_again(world):
    proof = world(RED, FIX)["proof"]
    assert proof["sabotage"] and all(b["caught"] for b in proof["sabotage"])
    assert "strengthened" not in proof


def test_missed_breaks_lead_to_a_stronger_test(world, monkeypatch):
    weak = [{"line": 3, "was": ">= 500", "now": ">= 499",
             "code": SHOP.replace("> 500", ">= 499")}]
    monkeypatch.setattr(rednose, "ways_to_break", lambda *a: weak)
    proof = world(RED, FIX, STRONG)["proof"]
    assert proof["strengthened"] and proof["sabotage"][0]["caught"]
    blobs = [body["content"] for path, body in world.calls if path == "/git/blobs"]
    assert any(b"499" in base64.b64decode(b) for b in blobs)


def test_a_useless_stronger_test_is_thrown_away(world, monkeypatch):
    weak = [{"line": 3, "was": ">= 500", "now": ">= 499",
             "code": SHOP.replace("> 500", ">= 499")}]
    monkeypatch.setattr(rednose, "ways_to_break", lambda *a: weak)
    case = world(RED, FIX, PASSES)
    assert case["status"] == "fixed" and not case["proof"]["sabotage"][0]["caught"]
    assert "ships_free(500)" in case["proof"]["test_code"]


def test_evidence_goes_to_box(world):
    world.providers.append("box")
    case = world(RED, FIX)
    assert case["proof"]["box_file"] == "88"
    upload = dict(world.calls)["/upload/files/content"]
    assert upload.index(b'name="attributes"') < upload.index(b'name="file"')
    assert b'"id": "77"' in upload and b"Every test passes" in upload


def test_box_trouble_never_spoils_a_run(world):
    world.providers += ["box", "corrupt"]
    case = world(RED, FIX)
    assert case["status"] == "fixed" and "box_file" not in case["proof"]


def test_tests_have_no_network(tmp_path):
    prefix = rednose.offline_prefix()
    if not prefix:
        pytest.skip("this machine can't isolate the network")
    (tmp_path / "test_net.py").write_text(
        "import socket, pytest\ndef test_n():\n    with pytest.raises(OSError):\n"
        "        socket.create_connection(('1.1.1.1', 53), 3)\n")
    assert rednose.run_tests(tmp_path, prefix)[0] == 0
