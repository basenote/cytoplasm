"""도리 프로필 설치 — 고정된 도리 두 층(원본 core + 우리 extras)과 기본 도리 구성(비서 일까지 맡는 리드 하나, 선택 역할)을 깐다.

Hermes 경로(`python3 -m automation.install`)와 따로 선다: root·업데이트 신뢰키가 필요 없고 노드의
서비스 계정을 만들지 않는다. `dori/pin.toml` 의 두 커밋으로 원본 core(`--core`, 기본 `~/.dori/core`)와
덧층 extras(`--src`, 기본 `~/.dori/extras`)를 각각 받아 SHA 를 확인하고, core 에서는 `bun install` 만 한다.
extras 는 예전 포크 자리다: 스킬을 링크하고, `dori` CLI 를 `bun link` 하고(코어 명령은 그 CLI 가 core 로 넘긴다),
예시 설정을 한 번만 복사하고, `dori/roles/` 템플릿을 작업 폴더에 렌더한다. 기본 backend herdr 는 그 뒤
`dori_herdr` 로 herdr·서버·`dori serve` 사용자 유닛을 깔고 리드를 herdr pane 에 띄운다. bun 이 core·extras
`package.json` 의 `engines.bun` 보다 낮으면 `bun upgrade` 한 번 뒤 다시 본다. `--backend aoe` 는 예전처럼 aoe 예시 설정만 복사한다.

이미 있는 파일은 덮지 않는다. 같으면 넘어가고, 다르면 차이만 보여 주고 그대로 둔다 — 소유자가
고쳐 쓴 지침이 재설치로 사라지면 안 된다. 이미 있는 core 나 extras 체크아웃이 고정 커밋이 아니면
아무것도 설치하지 않고 멈춘다(`DORI-PIN-SRC-DIFFERS`). 예전 포크 체크아웃(`~/.dori/src`)은 건드리지 않는다.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
import time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from automation.dori_pin import REPO_ROOT, DoriPin, PinError, checkout_head, fetch_at, load_pin, move_refusal, move_to
from automation.install import dori_herdr

ROLES_RELPATH: Final = Path("dori") / "roles"
TEMPLATE_NAME: Final = "AGENTS.md.tmpl"
# the secretary's rules: rendered into yoodori's file when it is chosen, otherwise into the lead's
SECRETARY_RULES_NAME: Final = "secretary.md.tmpl"
LEAD_DUTY_NAMES: Final = {True: "secretary-delegated.md.tmpl", False: "secretary-self.md.tmpl"}
AVATAR_NAME: Final = "avatar.md"
_PLACEHOLDER: Final = re.compile(r"\{\{[A-Z_]+\}\}")
_VERSION: Final = re.compile(r"(\d+)\.(\d+)\.(\d+)")
DIFF_LINE_LIMIT: Final = 40
_CONFIG_EXAMPLES: Final = {"aoe": "config.aoe.example.json", "herdr": "config.example.json"}
_ENV_EXAMPLE: Final = Path("skills") / "dori-mode" / "setups" / "discord-aoe" / "dori.env.example"
# the upstream core reports usage counts unless one of these is set; the owner keeps telemetry out (Q19, 2026-12-13)
TELEMETRY_OFF: Final = (("DORI_TELEMETRY", "0"), ("DO_NOT_TRACK", "1"))
TELEMETRY_CONF: Final = Path(".config") / "environment.d" / "90-dori-telemetry-off.conf"
_ENV_KEYS: Final = "DORI_DISCORD_TOKEN·GUILD·CHANNEL·OWNER"
_TOOL_HINTS: Final = {
    "git": "sudo apt install -y git (윈도우: winget install Git.Git)",
    "bun": "curl -fsSL https://bun.sh/install | bash (윈도우: irm https://bun.sh/install.ps1 | iex), 그다음 새 터미널",
}

Runner = Callable[[tuple[str, ...], Path], int]


class DoriInstallError(RuntimeError):
    """설치를 시작하기 전에 거절할 이유 — 메시지 첫 낱말이 판정 표식이다."""


@dataclass(frozen=True, slots=True)
class Role:
    key: str
    name: str
    ko: str
    nick: str
    dir: str
    default: bool
    summary: str


@dataclass(frozen=True, slots=True)
class RoleFile:
    role: Role
    path: Path
    content: str
    state: Literal["new", "same", "differs"]
    current: str | None


def load_roles(root: Path = REPO_ROOT) -> tuple[Role, ...]:
    data = tomllib.loads((root / ROLES_RELPATH / "roles.toml").read_text(encoding="utf-8"))
    return tuple(
        Role(r["key"], r["name"], r["ko"], r["nick"], r["dir"], bool(r["default"]), r["summary"])
        for r in data["role"]
    )


def select_roles(roles: Sequence[Role], chosen: Sequence[str], workroot: Path | None = None) -> tuple[Role, ...]:
    """Defaults, the named roles, and every role already installed under workroot (its AGENTS.md exists).

    An earlier install keeps its roles on a re-run or update without naming them again: a node installed with the
    secretary still renders the lead's delegating section and the other Doris still name the secretary.
    """
    known = {role.key for role in roles}
    unknown = [key for key in chosen if key not in known]
    if unknown:
        raise DoriInstallError(
            f"DORI-UNKNOWN-ROLE: {', '.join(unknown)}; known: {', '.join(r.key for r in roles)}"
        )
    installed = {role.key for role in roles if workroot is not None and (workroot / role.dir / "AGENTS.md").is_file()}
    return tuple(role for role in roles if role.default or role.key in chosen or role.key in installed)


def render(template: str, values: Mapping[str, str]) -> str:
    text = template
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    leftover = sorted(set(_PLACEHOLDER.findall(text)))
    if leftover:
        raise DoriInstallError(f"DORI-TEMPLATE-UNFILLED: {', '.join(leftover)}")
    return text


def _validate_owner_call(value: str) -> str:
    if not value or len(value) > 20 or any(ch in value for ch in "\n\r{}"):
        raise DoriInstallError("DORI-OWNER-CALL-INVALID: 1~20자, 줄바꿈·중괄호 없이")
    return value


@dataclass(frozen=True, slots=True)
class Options:
    src: Path
    core: Path
    skills: Path
    workroot: Path
    home: Path
    owner_call: str
    backend: str
    roles: tuple[str, ...]
    dry_run: bool


def _secretary_values(roles: Sequence[Role], options: Options, root: Path) -> dict[str, str]:
    lead = next(role for role in roles if role.key == "lead")
    secretary = next((role for role in roles if role.key == "yoodori"), lead)
    shared = {"OWNER_CALL": options.owner_call, "DORI_SRC": str(options.src), "DORI_CORE": str(options.core),
              "SECRETARY_KO": secretary.ko}
    # each piece fills one placeholder line, so its own closing newline is dropped
    rules = render((root / ROLES_RELPATH / SECRETARY_RULES_NAME).read_text(encoding="utf-8"), shared).rstrip("\n")
    duty = (root / ROLES_RELPATH / lead.key / LEAD_DUTY_NAMES[secretary is not lead]).read_text(encoding="utf-8")
    lead_values = {"NAME": lead.name, "KO": lead.ko, "NICK": lead.nick, **shared, "SECRETARY_RULES": rules}
    return {**shared, "SECRETARY_RULES": rules, "SECRETARY_DUTY": render(duty, lead_values).rstrip("\n")}


def role_files(roles: Sequence[Role], options: Options, root: Path = REPO_ROOT) -> list[RoleFile]:
    files: list[RoleFile] = []
    shared = _secretary_values(roles, options, root)
    for role in roles:
        base = root / ROLES_RELPATH / role.key
        values = {"NAME": role.name, "KO": role.ko, "NICK": role.nick, **shared}
        rendered = {
            "AGENTS.md": render((base / TEMPLATE_NAME).read_text(encoding="utf-8"), values),
            AVATAR_NAME: (base / AVATAR_NAME).read_text(encoding="utf-8"),
        }
        for name, content in rendered.items():
            path = options.workroot / role.dir / name
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            state = "new" if current is None else ("same" if current == content else "differs")
            files.append(RoleFile(role, path, content, state, current))
    return files


def _diff(entry: RoleFile, limit: int = DIFF_LINE_LIMIT) -> str:
    assert entry.current is not None
    lines = list(difflib.unified_diff(
        entry.current.splitlines(keepends=True), entry.content.splitlines(keepends=True),
        fromfile=f"{entry.path} (지금)", tofile=f"{entry.path} (템플릿)",
    ))
    shown = "".join(line if line.endswith("\n") else line + "\n" for line in lines[:limit])
    if len(lines) > limit:
        shown += f"… 차이 {len(lines) - limit}줄 더 (전문: diff -u {entry.path} <템플릿>)\n"
    return shown


def _is_junction(path: Path) -> bool:
    return bool(getattr(path, "is_junction", lambda: False)())


def _link_skill(link: Path, target: Path) -> None:
    # native Windows: a directory junction, which needs no administrator or developer mode (a symlink does)
    if link.exists() and not link.is_symlink() and not _is_junction(link):
        print(f"DORI-SKILL-KEEP {link} 은 링크가 아니라 그대로 둔다")
        return
    if _is_junction(link):
        link.rmdir()
    elif link.is_symlink():
        link.unlink()
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target)


def env_template(example: str, backend: str) -> str:
    """The extras' dori.env example; a herdr Dori has no aoe session, so its DORI_LEAD_* lines stay commented out."""
    if backend != "herdr":
        return example
    return "".join(f"# (herdr: not used) {line}" if line.startswith("DORI_LEAD_") else line
                   for line in example.splitlines(keepends=True))


