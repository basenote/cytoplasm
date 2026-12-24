"""Keep the node's private read allow-list separate from the existing gate fixtures."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from automation.yoodori_gate import yoodori_read_gate as gate

CAL = "sample@example.invalid"
READ = ["calendar", "07", "--cal", "blue"]


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(gate, "HOME", tmp_path)
    monkeypatch.setattr(gate, "LOG", tmp_path / "audit")
    path = tmp_path / ".hermes/calendar-aliases.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"blue": CAL, "amber": "other@example.invalid"}))
    path.chmod(0o600)
    return path


@pytest.mark.parametrize("query", [[], ["two", "words"]])
def test_read_only_selection(config, query):
    argv = ["/usr/bin/python3", str(gate.LIVE / "calendar/scripts/calendar_cli.py"), "list", "--days", "7"]
    tail = ["--query", "two words"] if query else []
    assert gate.build(READ + query) == ("calendar", argv + ["--calendar", CAL] + tail, gate.HOME)
    config.unlink()
    assert gate.build(READ[:2] + query) == ("calendar", argv + tail, gate.HOME)


@pytest.mark.parametrize("problem", ["missing", "link", "fifo", "directory", "mode", "owner",
                                     "broken", "duplicate", "invalid-key", "invalid-value", "array"])
def test_untrusted_file_discloses_nothing(config, monkeypatch, problem):
    if problem == "missing":
        config.unlink()
    elif problem == "link":
        config.symlink_to(config.rename(config.with_suffix(".real")))
    elif problem in {"fifo", "directory"}:
        config.unlink()
        os.mkfifo(config) if problem == "fifo" else config.mkdir()
    elif problem == "mode":
        config.chmod(0o640)
    elif problem == "owner":
        monkeypatch.setattr(os, "geteuid", lambda: config.stat().st_uid + 1)
    else:
        config.write_text({"broken": CAL, "duplicate": '{"blue":"a","blue":"b"}',
                           "invalid-key": json.dumps({"blue": CAL, CAL: "x"}),
                           "invalid-value": json.dumps({"blue": CAL, "other": None}),
                           "array": "[]"}[problem])
    with pytest.raises(gate.Refused) as exc:
        gate.build(READ)
    assert "available: none" in str(exc.value)
    assert CAL not in str(exc.value) and "blue" not in str(exc.value)


def test_unknown_alias_is_not_echoed(config, monkeypatch, capsys):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "calendar 7 --cal unknown@example.invalid")
    assert gate.main() == 2
    error = capsys.readouterr().err
    assert "available: amber, blue" in error
    assert "@" not in error + gate.LOG.read_text()


@pytest.mark.parametrize("tail", [["--cal"], ["--cal", "blue", "--cal", "amber"], ["q", "--cal", "blue"]])
def test_invalid_selector_never_falls_back(config, tail):
    with pytest.raises(gate.Refused):
        gate.build(READ[:2] + tail)


@pytest.mark.parametrize("command", ["calendar-request", "draft-create", "owner-create", "draft-update", "draft-delete"])
def test_write_cannot_select_calendar(config, command):
    with pytest.raises(gate.Refused):
        gate.build([command, "--text", "event", "--cal", "blue"])
    _, argv, _ = gate.build(["calendar-request", "--text", "event"])
    for write in (argv, gate.cardless_job("calendar-request", argv).argv):
        assert "--calendar" not in write and CAL not in write


@pytest.mark.parametrize("rc", [0, 6])
def test_gate_masks_skill_footer_and_diagnostics(config, monkeypatch, capsys, rc):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "calendar 7 --cal blue")
    monkeypatch.setattr(gate, "LIVE", gate.HOME)
    script = gate.HOME / "calendar/scripts/calendar_cli.py"
    script.parent.mkdir(parents=True)
    script.write_text("import sys\ncal = sys.argv[sys.argv.index('--calendar') + 1]\n"
                      "print('EVENT id=abc summary=example')\nprint('LISTED n=1 calendar='+cal+' days=7')\n"
                      f"print(cal, file=sys.stderr)\nsys.exit({rc})\n")
    assert gate.main() == rc
    out, err = capsys.readouterr()
    assert CAL not in out + err + gate.LOG.read_text()
    if rc:
        assert not out and err
    else:
        assert "EVENT id=abc" in out and "calendar=blue" in out
