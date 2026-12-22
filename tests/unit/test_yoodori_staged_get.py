"""``staged-get <name>`` gives YooDori a staged file's bytes back, read-only (issue #348).

A received hwpx form has to be filled on YooDori's own host; ``mail-attachment`` only stages it on
the node. Only a plain file directly in staging leaves, under the name rule ``stage`` uses.
"""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from automation.yoodori_gate import yoodori_read_gate as gate
from automation.yoodori_gate import yoodori_request_runtime as runtime


@pytest.fixture
def staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / ".local/share/yoodori-staging"
    root.mkdir(parents=True, mode=0o700)
    monkeypatch.setattr(gate, "HOME", tmp_path)
    monkeypatch.setattr(gate, "STAGING", root)
    def no_child(*_args: object, **_kwargs: object) -> None:
        pytest.fail("staged-get spawned a process")
    monkeypatch.setattr(gate.subprocess, "run", no_child)
    return root


def _gate(monkeypatch: pytest.MonkeyPatch, command: str) -> tuple[int, bytes, list[str]]:
    """Run the forced command once; returns rc, stdout bytes and the gate log names."""
    out = io.BytesIO()
    logged: list[str] = []
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
    monkeypatch.setattr(gate.sys, "stdout", SimpleNamespace(buffer=out, flush=lambda: None))
    monkeypatch.setattr(gate, "_log", lambda name, *_: logged.append(name))
    return gate.main(), out.getvalue(), logged


def test_staged_get_streams_the_mail_attachment_bytes_with_its_digest(
    staging: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a received form, staged the way mail-attachment names it (with its original-name sidecar).
    data = bytes(range(256)) * 300
    (staging / "mail-1234-1.hwpx").write_bytes(data)
    (staging / "mail-1234-1.hwpx.name").write_text("신청서.hwpx", encoding="utf-8")
    digest = hashlib.sha256(data).hexdigest()
    # When
    rc, out, logged = _gate(monkeypatch, "staged-get mail-1234-1.hwpx")
    # Then: the exact bytes on stdout, the digest line on stderr, only name, size and digest in the log.
    assert (rc, out) == (0, data)
    assert capsys.readouterr().err == f"STAGED-GET mail-1234-1.hwpx sha256={digest} bytes={len(data)}\n"
    assert logged == [f"staged-get mail-1234-1.hwpx bytes={len(data)} sha256={digest}"]


def test_staged_get_returns_what_stage_uploaded(staging: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a file YooDori uploaded with stage.
    data = b"\x00\xffform"
    monkeypatch.setattr(gate.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(data)))
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "stage filled.hwpx")
    monkeypatch.setattr(gate, "_log", lambda *_: None)
    assert gate.main() == 0
    # When
    rc, out, _logged = _gate(monkeypatch, "staged-get filled.hwpx")
    # Then
    assert (rc, out) == (0, data)


@pytest.mark.parametrize("command", [
    "staged-get ../x", "staged-get a/b", "staged-get /etc/passwd", "staged-get ''",
    "staged-get .upload-x", "staged-get", "staged-get a b",
])
def test_staged_get_refuses_a_name_that_is_not_one_plain_staged_name(
    staging: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str,
) -> None:
    # Given: a file that exists, so only the name rule can refuse.
    (staging / ".upload-x").write_bytes(b"partial")
    # When
    rc, out, logged = _gate(monkeypatch, command)
    # Then
    assert (rc, out, logged) == (2, b"", ["refused"])
    assert capsys.readouterr().err.startswith("YOODORI-GATE-REFUSED ")


def _symlink(staging: Path) -> None:
    secret = staging.parent / "secret.txt"
    secret.write_bytes(b"outside staging")
    (staging / "x.txt").symlink_to(secret)


def _directory(staging: Path) -> None:
    (staging / "x.txt").mkdir()


def _fifo(staging: Path) -> None:
    os.mkfifo(staging / "x.txt")


def _oversize(staging: Path) -> None:
    with (staging / "x.txt").open("wb") as handle:
        handle.truncate(runtime.MAX_STAGE_BYTES + 1)


@pytest.mark.parametrize(("plant", "reason"), [
    (lambda _staging: None, "no such staged file"),
    (_symlink, "staged file must be a plain file, not a link"),
    (_directory, "staged file must be a plain file, not a link"),
    (_fifo, "staged file must be a plain file, not a link"),
    (_oversize, "staged file exceeds 256 MiB"),
])
def test_staged_get_refuses_anything_but_a_plain_file_within_the_cap(
    staging: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    plant: object, reason: str,
) -> None:
    # Given
    plant(staging)  # type: ignore[operator]
    # When
    rc, out, logged = _gate(monkeypatch, "staged-get x.txt")
    # Then: nothing leaves and the log keeps the bare command name.
    assert (rc, out, logged) == (2, b"", ["staged-get"])
    assert capsys.readouterr().err == f"YOODORI-GATE-REFUSED {reason}\n"


def test_staged_get_refuses_a_symlinked_staging_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: staging itself points elsewhere.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "x.txt").write_bytes(b"outside staging")
    link = tmp_path / "staging"
    link.symlink_to(elsewhere)
    monkeypatch.setattr(gate, "STAGING", link)
    # When
    rc, out, _logged = _gate(monkeypatch, "staged-get x.txt")
    # Then
    assert (rc, out) == (2, b"")
    assert capsys.readouterr().err == "YOODORI-GATE-REFUSED staging directory must not be a symlink\n"
