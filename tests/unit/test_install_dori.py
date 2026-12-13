"""도리 프로필 설치기 — 고정 포크와 기본 도리 구성을 깔되, 이미 있는 것은 덮지 않는다.

다른 설치자가 cytoplasm 을 받아 "도리"를 고르면 리드 하나가 비서 일까지 맡아 깔리고, 소유자의 기존 도리
폴더는 재설치로 바뀌지 않아야 한다. 포크는 로컬 git 저장소가 대신하고, bun 은 기록만 하는
가짜 runner 가 대신한다(네트워크·실제 bun link 없음).
"""
from __future__ import annotations

import hashlib
import subprocess
from functools import partial
from pathlib import Path

import pytest

from automation import public_gate
from automation.dori_pin import DoriPin, DoriPins
from automation.install import dori
from automation.install.entrypoint import main as public_install

_GIT_ENV = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")
_COMMON_HEAD = "Square avatar, centered, circle-crop safe"


def _commit(origin: Path) -> DoriPin:
    _ = subprocess.run(("git", "init", "--quiet", "-b", "main", str(origin)), check=True)
    _ = subprocess.run(("git", "-C", str(origin), "add", "."), check=True)
    _ = subprocess.run(("git", *_GIT_ENV, "-C", str(origin), "commit", "--quiet", "-m", origin.name), check=True)
    sha = subprocess.run(
        ("git", "-C", str(origin), "rev-parse", "HEAD"), check=True, capture_output=True, text=True
    ).stdout.strip()
    return DoriPin(str(origin), sha)


def _core(tmp_path: Path) -> DoriPin:
    # the upstream core: its CLI and package.json at the root
    origin = tmp_path / "core"
    (origin / "src").mkdir(parents=True)
    (origin / "package.json").write_text("{}\n", encoding="utf-8")
    (origin / "src" / "cli.ts").write_text("// core\n", encoding="utf-8")
    return _commit(origin)


def _fork(tmp_path: Path) -> DoriPins:
    # the extras layer, in the old fork's layout, beside a core
    origin = tmp_path / "extras"
    scripts = origin / "skills" / "dori-mode" / "scripts"
    references = origin / "skills" / "dori-mode" / "references"
    scripts.mkdir(parents=True)
    references.mkdir(parents=True)
    (scripts / "package.json").write_text("{}\n", encoding="utf-8")
    (references / "config.aoe.example.json").write_text('{"backend": "aoe"}\n', encoding="utf-8")
    (references / "config.example.json").write_text('{"backend": "herdr"}\n', encoding="utf-8")
    return DoriPins(_core(tmp_path), _commit(origin))


class _Runner:
    def __init__(self) -> None:
        self.calls: list[tuple[tuple[str, ...], Path]] = []

    def __call__(self, argv: tuple[str, ...], cwd: Path) -> int:
        self.calls.append((argv, cwd))
        return 0


def _fake_fetch(url: str, dest: Path) -> None:
    _ = dest.write_bytes(url.encode())


def _no_systemd(argv: tuple[str, ...]) -> tuple[int, str]:
    # no user manager here: the herdr steps stop after the binaries (dori_herdr's own tests drive the units)
    return (1, "") if argv[:3] == ("systemctl", "--user", "show-environment") else (0, "")


_FAKES = {"capture": _no_systemd, "fetch": _fake_fetch, "sleep": lambda _s: None}


