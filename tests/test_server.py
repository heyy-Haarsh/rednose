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
