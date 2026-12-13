"""An update from the fork era: units still on ~/.dori/src are re-pointed at the extras (or named, exit 7), and a layer that would refuse to move stops
everything before either layer is touched (no core and extras on different releases).

Apart from test_install_dori.py: these drive fork_units and _layer_state on their own.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from automation.dori_pin import DoriPin
from automation.install import dori


def _git(path: Path, *argv: str) -> str:
    return subprocess.run(("git", "-C", str(path), *argv), check=True, capture_output=True, text=True).stdout.strip()


def _checkout(path: Path) -> str:
    path.mkdir()
    _git(path, "init", "-q")
    (path / "f").write_text("x\n", encoding="utf-8")
    _git(path, "add", "f")
    _git(path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x")
    return _git(path, "rev-parse", "HEAD")


class _Systemd:
    def __init__(self, active: set[str]) -> None:
        self.active, self.calls = active, []

    def __call__(self, argv: tuple[str, ...]) -> tuple[int, str]:
        self.calls.append(argv[2:])
        return (0 if argv[2] != "is-active" or argv[-1] in self.active else 3), ""


def _fork_era(home: Path) -> tuple[Path, Path, Path]:
    units = home / ".config" / "systemd" / "user"
    (units / "default.target.wants").mkdir(parents=True)
    fork, extras = home / ".dori" / "src", home / ".dori" / "extras"
    for root in (fork, extras):
        aoe = root / "skills" / "dori-mode" / "setups" / "discord-aoe"
        (aoe / "systemd").mkdir(parents=True)
        (aoe / "systemd" / "dori-lanes.service").write_text("[Service]\n", encoding="utf-8")
        (aoe / "session-watch.ts").write_text("//\n", encoding="utf-8")
    (fork / "skills" / "dori-mode" / "setups" / "discord-aoe" / "only-in-fork.service").write_text("[Service]\n", encoding="utf-8")
    return units, fork, extras


def test_fork_era_units_are_re_pointed_at_the_extras_and_running_loops_restart(tmp_path: Path) -> None:
    units, fork, extras = _fork_era(tmp_path)
    rel = Path("skills/dori-mode/setups/discord-aoe")
    os.symlink(fork / rel / "systemd" / "dori-lanes.service", units / "dori-lanes.service")
    os.symlink(fork / rel / "systemd" / "dori-lanes.service", units / "default.target.wants" / "dori-lanes.service")
    (units / "dori-session-watch.service").write_text(f"ExecStart=%h/.bun/bin/bun %h/.dori/src/{rel}/session-watch.ts\n", encoding="utf-8")
    # enabled: its .wants link sorts before the file and must not read the file's old text
    os.symlink(units / "dori-session-watch.service", units / "default.target.wants" / "dori-session-watch.service")
    (units / "dori-herdr.service").write_text("ExecStart=/bin/sh -c 'exec herdr server'\n", encoding="utf-8")
    systemd = _Systemd({"dori-lanes.service"})

    lines, left = dori.repoint_fork_units(tmp_path, extras, systemd, "T")

    assert left == []
    assert [os.readlink(units / n) for n in ("dori-lanes.service", "default.target.wants/dori-lanes.service")] == [str(extras / rel / "systemd" / "dori-lanes.service")] * 2
    assert (units / "dori-session-watch.service").read_text(encoding="utf-8") == f"ExecStart=%h/.bun/bin/bun {extras}/{rel}/session-watch.ts\n"
    assert (units / "dori-session-watch.service.bak-dori-extras-T").read_text(encoding="utf-8").count("/.dori/src/") == 1
    assert ("daemon-reload",) in systemd.calls and ("restart", "dori-lanes.service") in systemd.calls
    assert ("restart", "dori-session-watch.service") not in systemd.calls and "DORI-FORK-UNIT-RESTARTED dori-lanes.service" in lines


def test_a_unit_whose_file_the_extras_do_not_have_is_left_and_named(tmp_path: Path) -> None:
    units, fork, extras = _fork_era(tmp_path)
    os.symlink(fork / "skills/dori-mode/setups/discord-aoe/only-in-fork.service", units / "only-in-fork.service")

    lines, left = dori.repoint_fork_units(tmp_path, extras, _Systemd(set()), "T")

    assert (lines, left) == ([], ["only-in-fork.service"])
    assert str(fork) in os.readlink(units / "only-in-fork.service")


def test_a_fetch_failing_after_the_core_was_placed_names_the_partial_state(tmp_path: Path, monkeypatch, capsys) -> None:
    pins = {"core": DoriPin("https://example.invalid/core.git", "c" * 40), "extras": DoriPin("https://example.invalid/extras.git", "e" * 40)}

    def fetch(pin: DoriPin, dest: Path) -> None:
        if pin is pins["extras"]:
            raise dori.PinError("DORI-PIN-FETCH-FAIL: extras")
        dest.mkdir()

    monkeypatch.setattr(dori, "fetch_at", fetch)
    layers = [(name, pins[name], tmp_path / name) for name in ("core", "extras")]

    code = dori._place_layers(layers, {"core": ("fetch", ""), "extras": ("fetch", "")})

    out = capsys.readouterr().out
    assert code == 3 and "DORI-PIN-PARTIAL core on the new pin, extras not — run the installer again" in out
    assert (tmp_path / "core").exists() and not (tmp_path / "extras").exists()


def test_an_update_stops_before_moving_when_a_layer_is_on_a_branch_or_has_edits(tmp_path: Path) -> None:
    pin = DoriPin("https://example.invalid/x.git", "f" * 40)
    on_branch = tmp_path / "branch"
    _checkout(on_branch)
    edited = tmp_path / "edited"
    _checkout(edited)
    _git(edited, "checkout", "-q", "--detach")
    (edited / "f").write_text("changed\n", encoding="utf-8")
    clean = tmp_path / "clean"
    _checkout(clean)
    _git(clean, "checkout", "-q", "--detach")

    states = [dori._layer_state(pin, path, update=True) for path in (on_branch, edited, clean)]

    assert [s[0] for s in states] == ["block", "block", "move"]
    assert "is on branch" in states[0][1] and "has local changes" in states[1][1]


def test_a_link_to_a_file_elsewhere_that_runs_the_fork_is_named(tmp_path: Path) -> None:
    units, _fork, extras = _fork_era(tmp_path)
    elsewhere = tmp_path / "my-units" / "mine.service"
    elsewhere.parent.mkdir()
    elsewhere.write_text("ExecStart=%h/.dori/src/skills/dori-mode/x.sh\n", encoding="utf-8")
    os.symlink(elsewhere, units / "mine.service")

    assert dori.repoint_fork_units(tmp_path, extras, _Systemd(set()), "T") == ([], ["mine.service"])


def test_a_move_failing_after_the_core_moved_names_the_partial_state(tmp_path: Path, monkeypatch, capsys) -> None:
    pins = {"core": DoriPin("https://example.invalid/core.git", "c" * 40), "extras": DoriPin("https://example.invalid/extras.git", "e" * 40)}

    def move(pin: DoriPin, dest: Path) -> str:
        if pin is pins["extras"]:
            raise dori.PinError("DORI-PIN-FETCH-FAIL: extras")
        return "0" * 40

    monkeypatch.setattr(dori, "move_to", move)
    layers = [(name, pins[name], tmp_path / name) for name in ("core", "extras")]

    assert dori._place_layers(layers, {"core": ("move", ""), "extras": ("move", "")}) == 3
    assert "DORI-PIN-PARTIAL core on the new pin, extras not" in capsys.readouterr().out
