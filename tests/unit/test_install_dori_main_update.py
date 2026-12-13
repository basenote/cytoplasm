"""The dori installer's main run with --update on an installed node: both layers move to new pins, and a fork-era
unit the extras cannot take over ends the run with exit 7.

Apart from test_install_dori.py (whose helpers it uses) so that file's cases stay as they are.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from automation.dori_pin import DoriPin, DoriPins
from automation.install import dori
from tests.unit.test_install_dori import _fork, _run, _Runner, home  # noqa: F401  (the shared `home` fixture)


def _head(path: Path) -> str:
    return subprocess.run(("git", "-C", str(path), "rev-parse", "HEAD"), capture_output=True, text=True, check=True).stdout.strip()


def _commit(origin: str) -> str:
    git = ("git", "-C", origin, "-c", "user.name=t", "-c", "user.email=t@example.invalid")
    Path(origin, "next.txt").write_text("next\n", encoding="utf-8")
    subprocess.run((*git, "add", "next.txt"), check=True)
    subprocess.run((*git, "commit", "-qm", "next"), check=True)
    return _head(Path(origin))


def test_update_moves_both_layers_to_new_pins(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    pins = _fork(tmp_path)
    monkeypatch.setattr(dori, "load_pin", lambda: pins)
    assert _run(home, runner=_Runner()) == 0
    moved = DoriPins(DoriPin(pins.core.repo, _commit(pins.core.repo)), DoriPin(pins.extras.repo, _commit(pins.extras.repo)))
    monkeypatch.setattr(dori, "load_pin", lambda: moved)
    _ = capsys.readouterr()

    assert _run(home, "--update", runner=_Runner()) == 0

    out = capsys.readouterr().out
    assert [line.split()[1] for line in out.splitlines() if line.startswith("DORI-PIN-MOVED ")] == ["core", "extras"]
    assert (_head(home / ".dori" / "core"), _head(home / ".dori" / "extras")) == (moved.core.commit, moved.extras.commit)


def test_a_fork_unit_the_extras_lack_ends_the_update_with_exit_7(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    monkeypatch.setattr(dori, "load_pin", lambda: _fork(tmp_path))
    fork_only = home / ".dori" / "src" / "skills" / "dori-mode" / "setups" / "only-in-fork.service"
    fork_only.parent.mkdir(parents=True)
    fork_only.write_text("[Service]\n", encoding="utf-8")
    units = home / ".config" / "systemd" / "user"
    units.mkdir(parents=True, exist_ok=True)
    os.symlink(os.path.relpath(fork_only, units), units / "only-in-fork.service")

    assert _run(home, runner=_Runner()) == 7

    out = capsys.readouterr().out
    assert "DORI-FORK-UNIT-STALE only-in-fork.service" in out and "DORI-INSTALLED" in out


def test_a_kept_role_file_and_the_config_from_the_fork_era_are_pointed_at_the_extras(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    monkeypatch.setattr(dori, "load_pin", lambda: _fork(tmp_path))
    mine = home / "Documents" / "zzangdori" / "AGENTS.md"
    mine.parent.mkdir(parents=True)
    mine.write_text(f"my own rules\nRead {home}/.dori/src/skills/dori-mode/SKILL.md first.\n", encoding="utf-8")
    config = home / ".dori" / "config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'{{"hooks": {{"start": "{home}/.dori/src/x.sh"}}}}\n', encoding="utf-8")

    assert _run(home, runner=_Runner()) == 0

    out = capsys.readouterr().out
    assert mine.read_text(encoding="utf-8") == f"my own rules\nRead {home}/.dori/extras/skills/dori-mode/SKILL.md first.\n"
    assert [p.name for p in mine.parent.glob("AGENTS.md.bak-dori-extras-*")] and f"DORI-ROLE-REPOINTED {mine}" in out
    assert f"DORI-CONFIG-FORK-PATH {config}" in out and "/.dori/src/x.sh" in config.read_text(encoding="utf-8")
