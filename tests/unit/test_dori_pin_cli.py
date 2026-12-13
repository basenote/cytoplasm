"""`python3 -m automation.dori_pin` show and verify --layer under pin schema 2 (two layers).

Apart from test_dori_pin.py: these drive the CLI's main with a pin made here, so the release tree's pin.toml is not read.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from automation import dori_pin
from automation.dori_pin import DoriPin, DoriPins


def _checkout(path: Path) -> str:
    path.mkdir()
    run = lambda *argv: subprocess.run(("git", "-C", str(path), *argv), check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    run("init", "-q")
    (path / "f").write_text("x\n", encoding="utf-8")
    run("add", "f")
    run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x")
    return run("rev-parse", "HEAD")


@pytest.fixture
def pins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, DoriPins]:
    core = tmp_path / "core"
    pinned = DoriPins(DoriPin("https://example.invalid/core.git", _checkout(core)), DoriPin("https://example.invalid/extras.git", "e" * 40))
    monkeypatch.setattr(dori_pin, "load_pin", lambda *_a, **_k: pinned)
    return core, pinned


def test_show_prints_both_layers(pins: tuple[Path, DoriPins], capsys: pytest.CaptureFixture[str]) -> None:
    _core, pinned = pins

    assert dori_pin.main(["show"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"DORI-PIN core repo={pinned.core.repo} commit={pinned.core.commit}",
        f"DORI-PIN extras repo={pinned.extras.repo} commit={pinned.extras.commit}",
    ]


def test_verify_checks_the_named_layer_and_extras_by_default(pins: tuple[Path, DoriPins], capsys: pytest.CaptureFixture[str]) -> None:
    core, pinned = pins

    ok = dori_pin.main(["verify", "--layer", "core", "--checkout", str(core)])
    against_extras = dori_pin.main(["verify", "--checkout", str(core)])

    out = capsys.readouterr().out
    assert (ok, against_extras) == (0, 1)
    assert f"DORI-PIN-OK core {core} {pinned.core.commit}" in out
    assert f"DORI-PIN-MISMATCH: {core} is at {pinned.core.commit}, extras pin is {pinned.extras.commit}" in out
