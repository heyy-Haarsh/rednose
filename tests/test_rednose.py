import base64
import hashlib
import http.server
import json
import os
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
    calls, providers, pulls, comments = [], ["github"], [], []
    messages = [rednose.SIGNED]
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
            elif "/comments?" in self.path:
                self.answer(comments)
            elif "/issues/" in self.path:
                self.answer(issue)
            elif "/git/ref/" in self.path:
                self.answer({"object": {"sha": "head"}})
            elif "/pulls?" in self.path:
                self.answer(pulls)
            elif "/git/commits/" in self.path:
                self.answer({"tree": {"sha": "tree"}, "message": messages[0]})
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
            self.answer({"sha": "new", "number": 9, "html_url": "https://example.test" + what})

        do_PATCH = do_POST

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(rednose, "GATEWAY", f"http://127.0.0.1:{server.server_address[1]}/gateway")
    monkeypatch.setattr(rednose, "CLONE_URL", str(repo))
    monkeypatch.setattr(rednose, "HOME", tmp_path / "home")
    monkeypatch.setattr(rednose, "CASES", tmp_path / "home" / "cases")
    monkeypatch.setattr(rednose, "GOOD", tmp_path / "home" / "good")

    def play(*replies):
        left = list(replies)
        monkeypatch.setattr(rednose, "ask_ai", lambda prompt: left.pop(0))
        return rednose.work_on(2)

    play.calls, play.issue, play.providers = calls, issue, providers
    play.pulls, play.comments, play.messages, play.repo = pulls, comments, messages, repo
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
    weak = [{"file": "shop.py", "line": 3, "was": ">= 500", "now": ">= 499",
             "code": SHOP.replace("> 500", ">= 499")}]
    monkeypatch.setattr(rednose, "plan_breaks", lambda *a: weak)
    proof = world(RED, FIX, STRONG)["proof"]
    assert proof["strengthened"] and proof["sabotage"][0]["rescued"]
    blobs = [body["content"] for path, body in world.calls if path == "/git/blobs"]
    assert any(b"499" in base64.b64decode(b) for b in blobs)


def test_a_useless_stronger_test_is_thrown_away(world, monkeypatch):
    weak = [{"file": "shop.py", "line": 3, "was": ">= 500", "now": ">= 499",
             "code": SHOP.replace("> 500", ">= 499")}]
    monkeypatch.setattr(rednose, "plan_breaks", lambda *a: weak)
    case = world(RED, FIX, PASSES)
    assert case["status"] == "fixed" and not case["proof"]["sabotage"][0]["caught"]
    assert "ships_free(500)" in case["proof"]["test_code"]


def test_evidence_goes_to_box(world):
    world.providers.append("box")
    case = world(RED, FIX)
    assert case["proof"]["box_file"] == "88"
    upload = dict(world.calls)["/upload/files/content"]
    assert upload.index(b'name="attributes"') < upload.index(b'name="file"')
    assert b'"id": "77"' in upload and b"Every test passes" in upload and b"Second run" in upload
    sha = case["proof"]["receipt_sha256"]
    assert sha in world.calls[-1][1]["body"] and sha in world.calls[-2][1]["body"]


def test_box_trouble_never_spoils_a_run(world):
    world.providers += ["box", "corrupt"]
    case = world(RED, FIX)
    assert case["status"] == "fixed" and "box_file" not in case["proof"]


def test_tests_have_no_network(tmp_path):
    prefix = rednose.sandbox()
    if not prefix:
        pytest.skip("this machine can't isolate the network")
    (tmp_path / "test_net.py").write_text(
        "import socket, pytest\ndef test_n():\n    with pytest.raises(OSError):\n"
        "        socket.create_connection(('1.1.1.1', 53), 3)\n")
    assert rednose.run_tests(tmp_path, prefix)[0] == 0


def test_cage_really_hides_the_logins(tmp_path, monkeypatch):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / ".credentials.json").write_text("secret")
    (tmp_path / ".claude.json").write_text("secret")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(rednose, "HOME", tmp_path / ".rednose")
    cage = rednose.sandbox()
    if "-rnm" not in cage:
        # The folder appears only after the first probe, so probe once before deciding.
        pytest.skip("this machine can't hide files")
    rednose.probe_sandbox(cage)
    assert rednose.probe_sandbox(cage) == {"offline": True, "logins_hidden": True}
    assert rednose.probe_sandbox([])["logins_hidden"] is False