def _run(home: Path, *extra: str, runner: _Runner | None = None) -> int:
    return dori.main(
        ("--src", str(home / ".dori" / "extras"), "--core", str(home / ".dori" / "core"), "--skills", str(home / ".agents" / "skills"),
         "--workroot", str(home / "Documents"), *extra),
        runner=runner or _Runner(), which=lambda tool: f"/usr/bin/{tool}", **_FAKES,
    )


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    real = dori.dori_herdr.load_tools(Path(dori.REPO_ROOT))
    fake = {k: dori.dori_herdr.Asset(f"https://example.invalid/{k}", hashlib.sha256(f"https://example.invalid/{k}".encode()).hexdigest())
            for k in ("linux-x86_64",)}
    monkeypatch.setattr(dori.dori_herdr, "load_tools", lambda _root: dori.dori_herdr.Tools(real.herdr_version, fake))
    monkeypatch.setattr(dori.dori_herdr, "platform_key", lambda: "linux-x86_64")
    return path


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_the_dry_run_plans_the_lead_alone_and_writes_nothing(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(home, "--dry-run") == 0

    out = capsys.readouterr().out
    assert "DORI-PIN core repo=" in out and "DORI-PIN extras repo=" in out and "DORI-PLAN-OK" in out
    assert "역할: lead(짱돌)" in out.splitlines()
    assert "dori-role-yoodori" not in out and "okdori" not in out and "moodori" not in out
    assert _tree(home) == []


def test_optional_roles_are_added_only_when_named(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(home, "--dry-run", "--role", "yoodori", "--role", "okdori", "--role", "moodori", "--role", "gongdori") == 0
    assert "lead(짱돌), yoodori(유돌), okdori(옥돌), moodori(무돌), gongdori(공돌)" in capsys.readouterr().out

    assert _run(home, "--dry-run", "--role", "nope") == 2
    assert "DORI-UNKNOWN-ROLE: nope" in capsys.readouterr().out


def test_every_role_renders_completely_and_carries_no_personal_value(home: Path) -> None:
    options = dori.Options(home / ".dori" / "extras", home / ".dori" / "core", home / "s", home / "Documents", home, "형", "aoe", (), True)
    roles = dori.load_roles()
    files = dori.role_files(roles, options)
    repo = Path(dori.REPO_ROOT)
    denylist = public_gate.resolve_denylist(repo, None)

    assert {r.key for r in roles} == {"lead", "yoodori", "okdori", "moodori", "gongdori"}
    assert {p.name for p in (repo / "dori" / "roles").iterdir() if p.is_dir()} == {r.key for r in roles}
    for entry in files:
        assert "{{" not in entry.content, entry.path
        assert public_gate.scan_text(str(entry.path), entry.content, denylist) == [], entry.path
        if entry.path.name == "AGENTS.md":
            assert "형" in entry.content and entry.role.name in entry.content


def _rendered(home: Path, *chosen: str, owner: str = "형") -> dict[str, str]:
    options = dori.Options(home / ".dori" / "extras", home / ".dori" / "core", home / "s", home / "Documents", home, owner, "aoe", chosen, True)
    files = dori.role_files(dori.select_roles(dori.load_roles(), options.roles, options.workroot), options)
    return {e.path.relative_to(home / "Documents").as_posix(): e.content for e in files}


_SECRETARY_COMMANDS = ("mail-compose", "calendar-request", "mail-sync", "day-summary", "automation.effect_request")


def test_the_default_lead_alone_carries_the_secretary_commands(home: Path) -> None:
    files = _rendered(home)

    assert set(files) == {"zzangdori/AGENTS.md", "zzangdori/avatar.md"}
    for command in _SECRETARY_COMMANDS:
        assert command in files["zzangdori/AGENTS.md"], command


def test_choosing_the_secretary_moves_its_commands_out_of_the_lead(home: Path) -> None:
    files = _rendered(home, "yoodori", "moodori", "gongdori")

    for command in _SECRETARY_COMMANDS:
        assert command not in files["zzangdori/AGENTS.md"], command
        assert command in files["yoodori/AGENTS.md"], command
    assert "유도리" in files["moodori/AGENTS.md"] and "유도리" in files["gongdori/AGENTS.md"]


def test_without_the_secretary_the_other_doris_hand_its_work_to_the_lead(home: Path) -> None:
    files = _rendered(home, "moodori", "gongdori")

    for name in ("moodori/AGENTS.md", "gongdori/AGENTS.md"):
        assert "짱도리" in files[name] and "유도리" not in files[name], name


def test_the_lead_calls_the_owner_by_the_chosen_word_in_every_secretary_line(home: Path) -> None:
    lead = _rendered(home, owner="소유자")["zzangdori/AGENTS.md"]

    assert not [word for word in ("형 메시지", "형 글", "형에게") if word in lead]


def test_an_installed_secretary_stays_chosen_on_a_rerun(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for path, content in _rendered(home, "yoodori").items():
        target = home / "Documents" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        _ = target.write_text(content, encoding="utf-8")

    assert _run(home, "--dry-run", "--owner-call", "형", "--role", "moodori") == 0

    out = capsys.readouterr().out
    assert "역할: lead(짱돌), yoodori(유돌), moodori(무돌)" in out.splitlines()
    assert "DORI-ROLE-KEEP" not in out
    assert "유도리" in _rendered(home, "moodori")["moodori/AGENTS.md"]


def test_the_five_avatars_share_one_family_header() -> None:
    heads = set()
    for key in ("lead", "yoodori", "okdori", "moodori", "gongdori"):
        text = (Path(dori.REPO_ROOT) / "dori" / "roles" / key / "avatar.md").read_text(encoding="utf-8")
        prompt = text.split("```text\n", 1)[1].split("\n```", 1)[0]
        assert prompt.startswith(_COMMON_HEAD)
        heads.add(prompt.split("This brother:", 1)[0].rstrip())
    assert len(heads) == 1


def test_apply_installs_both_pinned_layers_and_the_default_roles(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pins = _fork(tmp_path)
    monkeypatch.setattr(dori, "load_pin", lambda: pins)
    runner = _Runner()

    assert _run(home, "--owner-call", "형", runner=runner) == 0

    src, core = home / ".dori" / "extras", home / ".dori" / "core"
    def head(path: Path) -> str:
        return subprocess.run(("git", "-C", str(path), "rev-parse", "HEAD"), capture_output=True, text=True).stdout.strip()
    assert (head(core), head(src)) == (pins.core.commit, pins.extras.commit)
    assert (home / ".agents" / "skills" / "dori-mode").resolve() == (src / "skills" / "dori-mode").resolve()
    scripts = src / "skills" / "dori-mode" / "scripts"
    assert runner.calls == [(("bun", "install", "--silent"), core), (("bun", "install", "--silent"), scripts),
                            (("bun", "link", "--silent"), scripts)]
    assert (home / ".dori" / "config.json").read_text(encoding="utf-8") == '{"backend": "herdr"}\n'
    assert (home / ".local" / "lib" / "herdr" / "herdr").is_file()
    assert not (home / ".local" / "bin" / "ttyd").exists()
    assert (home / "Documents" / "zzangdori" / "AGENTS.md").is_file()
    assert not (home / "Documents" / "yoodori").exists()
    assert not (home / "Documents" / "okdori").exists()
    assert "DORI-INSTALLED" in capsys.readouterr().out


def test_an_existing_agents_file_keeps_its_bytes_and_shows_the_difference(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(dori, "load_pin", lambda: _fork(tmp_path))
    mine = home / "Documents" / "zzangdori" / "AGENTS.md"
    mine.parent.mkdir(parents=True)
    _ = mine.write_text("# 내 리드 지침\n- 이 줄은 내가 썼다\n", encoding="utf-8")
    before = hashlib.sha256(mine.read_bytes()).hexdigest()

    assert _run(home) == 0

    out = capsys.readouterr().out
    assert hashlib.sha256(mine.read_bytes()).hexdigest() == before
    assert f"DORI-ROLE-KEEP {mine}" in out
    assert "-- 이 줄은 내가 썼다" in out
    assert "kept=1" in out


def test_an_extras_checkout_on_another_commit_blocks_everything(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pins = _fork(tmp_path)
    monkeypatch.setattr(dori, "load_pin", lambda: DoriPins(pins.core, DoriPin(pins.extras.repo, "1" * 40)))
    src = home / ".dori" / "extras"
    _ = subprocess.run(("git", "clone", "--quiet", pins.extras.repo, str(src)), check=True)
    runner = _Runner()

    assert _run(home, runner=runner) == 2

    assert "DORI-PIN-SRC-DIFFERS" in capsys.readouterr().out
    assert runner.calls == []
    assert not (home / "Documents").exists()


def test_a_wrong_pin_stops_before_anything_is_installed(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pins = _fork(tmp_path)
    monkeypatch.setattr(dori, "load_pin", lambda: DoriPins(DoriPin(pins.core.repo, "0" * 40), pins.extras))
    runner = _Runner()

    assert _run(home, runner=runner) == 3

    out = capsys.readouterr().out
    assert sum(1 for line in out.splitlines() if line.startswith("DORI-PIN-FETCH-FAIL")) == 1
    assert not (home / ".dori").exists()
    assert runner.calls == []
    assert not (home / "Documents").exists()


def test_default_install_preserves_existing_node_and_dori_state(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the stopped node has paused jobs; Dori is already configured locally.
    pin = _fork(tmp_path)
    monkeypatch.setattr(dori, "load_pin", lambda: pin)
    runner = _Runner()
    monkeypatch.setattr(
        dori, "main", partial(dori.main, runner=runner, which=lambda tool: f"/usr/bin/{tool}", **_FAKES),
    )
    existing = {
        ".hermes/cron/jobs.json": '{"jobs": [{"id": "old-job", "state": "paused"}]}\n',
        ".hermes/gateway-stopped-by-release": "stopped",
        ".hermes/config.yaml": "model:\n  provider: preserved\n",
        ".dori/config.json": '{"backend": "herdr", "local": true}\n',
        "Documents/yoodori/AGENTS.md": "# Locally customized secretary\n",
    }
    for name, content in existing.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    # When: apply, not just dry-run, through the public default entrypoint.
    result = public_install(())
    # Then
    assert result == 0
    assert {name: (home / name).read_text(encoding="utf-8") for name in existing} == existing
    assert (home / "Documents/zzangdori/AGENTS.md").is_file()
    assert all(command[0] == "bun" for command, _cwd in runner.calls)


@pytest.mark.parametrize(("versions", "ok"), [(["1.3.1\n", "1.4.5\n"], True), (["1.3.1\n", "1.3.1\n"], False)])
def test_a_bun_below_the_forks_floor_is_upgraded_once_or_the_install_stops(
    tmp_path: Path, versions: list[str], ok: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = (tmp_path / "package.json").write_text('{"engines": {"bun": ">=1.4.2"}}\n', encoding="utf-8")
    answers = iter(versions)
    runner = _Runner()

    assert dori.ensure_bun(tmp_path, runner, lambda _argv: (0, next(answers))) is ok

    out = capsys.readouterr().out
    assert [argv for argv, _ in runner.calls] == [("bun", "upgrade")]
    assert "DORI-BUN-OLD bun 1.3.1 < 1.4.2" in out
    assert ("DORI-BUN-UPGRADED bun 1.4.5" in out) is ok and ("DORI-BUN-TOO-OLD" in out) is not ok


def test_a_bun_at_the_floor_or_a_fork_without_one_is_left_as_it_is(tmp_path: Path) -> None:
    runner = _Runner()
    _ = (tmp_path / "package.json").write_text('{"engines": {"bun": ">=1.4.2"}}\n', encoding="utf-8")
    assert dori.ensure_bun(tmp_path, runner, lambda _argv: (0, "1.4.2\n"))
    _ = (tmp_path / "package.json").write_text("{}\n", encoding="utf-8")
    assert dori.ensure_bun(tmp_path, runner, lambda _argv: (0, "1.0.0\n"))
    assert runner.calls == []


def test_the_old_fork_checkout_is_left_alone(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a node installed from the fork, at ~/.dori/src
    old = home / ".dori" / "src" / "mine.txt"
    old.parent.mkdir(parents=True)
    _ = old.write_text("fork\n", encoding="utf-8")
    monkeypatch.setattr(dori, "load_pin", lambda: _fork(tmp_path))
    # When
    assert _run(home) == 0
    # Then
    assert old.read_text(encoding="utf-8") == "fork\n"
    assert (home / ".dori" / "core" / "src" / "cli.ts").is_file()