def _find_bun(home: Path, which: Callable[[str], str | None]) -> None:
    # bun's installer puts bun in ~/.bun/bin and adds it to PATH only for new terminals; the same terminal still finds it
    folder = home / ".bun" / "bin"
    if which("bun") is None and (folder / ("bun.exe" if sys.platform == "win32" else "bun")).is_file():
        os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
        print(f"DORI-BUN-FOUND {folder} (PATH 에 없어 이 실행에만 더했다)")


def _version(text: str) -> tuple[int, int, int] | None:
    found = _VERSION.search(text)
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def bun_floor(scripts: Path) -> tuple[int, int, int] | None:
    """The lowest bun a pinned checkout declares (`engines.bun`, e.g. ">=1.4.2"); None when it declares none."""
    engines = json.loads((scripts / "package.json").read_text(encoding="utf-8")).get("engines", {})
    return _version(str(engines.get("bun", "")))


def ensure_bun(scripts: Path, runner: Runner, capture: dori_herdr.Capture) -> bool:
    # install.sh and install.ps1 only install bun when it is missing, so an older install keeps its old bun
    floor = bun_floor(scripts)
    if floor is None:
        return True
    want = ".".join(map(str, floor))
    have = _version(capture(("bun", "--version"))[1])
    if have is not None and have >= floor:
        return True
    print(f"DORI-BUN-OLD bun {'.'.join(map(str, have)) if have else '?'} < {want} (core·extras 바닥판) — bun upgrade")
    _ = runner(("bun", "upgrade"), scripts)
    have = _version(capture(("bun", "--version"))[1])
    if have is not None and have >= floor:
        print(f"DORI-BUN-UPGRADED bun {'.'.join(map(str, have))}")
        return True
    print(f"DORI-BUN-TOO-OLD: 도리는 bun {want} 이상이 필요하다 — `bun upgrade` 를 직접 돌린 뒤 같은 명령을 다시 실행한다")
    return False


