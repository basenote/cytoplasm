"""The dori installer turns the upstream core's usage counts off for the whole account (owner Q19, 2026-12-13).

Apart from test_install_dori.py: these drive telemetry_off on its own, with a recording capture, on each platform.
"""
from __future__ import annotations

from pathlib import Path

from automation.install import dori


class _Capture:
    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, argv: tuple[str, ...]) -> tuple[int, str]:
        self.calls.append(argv)
        return self.code, ""


def test_linux_writes_environment_d_and_tells_the_running_user_manager(tmp_path: Path) -> None:
    capture = _Capture()

    line, held = dori.telemetry_off(tmp_path, "linux", capture)

    conf = tmp_path / ".config" / "environment.d" / "90-dori-telemetry-off.conf"
    lines = conf.read_text(encoding="utf-8").splitlines()
    assert [x for x in lines if not x.startswith("#")] == ["DORI_TELEMETRY=0", "DO_NOT_TRACK=1"]
    assert capture.calls == [("systemctl", "--user", "set-environment", "DORI_TELEMETRY=0", "DO_NOT_TRACK=1")]
    assert (line, held) == (f"DORI-TELEMETRY-OFF {conf} new, user manager DORI_TELEMETRY=0 DO_NOT_TRACK=1", True)


def test_an_existing_file_keeps_its_bytes(tmp_path: Path) -> None:
    conf = tmp_path / ".config" / "environment.d" / "90-dori-telemetry-off.conf"
    conf.parent.mkdir(parents=True)
    _ = conf.write_text("DORI_TELEMETRY=0\n# mine\n", encoding="utf-8")

    line, _held = dori.telemetry_off(tmp_path, "linux", _Capture())

    assert conf.read_text(encoding="utf-8") == "DORI_TELEMETRY=0\n# mine\n"
    assert f"{conf} kept" in line


def test_without_a_user_manager_the_login_profile_carries_it_once(tmp_path: Path) -> None:
    _ = (tmp_path / ".profile").write_text("umask 022", encoding="utf-8")

    line, held = dori.telemetry_off(tmp_path, "linux", _Capture(code=1))
    _again = dori.telemetry_off(tmp_path, "linux", _Capture(code=1))

    profile = (tmp_path / ".profile").read_text(encoding="utf-8")
    assert profile.startswith("umask 022\n") and profile.count("export DORI_TELEMETRY=0 DO_NOT_TRACK=1\n") == 1
    assert held and line.endswith(f"no user manager: {tmp_path / '.profile'}")


def test_macos_writes_the_zsh_login_profile_and_launchd_not_environment_d(tmp_path: Path) -> None:
    capture = _Capture()

    line, held = dori.telemetry_off(tmp_path, "darwin", capture)

    assert "export DORI_TELEMETRY=0 DO_NOT_TRACK=1\n" in (tmp_path / ".zprofile").read_text(encoding="utf-8")
    assert not (tmp_path / ".config").exists()
    assert capture.calls == [("launchctl", "setenv", "DORI_TELEMETRY", "0"), ("launchctl", "setenv", "DO_NOT_TRACK", "1")]
    assert (line, held) == (f"DORI-TELEMETRY-OFF {tmp_path / '.zprofile'}", True)


def test_windows_sets_the_user_environment_and_writes_no_file(tmp_path: Path) -> None:
    capture = _Capture()

    line, held = dori.telemetry_off(tmp_path, "windows", capture)

    assert capture.calls == [("setx", "DORI_TELEMETRY", "0"), ("setx", "DO_NOT_TRACK", "1")]
    assert not (tmp_path / ".config").exists()
    assert (line, held) == ("DORI-TELEMETRY-OFF user environment DORI_TELEMETRY=0 DO_NOT_TRACK=1", True)


def test_a_failed_setx_is_told_and_marks_the_install(tmp_path: Path) -> None:
    line, held = dori.telemetry_off(tmp_path, "windows", _Capture(code=1))

    assert (held, line.endswith("setx failed for DORI_TELEMETRY, DO_NOT_TRACK")) == (False, True)


def test_macos_without_launchd_is_not_held(tmp_path: Path) -> None:
    line, held = dori.telemetry_off(tmp_path, "darwin", _Capture(code=1))

    assert (held, "launchctl setenv failed" in line) == (False, True)


def test_a_kept_file_that_does_not_set_both_is_not_held_and_is_not_rewritten(tmp_path: Path) -> None:
    conf = tmp_path / ".config" / "environment.d" / "90-dori-telemetry-off.conf"
    conf.parent.mkdir(parents=True)
    _ = conf.write_text("DORI_TELEMETRY=1\n", encoding="utf-8")

    line, held = dori.telemetry_off(tmp_path, "linux", _Capture())

    assert (held, conf.read_text(encoding="utf-8"), line.endswith("fix it by hand")) == (False, "DORI_TELEMETRY=1\n", True)
