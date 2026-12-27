import json

import rednose
import server


def test_a_check_for_new_bugs_is_not_shown_as_a_run(tmp_path, monkeypatch):
    monkeypatch.setattr(rednose, "HOME", tmp_path)
    monkeypatch.setattr(rednose, "CASES", tmp_path / "cases")
    (tmp_path / "cases").mkdir()
    path = tmp_path / "cases" / "2.json"
    path.write_text(json.dumps({"number": 2, "status": "fixed", "started": 1}))
    with rednose.only_one_run():
        assert server.state()["running"] is False
        path.write_text(json.dumps({"number": 2, "status": "running", "started": 1}))
        assert server.state()["running"] is True
    assert server.state()["cases"][0]["status"] == "error"  # its process is gone


def test_visitors_get_a_few_prepared_runs_a_day(tmp_path, monkeypatch):
    monkeypatch.setattr(rednose, "HOME", tmp_path)
    monkeypatch.setattr(rednose, "CASES", tmp_path / "cases")
    monkeypatch.setitem(server.facts, "try", [3])
    monkeypatch.setenv("REDNOSE_DAILY_TRIES", "2")
    monkeypatch.setattr(server, "start", lambda number: None)
    assert server.visitor_run(2)[0] == 403
    assert [server.visitor_run(3)[0] for _ in range(3)] == [202, 202, 429]


def test_a_run_that_never_starts_is_not_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(rednose, "HOME", tmp_path)
    monkeypatch.setattr(rednose, "CASES", tmp_path / "cases")
    monkeypatch.setitem(server.facts, "try", [3])
    monkeypatch.setattr(server, "start", lambda number: "busy")
    before = server.tries_left()
    assert server.visitor_run(3) == (409, "busy")
    assert server.tries_left() == before


def test_a_failed_run_does_not_hide_the_last_good_one(tmp_path, monkeypatch):
    monkeypatch.setattr(rednose, "HOME", tmp_path)
    for name in ("CASES", "GOOD"):
        monkeypatch.setattr(rednose, name, tmp_path / name)
        (tmp_path / name).mkdir()
    (tmp_path / "GOOD" / "2.json").write_text(json.dumps({"number": 2, "status": "fixed", "started": 1}))
    (tmp_path / "CASES" / "2.json").write_text(json.dumps(
        {"number": 2, "status": "error", "started": 5, "events": [{"text": "Out of credit"}]}))
    shown = server.state()["cases"][0]
    assert shown["status"] == "fixed" and shown["later_error"] == "Out of credit"