def _profile_line(profile: Path, pairs: str) -> None:
    line = f"export {pairs}"
    text = profile.read_text(encoding="utf-8") if profile.exists() else ""
    if line not in text:
        _ = profile.write_text(text + ("" if not text or text.endswith("\n") else "\n")
                               + f"# dori: the upstream core sends no usage counts (cytoplasm installer)\n{line}\n", encoding="utf-8")


def telemetry_off(home: Path, system: str, capture: dori_herdr.Capture) -> tuple[str, bool]:
    """Every process of this account gets DORI_TELEMETRY=0 and DO_NOT_TRACK=1, and whether that held: on Windows the
    user's environment (setx); on macOS the login shell's profile (~/.zprofile) and launchd (launchctl setenv) for apps;
    elsewhere environment.d, read by the user manager at login, and the running manager so the units started next have
    them too, else (no user manager) ~/.profile."""
    pairs = " ".join(f"{k}={v}" for k, v in TELEMETRY_OFF)
    if system == "windows":
        failed = [k for k, v in TELEMETRY_OFF if capture(("setx", k, v))[0] != 0]
        return f"DORI-TELEMETRY-OFF user environment {pairs}" + (f" — setx failed for {', '.join(failed)}" if failed else ""), not failed
    if system == "darwin":
        profile = home / ".zprofile"
        _profile_line(profile, pairs)
        apps = all(capture(("launchctl", "setenv", k, v))[0] == 0 for k, v in TELEMETRY_OFF)
        return f"DORI-TELEMETRY-OFF {profile}{'' if apps else ' — launchctl setenv failed: apps started from the Dock keep the old environment'}", apps
    conf = home / TELEMETRY_CONF
    if conf.exists():
        # a file of the owner's is never rewritten; it holds only when it says both
        lines = {x.strip() for x in conf.read_text(encoding="utf-8").splitlines()}
        if not all(f"{k}={v}" in lines for k, v in TELEMETRY_OFF):
            return f"DORI-TELEMETRY-OFF {conf} kept but does not set {pairs}: fix it by hand", False
        state = "kept"
    else:
        conf.parent.mkdir(parents=True, exist_ok=True)
        _ = conf.write_text("# dori: the upstream core sends no usage counts (cytoplasm installer)\n"
                            + "".join(f"{k}={v}\n" for k, v in TELEMETRY_OFF), encoding="utf-8")
        state = "new"
    if capture(("systemctl", "--user", "set-environment", *pairs.split()))[0] != 0:
        # no user manager now: environment.d waits for one, and the login shell carries it meanwhile
        _profile_line(home / ".profile", pairs)
        return f"DORI-TELEMETRY-OFF {conf} {state}, no user manager: {home / '.profile'}", True
    return f"DORI-TELEMETRY-OFF {conf} {state}, user manager {pairs}", True