def test_running_again_updates_the_same_draft_and_comment(world):
    world.pulls.append({"number": 9, "draft": True, "title": "x", "head": {
        "ref": "rednose/issue-2-1", "sha": "s", "repo": {"full_name": rednose.REPO}}})
    world.comments.append({"id": 5, "body": rednose.MARK, "author_association": "OWNER"})
    assert world(RED, FIX)["status"] == "fixed"
    paths = [path for path, _ in world.calls]
    assert "/git/refs/heads/rednose/issue-2-1" in paths and "/issues/comments/5" in paths
    assert "/pulls" not in paths and "/issues/2/comments" not in paths


def test_a_draft_with_human_commits_is_left_alone(world):
    world.pulls.append({"number": 9, "draft": True, "title": "x", "head": {
        "ref": "rednose/issue-2-1", "sha": "s", "repo": {"full_name": rednose.REPO}}})
    world.messages[0] = "my own tweak"
    world.comments.append({"id": 5, "body": rednose.MARK, "author_association": "NONE"})
    world(RED, FIX)
    paths = [path for path, _ in world.calls]
    assert "/pulls" in paths and "/issues/2/comments" in paths
    assert not any("heads/rednose" in path for path in paths)


def test_fixes_can_span_files_but_not_too_many():
    here = {f"{n}.py": "x = 1\n" for n in "abcd"}
    reply = lambda names: "\n".join(f"FILE: {n}.py\n```python\nx = 2\n```" for n in names)
    assert list(rednose.read_fix(reply("ab"), here)[0]) == ["a.py", "b.py"]
    assert "most allowed" in rednose.read_fix(reply("abcd"), here)[1]
    assert "existing file" in rednose.read_fix(reply("z"), here)[1]
    assert "import os" in rednose.read_fix("FILE: a.py\n```python\nimport os\n```", here)[1]


def test_breaks_are_shared_between_files():
    old, new = "def f(a):\n    return a + 1\n", "def f(a):\n    return a + 2 + a * 3 - a\n"
    plan = rednose.plan_breaks({"a.py": old, "b.py": old}, {"a.py": new, "b.py": new})
    assert len(plan) == rednose.MAX_BREAKS
    assert [w["file"] for w in plan].count("a.py") == rednose.MAX_BREAKS // 2


def test_nothing_leaks_from_one_test_run_to_the_next(tmp_path):
    (tmp_path / "shop.py").write_text("PRICE = 1\n")
    (tmp_path / "test_mess.py").write_text(
        "import pathlib, shop\n\ndef test_mess():\n"
        "    assert shop.PRICE == 1 and not pathlib.Path('left').exists()\n"
        "    pathlib.Path('left').write_text('x')\n"
        "    pathlib.Path('shop.py').write_text('PRICE = 2')\n")
    project = rednose.Project(tmp_path)
    assert [project.run([], {})[0] for _ in range(3)] == [0, 0, 0]
    assert (tmp_path / "shop.py").read_text() == "PRICE = 1\n" and project.runs == 3


def test_rejected_work_is_recorded(world):
    case = world(SNEAKY, RED, BAD_FIX, FIX)
    assert case["proof"]["thrown_away"][0] == "It may not import os."
    assert "Thrown away along the way" in rednose.receipt(type("C", (), {"data": case}))
    assert case["proof"]["clean_copies"] > 5


def test_looking_for_bugs_does_not_keep_the_sprite_awake(world, monkeypatch, tmp_path):
    tool = tmp_path / "bin" / "sprite-env"
    tool.parent.mkdir()
    tool.write_text(f"#!/bin/sh\necho \"$@\" >> {tmp_path}/holds\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tool.parent}:{os.environ['PATH']}")
    monkeypatch.setattr(rednose, "new_issues", lambda: [])
    monkeypatch.setattr(rednose.sys, "argv", ["rednose.py", "--new"])
    rednose.main()
    assert not (tmp_path / "holds").exists()
    with rednose.awake():
        pass
    assert (tmp_path / "holds").read_text().split("\n")[:2] == ["keep-awake --for 10m", "keep-awake --release"]


def test_results_go_to_their_own_branch(world, monkeypatch):
    import publish
    monkeypatch.setattr(publish, "gather", lambda: {"at": 1})
    publish.push({"status.json": "{}"}, "Status")
    sent = dict(world.calls)
    assert sent["/git/commits"]["parents"] == [] and "base_tree" not in sent["/git/trees"]
    assert "/git/refs/heads/status" in sent


def test_the_saved_search_path_is_used(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"path": "/somewhere/ai:/usr/bin:/bin"}))
    out = subprocess.run([rednose.sys.executable, "-c", "import rednose, os; print(os.environ['PATH'])"],
                         env={**os.environ, "REDNOSE_HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
                         cwd=rednose.Path(rednose.__file__).parent, capture_output=True, text=True)
    assert out.stdout.strip() == "/somewhere/ai:/usr/bin:/bin"
