"""도리 고정 커밋 두 줄(`dori/pin.toml` 의 `[core]`·`[extras]`)의 단일 정의 — 읽기·검증·그 커밋으로 받기.

설치기(`automation.install.dori`)와 배포 영수증(`deploy_receipt.render_receipt` 의 `dori_pin`)이
같은 파서를 쓴다. 갈라지면 설치한 커밋과 영수증이 말하는 커밋이 달라진다. 받기·옮기기는 층 하나(`DoriPin`)씩 한다.

받기는 빈 임시 디렉터리에서 그 커밋 하나만 fetch 하고, `git rev-parse HEAD` 가 고정값과 같을
때만 목적지로 rename 한다. 실패하면 임시 디렉터리를 지워 반쯤 받은 트리를 남기지 않는다.
포크의 `install.sh` 는 main 을 그대로 pull 하므로(고정 없음) 여기서 그 단계를 대신한다.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
PIN_RELPATH: Final = Path("dori") / "pin.toml"
SCHEMA: Final = 2
LAYERS: Final = ("core", "extras")
_SHA: Final = re.compile(r"[0-9a-f]{40}")


class PinError(RuntimeError):
    """고정값이 틀렸거나 그 커밋을 받을 수 없다 — 메시지 첫 낱말이 판정 표식이다."""


@dataclass(frozen=True, slots=True)
class DoriPin:
    repo: str
    commit: str

    def as_receipt(self) -> dict[str, str]:
        return {"repo": self.repo, "commit": self.commit}


@dataclass(frozen=True, slots=True)
class DoriPins:
    """The core (upstream dori-superagent) and the extras (our layer over it), each its own pinned commit."""

    core: DoriPin
    extras: DoriPin

    def as_receipt(self) -> dict[str, dict[str, str]]:
        return {"core": self.core.as_receipt(), "extras": self.extras.as_receipt()}


def _layer(data: dict[str, object], name: str) -> DoriPin:
    table = data.get(name)
    if not isinstance(table, dict):
        raise PinError(f"DORI-PIN-INVALID: [{name}] table missing")
    repo, commit = table.get("repo"), table.get("commit")
    if not isinstance(repo, str) or not (repo.startswith("https://") or Path(repo).is_absolute()):
        raise PinError(f"DORI-PIN-INVALID: {name}.repo must be an https URL or an absolute local path")
    if not isinstance(commit, str) or _SHA.fullmatch(commit) is None:
        raise PinError(f"DORI-PIN-INVALID: {name}.commit must be a full 40-hex SHA")
    return DoriPin(repo, commit)


def parse_pin(text: str) -> DoriPins:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise PinError(f"DORI-PIN-INVALID: not TOML ({error})") from error
    if data.get("schema") != SCHEMA:
        raise PinError(f"DORI-PIN-INVALID: schema must be {SCHEMA}")
    return DoriPins(_layer(data, "core"), _layer(data, "extras"))


def load_pin(root: Path = REPO_ROOT) -> DoriPins:
    path = root / PIN_RELPATH
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise PinError(f"DORI-PIN-UNREADABLE: {path} ({error.__class__.__name__})") from error
    return parse_pin(text)


def checkout_head(path: Path) -> str | None:
    if not (path / ".git").exists():
        return None
    result = subprocess.run(
        ("git", "-C", str(path), "rev-parse", "HEAD"), capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _git(cwd: Path, *args: str) -> None:
    result = subprocess.run(("git", *args), cwd=cwd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        tail = (result.stderr.strip().splitlines() or ["no output"])[-1]
        raise PinError(f"DORI-PIN-FETCH-FAIL: git {args[0]} failed ({tail})")


def fetch_at(pin: DoriPin, dest: Path) -> None:
    """`dest` 에 고정 커밋 하나만 받는다. `dest` 가 이미 있으면 건드리지 않는다."""
    if dest.exists():
        raise PinError(f"DORI-PIN-DEST-EXISTS: {dest}")
    created = [parent for parent in dest.parents if not parent.exists()]
    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{dest.name}-pin-", dir=dest.parent))
    try:
        _git(staging, "init", "--quiet")
        _git(staging, "remote", "add", "origin", pin.repo)
        _git(staging, "fetch", "--quiet", "--depth", "1", "origin", pin.commit)
        _git(staging, "checkout", "--quiet", "--detach", "FETCH_HEAD")
        head = checkout_head(staging)
        if head != pin.commit:
            raise PinError(f"DORI-PIN-MISMATCH: want {pin.commit} got {head}")
        staging.rename(dest)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        for parent in created:
            try:
                parent.rmdir()
            except OSError:
                break
        raise


def move_refusal(src: Path) -> str | None:
    """Why `move_to` would leave this checkout alone (on a branch, tracked edits), or None: checked before any layer moves."""
    branch = subprocess.run(
        ("git", "-C", str(src), "symbolic-ref", "--quiet", "--short", "HEAD"), capture_output=True, text=True, check=False
    ).stdout.strip()
    if branch:
        return f"DORI-PIN-UPDATE-REFUSED: {src} is on branch {branch}, not an installer checkout — leaving it alone"
    edits = subprocess.run(
        ("git", "-C", str(src), "status", "--porcelain", "--untracked-files=no"), capture_output=True, text=True, check=False
    )
    if edits.returncode != 0 or edits.stdout.strip():
        return f"DORI-PIN-UPDATE-REFUSED: {src} has local changes — leaving it alone"
    return None


def move_to(pin: DoriPin, src: Path) -> str:
    """Moves a checkout this installer made (detached, no local edits) to the pinned commit; returns its old HEAD.

    Only an installer-made checkout moves: `fetch_at` always leaves it detached, so a checkout on a branch is one
    somebody works in and is refused, as is one with tracked edits. The commit is fetched from the pin's own repo.
    """
    old = checkout_head(src)
    if old is None:
        raise PinError(f"DORI-PIN-UPDATE-REFUSED: {src} is not a git checkout")
    if old == pin.commit:
        return old
    if refused := move_refusal(src):
        raise PinError(refused)
    _git(src, "fetch", "--quiet", "--depth", "1", pin.repo, pin.commit)
    _git(src, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    head = checkout_head(src)
    if head != pin.commit:
        raise PinError(f"DORI-PIN-MISMATCH: want {pin.commit} got {head}")
    return old


def _rehearse(pins: DoriPins) -> int:
    """The release's install and update path for new pins, writing nothing outside a temp folder."""
    with tempfile.TemporaryDirectory(prefix="dori-pin-rehearse-") as folder:
        core, extras = Path(folder) / "core", Path(folder) / "extras"
        for name, pin, dest in (("core", pins.core, core), ("extras", pins.extras, extras)):
            try:
                fetch_at(pin, dest)
            except (PinError, OSError, subprocess.SubprocessError) as error:
                print(f"DORI-PIN-REHEARSE-FAIL step=fetch-{name} {error}", file=sys.stderr)
                return 1
        dry = subprocess.run(
            (sys.executable, "-B", "-m", "automation.install.dori", "--dry-run", "--src", str(extras), "--core", str(core)),
            cwd=REPO_ROOT, capture_output=True, text=True, check=False, timeout=300,
        )
        if dry.returncode:
            print(f"DORI-PIN-REHEARSE-FAIL step=install-dry-run rc={dry.returncode}", file=sys.stderr)
            return 1
    print(f"DORI-PIN-REHEARSE-OK core={pins.core.commit[:12]} extras={pins.extras.commit[:12]}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m automation.dori_pin")
    sub = parser.add_subparsers(dest="command", required=True)
    _ = sub.add_parser("show", help="print the pinned core and extras commits")
    verify = sub.add_parser("verify", help="does a checkout sit exactly on its layer's pinned commit")
    _ = verify.add_argument("--checkout", type=Path, required=True)
    _ = verify.add_argument("--layer", choices=LAYERS, default="extras")
    _ = sub.add_parser("rehearse", help="fetch both pinned commits into a temporary folder and dry-run the installer on them")
    args = parser.parse_args(argv)
    try:
        pins = load_pin()
    except PinError as error:
        print(error, file=sys.stderr)
        return 2
    if args.command == "show":
        for name in LAYERS:
            pin = getattr(pins, name)
            print(f"DORI-PIN {name} repo={pin.repo} commit={pin.commit}")
        return 0
    if args.command == "rehearse":
        return _rehearse(pins)
    pin = getattr(pins, args.layer)
    head = checkout_head(args.checkout)
    if head != pin.commit:
        print(f"DORI-PIN-MISMATCH: {args.checkout} is at {head or 'no checkout'}, {args.layer} pin is {pin.commit}")
        return 1
    print(f"DORI-PIN-OK {args.layer} {args.checkout} {pin.commit}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