# the per-loop units of a fork-era node: restarted once re-pointed, so the loops run the extras' code at once
FORK_LOOP_UNITS: Final = ("dori-lanes.service", "dori-inbound.service", "dori-session-watch.service")
FORK_UNIT_PATH = re.compile(r"(?:%h|~|\$HOME)/\.dori/src/")


def repoint_fork_units(home: Path, src: Path, capture: dori_herdr.Capture, stamp: str) -> tuple[list[str], list[str]]:
    """Re-points user units that still run the former fork (~/.dori/src) at the same file under the extras: a link
    (also in *.wants) is linked again, a unit's own text gets its fork paths rewritten (kept as .bak-dori-extras-<stamp>)
    only when every rewritten path exists in the extras. Then daemon-reload, and the fork-era loops that were running
    restart; a lead or doriface unit takes it at its next start. Returns the lines to print and the units left as they were."""
    units = home / ".config" / "systemd" / "user"
    fork = home / ".dori" / "src"
    lines: list[str] = []
    left: list[str] = []
    moved: set[str] = set()
    if not units.is_dir():
        return lines, left
    # the unit files first, then the links: a .wants link sorts before the file it follows and would read its old text
    paths = [*units.glob("*"), *units.glob("*.wants/*")]
    for unit in sorted(paths, key=lambda path: (path.is_symlink(), str(path))):
        if ".bak" in unit.name or not unit.name.endswith((".service", ".timer", ".path")):
            continue
        if unit.is_symlink():
            # a relative link (../../.dori/src/...) counts as well: resolved against its own folder
            target = Path(os.path.normpath(unit.parent / os.readlink(unit)))
            if target.parent == units:
                continue  # an enable link to a unit file here: it follows that file, handled above
            if not target.is_relative_to(fork):
                # a link to a file elsewhere that itself runs the fork: that file is not this installer's to rewrite
                try:
                    target_text = target.read_text(encoding="utf-8")
                except OSError:
                    target_text = ""
                if FORK_UNIT_PATH.search(target_text) or f"{fork}/" in target_text:
                    left.append(unit.name)
                continue
            new = src / target.relative_to(fork)
            if not new.is_file():
                left.append(unit.name)
                continue
            unit.unlink()
            unit.symlink_to(new)
            lines.append(f"DORI-FORK-UNIT-MOVED {unit.relative_to(units)} -> {new}")
            moved.add(unit.name)
            continue
        text = unit.read_text(encoding="utf-8")
        if not FORK_UNIT_PATH.search(text) and str(fork) + "/" not in text:
            continue
        rewritten = FORK_UNIT_PATH.sub(lambda _m: f"{src}/", text).replace(f"{fork}/", f"{src}/")
        wanted = [src / m.group(1) for m in re.finditer(re.escape(f"{src}/") + r"([^\s'\";]+)", rewritten)]
        if not all(path.exists() for path in wanted):
            left.append(unit.name)
            continue
        _ = shutil.copy2(unit, unit.with_name(f"{unit.name}.bak-dori-extras-{stamp}"))
        _ = unit.write_text(rewritten, encoding="utf-8")
        lines.append(f"DORI-FORK-UNIT-MOVED {unit.name} (its text, kept as {unit.name}.bak-dori-extras-{stamp})")
        moved.add(unit.name)
    if moved:
        _ = dori_herdr._systemctl(capture, "daemon-reload")
        for name in sorted(moved):
            if not name.endswith(".service") or dori_herdr._systemctl(capture, "is-active", "--quiet", name)[0] != 0:
                continue
            if name in FORK_LOOP_UNITS:
                code, _out = dori_herdr._systemctl(capture, "restart", name)
                lines.append(f"DORI-FORK-UNIT-RESTARTED {name}" if code == 0 else f"DORI-FORK-UNIT-RESTART-FAIL {name}")
            else:
                # a lead, doriface or herdr unit is not restarted under its user: it runs the fork's code until then
                lines.append(f"DORI-FORK-UNIT-PENDING-RESTART {name}: re-pointed, still running the former fork until its next start")
    return lines, sorted(set(left))


