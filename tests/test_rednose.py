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
    calls = []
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
                self.answer([{"gateway_base_url": f"http://127.0.0.1:{port}/gateway/github/c1"}])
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
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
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

    play.calls, play.issue = calls, issue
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


def test_tests_have_no_network(tmp_path):
    prefix = rednose.offline_prefix()
    if not prefix:
        pytest.skip("this machine can't isolate the network")
    (tmp_path / "test_net.py").write_text(
        "import socket, pytest\ndef test_n():\n    with pytest.raises(OSError):\n"
        "        socket.create_connection(('1.1.1.1', 53), 3)\n")
    assert rednose.run_tests(tmp_path, prefix)[0] == 0