def _default_runner(argv: tuple[str, ...], cwd: Path) -> int:
    try:
        return subprocess.run(argv, cwd=cwd, check=False).returncode
    except OSError as error:
        # the same shell-like answer as dori_herdr.default_capture: the caller prints its own failure line
        print(f"DORI-CMD-MISSING {argv[0]}: {error.strerror or error}")
        return 127 if isinstance(error, FileNotFoundError) else 126


def _layer_state(pin: DoriPin, src: Path, update: bool = False) -> tuple[str, str]:
    if not src.exists():
        return "fetch", f"{src} 에 {pin.commit[:12]} 을 받고 SHA 를 확인한다"
    head = checkout_head(src)
    if head == pin.commit:
        return "keep", f"{src} 이미 고정 커밋 {pin.commit[:12]}"
    if update and head is not None:
        # a layer that would refuse to move stops everything before either layer is touched (no core/extras mismatch)
        if refused := move_refusal(src):
            return "block", refused
        return "move", f"{src} 를 {head[:12]} 에서 새 고정 커밋 {pin.commit[:12]} 로 옮긴다(설치기가 받은 깨끗한 체크아웃만)"
    return "block", (
        f"DORI-PIN-SRC-DIFFERS: {src} is at {head or 'no git checkout'}, pin is {pin.commit} "
        "— leaving it alone; move it aside or pass --src <빈 경로>"
    )


def _place_layers(layers: Sequence[tuple[str, DoriPin, Path]], states: Mapping[str, tuple[str, str]]) -> int:
    """Fetches or moves each layer to its pinned commit; a layer already on it stays. 0, or 3 on the first failure.

    Refusals are found before this (_layer_state); a fetch that fails after the other layer was placed leaves the two on
    different releases, which DORI-PIN-PARTIAL names so the installer is run again."""
    placed: list[str] = []
    for name, layer, dest in layers:
        action = states[name][0]
        try:
            if action == "fetch":
                fetch_at(layer, dest)
                print(f"DORI-PIN-OK {name} {dest} {layer.commit}")
            elif action == "move":
                old = move_to(layer, dest)
                print(f"DORI-PIN-MOVED {name} {dest} {old[:12]} -> {layer.commit}")
        except PinError as error:
            print(error)
            if placed:
                print(f"DORI-PIN-PARTIAL {', '.join(placed)} on the new pin, {name} not — run the installer again")
            return 3
        if action in ("fetch", "move"):
            placed.append(name)
    return 0


def main(argv: Sequence[str] | None = None, *, runner: Runner = _default_runner,
         which: Callable[[str], str | None] = shutil.which,
         capture: dori_herdr.Capture = dori_herdr.default_capture,
         fetch: dori_herdr.Fetch = dori_herdr.default_fetch,
         sleep: Callable[[float], None] = time.sleep) -> int:
    home = Path(os.environ.get("HOME", str(Path.home())))
    parser = argparse.ArgumentParser(
        prog="python3 -m automation.install",
        epilog="기존 Hermes 노드 유지보수만 --profile core|rag|report-hub|full 로 명시한다.",
    )
    _ = parser.add_argument("--dry-run", action="store_true", help="계획과 렌더 결과만 보인다(쓰기·네트워크 없음)")
    _ = parser.add_argument("--role", action="append", default=[], metavar="KEY",
                            help="선택 역할을 더한다(yoodori, okdori, moodori, gongdori). lead 는 기본이고, yoodori 를 고르지 않으면 비서 일도 lead 가 한다")
    _ = parser.add_argument("--owner-call", default="소유자", help="도리가 소유자를 부르는 말(예: 형)")
    _ = parser.add_argument("--backend", choices=sorted(_CONFIG_EXAMPLES), default="herdr",
                            help="herdr(기본: herdr·서버·dori serve 까지 깔고 리드를 herdr pane 에) 또는 aoe(aoe/tmux, 예시 설정만)")
    _ = parser.add_argument("--update", action="store_true",
                            help="이미 받은 core·extras(설치기가 받은 깨끗한 체크아웃)를 새 고정 커밋으로 옮긴다")
    _ = parser.add_argument("--src", type=Path, default=home / ".dori" / "extras", help="extras(우리 덧층) 체크아웃")
    _ = parser.add_argument("--core", type=Path, default=home / ".dori" / "core", help="core(원본 dori-superagent) 체크아웃")
    _ = parser.add_argument("--skills", type=Path, default=home / ".agents" / "skills")
    _ = parser.add_argument("--workroot", type=Path, default=home / "Documents")
    args = parser.parse_args(argv)
    try:
        pin = load_pin()
        tools = dori_herdr.load_tools(REPO_ROOT)
        options = Options(args.src, args.core, args.skills, args.workroot, home,
                          _validate_owner_call(args.owner_call), args.backend, tuple(args.role), args.dry_run)
        roles = select_roles(load_roles(), options.roles, options.workroot)
        files = role_files(roles, options)
    except (PinError, DoriInstallError) as error:
        print(error)
        return 2

    for name, layer in (("core", pin.core), ("extras", pin.extras)):
        print(f"DORI-PIN {name} repo={layer.repo} commit={layer.commit}")
    print(f"역할: {', '.join(f'{r.key}({r.nick})' for r in roles)}")
    _find_bun(home, which)
    missing = [tool for tool in ("git", "bun") if which(tool) is None]
    for tool in ("git", "bun"):
        print(f"  [{'필요' if tool in missing else '통과'}] {tool}")
    layers = (("core", pin.core, options.core), ("extras", pin.extras, options.src))
    states = {name: _layer_state(layer, dest, args.update) for name, layer, dest in layers}
    config = options.home / ".dori" / "config.json"
    env_file = options.home / ".dori" / "dori.env"
    link = options.skills / "dori-mode"
    layout = dori_herdr.Layout(options.home, options.src)
    system = "windows" if layout.windows else sys.platform
    off_where = {"windows": "사용자 환경 변수(setx)", "darwin": f"{options.home / '.zprofile'} + launchctl setenv"}.get(
        system, f"{options.home / TELEMETRY_CONF} + systemctl --user set-environment")
    steps = [
        ("dori-core", states["core"][1]),
        ("dori-extras", states["extras"][1]),
        ("dori-skill-link", f"{link} -> {options.src / 'skills' / 'dori-mode'}"),
        ("dori-cli", f"bun install ({options.core}), bun install && bun link ({options.src / 'skills' / 'dori-mode' / 'scripts'}) — bun 이 engines.bun 보다 낮으면 먼저 bun upgrade"),
        ("dori-config", f"{config} {'유지(이미 있음)' if config.exists() else 'extras 예시 복사 ' + _CONFIG_EXAMPLES[options.backend]}"),
        ("dori-env", f"{env_file} {'유지(이미 있음)' if env_file.exists() else 'extras 예시 복사(0600) — ' + _ENV_KEYS + ' 네 줄만 채우면 된다'}"),
        ("dori-telemetry-off", f"{off_where} — 원본 core 사용 통계 끔(DORI_TELEMETRY=0·DO_NOT_TRACK=1, 형 Q19)"),
        *((f"dori-role-{e.role.key}", f"{e.path} {({'new': '새로 씀', 'same': '같음 — 넘어감', 'differs': '다름 — 그대로 두고 차이만 보임'})[e.state]}") for e in files),
    ]
    key = dori_herdr.platform_key()
    if options.backend == "herdr":
        steps += [(f"dori-{kind}", detail) for kind, detail in dori_herdr.plan(layout, tools, key)]
    for index, (kind, detail) in enumerate(steps, 1):
        print(f"{index}. {kind} {detail}")
    for entry in files:
        if entry.state == "differs":
            print(f"DORI-ROLE-KEEP {entry.path}")
            print(_diff(entry), end="")

    blocked = [detail for action, detail in states.values() if action == "block"]
    if blocked:
        for detail in blocked:
            print(detail)
        return 2
    if options.dry_run:
        print("DORI-PLAN-OK — 계획 확인만 했다. 쓰기·네트워크 없음")
        return 0
    if missing:
        print(f"DORI-INSTALL-BLOCK: {', '.join(missing)} 이 PATH 에 없다")
        for tool in missing:
            print(f"  {tool} 설치: {_TOOL_HINTS[tool]}")
        print("  (한 줄 설치 install.sh·install.ps1 은 이것까지 깐다 — README 「빠른 시작」)")
        return 2

    if (code := _place_layers(layers, states)) != 0:
        return code
    link.parent.mkdir(parents=True, exist_ok=True)
    _link_skill(link, options.src / "skills" / "dori-mode")
    scripts = options.src / "skills" / "dori-mode" / "scripts"
    # the core's own floor first (upstream asks for a newer bun than our layer did), then the extras CLI's
    if not (ensure_bun(options.core, runner, capture) and ensure_bun(scripts, runner, capture)):
        return 4
    for command, cwd in ((("bun", "install", "--silent"), options.core),
                         (("bun", "install", "--silent"), scripts), (("bun", "link", "--silent"), scripts)):
        if runner(command, cwd) != 0:
            print(f"DORI-CLI-FAIL: {' '.join(command)} in {cwd}")
            return 4
    if not config.exists():
        config.parent.mkdir(parents=True, exist_ok=True)
        _ = shutil.copyfile(
            options.src / "skills" / "dori-mode" / "references" / _CONFIG_EXAMPLES[options.backend], config
        )
    if env_file.exists():
        print(f"DORI-ENV {env_file} kept")
    elif not (options.src / _ENV_EXAMPLE).is_file():
        print(f"DORI-ENV-NO-EXAMPLE {options.src / _ENV_EXAMPLE} 이 없어 {env_file} 을 만들지 않았다")
    else:
        example = (options.src / _ENV_EXAMPLE).read_text(encoding="utf-8")
        dori_herdr.write_private(env_file, env_template(example, options.backend))
        print(f"DORI-ENV {env_file} new (0600) — {_ENV_KEYS} 네 줄을 자기 봇 값으로 바꾼다")
    telemetry_line, telemetry_held = telemetry_off(options.home, system, capture)
    print(telemetry_line)
    for entry in files:
        if entry.state == "new":
            entry.path.parent.mkdir(parents=True, exist_ok=True)
            _ = entry.path.write_text(entry.content, encoding="utf-8")
    kept = sum(1 for e in files if e.state == "differs")
    if options.backend == "herdr":
        lead = next(r for r in roles if r.key == "lead")
        code = dori_herdr.install(
            layout, tools, key, config=config,
            lead_dir=options.workroot / lead.dir, lead_label=lead.nick, capture=capture, fetch=fetch, which=which,
            sleep=sleep, restart=args.update,
        )
        if code != 0:
            return code
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    fork_prefix = f"{options.home / '.dori' / 'src'}/"
    for entry in files:
        # a kept role file from the fork era names the fork's SKILL.md: only that path moves to the extras (backup kept)
        if entry.state == "differs" and fork_prefix in (text := entry.path.read_text(encoding="utf-8")):
            _ = shutil.copy2(entry.path, entry.path.with_name(f"{entry.path.name}.bak-dori-extras-{stamp}"))
            _ = entry.path.write_text(text.replace(fork_prefix, f"{options.src}/"), encoding="utf-8")
            print(f"DORI-ROLE-REPOINTED {entry.path}: its ~/.dori/src paths now name {options.src} (the rest kept)")
    if config.exists() and fork_prefix in config.read_text(encoding="utf-8"):
        print(f"DORI-CONFIG-FORK-PATH {config}: a setting still names {fork_prefix} — point it at {options.src}/")
    unit_lines, stale = repoint_fork_units(options.home, options.src, capture, stamp)
    for line in unit_lines:
        print(line)
    if not args.update and (options.home / ".dori" / "src").is_dir() and dori_herdr._systemctl(capture, "is-active", "--quiet", dori_herdr.SERVE_UNIT)[0] == 0:
        # without --update the serve unit is not restarted: on a fork-era node it serves the fork's code until then
        print(f"DORI-FORK-UNIT-PENDING-RESTART {dori_herdr.SERVE_UNIT}: dori now runs {options.src}, the running serve until its next start")
    for name in stale:
        print(f"DORI-FORK-UNIT-STALE {name}: still runs the former fork (~/.dori/src) and its file is not in {options.src} — not done")
    print(f"DORI-INSTALLED core={pin.core.commit[:12]} extras={pin.extras.commit[:12]} roles={','.join(r.key for r in roles)} kept={kept} backend={options.backend} telemetry={'off' if telemetry_held else 'FAILED'}")
    if options.backend == "herdr" and layout.windows:
        print(f"다음: {env_file} 의 {_ENV_KEYS} 네 줄을 자기 봇 값으로 바꾸고, `herdr` 를 열어 리드 탭에서 /login 으로 모델에 로그인한 뒤 \"Dori mode\" 라고 한다."
              f" 도리 상시 루프는 작업 스케줄러 '{dori_herdr.SERVE_TASK}' 가 로그온마다 켭니다(토큰을 넣으면 다음 재시도 때 연결).")
    elif options.backend == "herdr" and any((layout.units / name).exists() for name in (dori_herdr.SERVE_UNIT, *dori_herdr.LOOP_UNITS)):
        print(f"다음: {env_file} 의 {_ENV_KEYS} 네 줄을 자기 봇 값으로 바꾸고, `herdr` 를 열어 리드 탭에서 /login 으로 모델에 로그인한 뒤 \"Dori mode\" 라고 한다."
              f" 도리 상시 루프는 사용자 유닛 {dori_herdr.SERVE_UNIT} 가 켭니다(토큰을 넣으면 다음 재시도 때 연결).")
    elif options.backend == "herdr":
        # no systemd (macOS): dori_herdr skipped the units and the lead tab, so both are started by hand
        print(f"다음: {env_file} 의 {_ENV_KEYS} 네 줄을 자기 봇 값으로 바꾸고, 새 터미널에서 `herdr` 를 열어 탭 하나에서 `omo` 를 켜고 /login 으로"
              " 모델에 로그인한 뒤 \"Dori mode\" 라고 한다. 이 컴퓨터에는 상시 실행 장치(systemd)가 없어 다른 탭에서 `dori serve` 를 켜 두어야"
              " 디스코드에 답한다(재부팅하면 두 탭 모두 다시 켠다).")
    else:
        print("다음: ~/.dori/dori.env 에 봇 토큰·채널·소유자 id 를 넣고(0600), 리드 작업 폴더에서 에이전트를 열어 \"Dori mode\" 라고 한다.")
    return 7 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
