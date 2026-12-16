"""doctor 의 관측 절반 — 이 계정의 연결·승인 상태를 읽기만 한다.

비밀 값은 들고 나오지 않는다: `~/.env.secrets` 는 "비어 있지 않은 키 이름" 집합으로만,
경로 설정은 "그 경로가 있다/없다"로만 옮긴다. Discord 토큰만 온라인 검사 동안 메모리에서
쓰이고 Facts 에는 실리지 않는다. `online=True`일 때만 `gws auth status`와 Discord GET을
검사한다. 명시적 Google 게이트 표식이 있으면 gws 대신 루프백 jobs 토큰을 확인하며 값은 버린다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, TypeAlias

from automation.deploy_declarations import all_declarations
from automation.doctor.cron_env import Gap
from automation.doctor.cron_env import observe as observe_cron_env
from automation.doctor.google import GWS_FILES as GWS_FILES, GwsStatus as GwsStatus
from automation.doctor.google import gate_status, legacy_status as _gws_status
from automation.google_gate.mode import enabled as google_gate_enabled
from automation.install.checks import CheckResult, Status
from automation.watcher_manifest import ManifestError
from automation.interop import free_response

if TYPE_CHECKING:
    from automation.install.discord_check import Fetch

Role: TypeAlias = Literal["agent", "peer"]
Run: TypeAlias = Callable[[tuple[str, ...], Mapping[str, str]], tuple[int, str]]
DiscordProbe: TypeAlias = Callable[[str, Path | None], tuple[CheckResult, ...] | str]
#: 검사 요청 하나라도 discord.com 에 닿지 못했다 — 봇이 아니라 이 PC 의 네트워크·이름 찾기가 잠깐 끊긴 것일 수 있다.
DISCORD_UNREACHABLE: Final = "discord.com 에 닿지 못했다(네트워크·이름 찾기)"

TOKEN_KEY: Final = "DISCORD_BOT_TOKEN"
DRIVE_KEY: Final = "DRIVE_PUBLISH_ENABLED"
PATH_KEYS: Final = ("SPEECHTOTEXT_WHISPER_BIN", "SPEECHTOTEXT_WHISPER_MODEL")
_REPO: Final = Path(__file__).resolve().parents[2]
_ERROR_LIMIT: Final = 120
#: Hermes 가 자격 하나를 쉬게 하는 가장 긴 기본 쿨다운(429·기타 = 1시간). 공급자가 재개 시각을 주면 그것이 이긴다.
HERMES_MAX_COOLDOWN_SECONDS: Final = 60 * 60
_LONG_TOKEN: Final = re.compile(r"Bearer\s+\S+|[A-Za-z0-9_\-]{24,}")


@dataclass(frozen=True, slots=True)
class CronJob:
    name: str
    script: str
    enabled: bool
    paused: bool
    last_status: str
    failure_streak: int
    last_error: str
    state: str = ""


@dataclass(frozen=True, slots=True)
class TimerJob:
    """`runner=systemd` 로 옮긴 잡 하나 — 타이머 상태와 러너가 남긴 마지막 결과(`automation/cron_timer_run.py`)."""

    name: str
    timer: str
    last_status: str
    failure_streak: int
    last_error: str
    #: 이어진 실패가 전부 느린 바깥 사이트이고 아직 그 유예 안이다(`cron_timer_run.slow_site_held`).
    slow_held: bool = False


@dataclass(frozen=True, slots=True)
class JobCheck:
    name: str
    status: Status
    detail: str


@dataclass(frozen=True, slots=True)
class Facts:
    account: str
    role: Role
    home: Path
    gateway_unit: str
    hermes: bool
    gateway: str
    auth: Mapping[str, tuple[str, ...]] | None
    model_provider: str
    custom_providers: frozenset[str]
    fallback: tuple[str, ...]
    secret_names: frozenset[str] | None
    drive_publish: bool
    paths: Mapping[str, bool]
    interop: frozenset[str] | None
    gws_installed: bool
    gws_files: frozenset[str]
    gws: GwsStatus | str | None
    cron: tuple[CronJob, ...] | None
    discord: tuple[CheckResult, ...] | str | None
    model_default: str = ""
    fallback_models: tuple[str, ...] = ()
    agent_chat_channel: str = ""
    discord_channels: tuple[tuple[str, ...], tuple[str, ...]] | None = ((), ())
    cron_env: tuple[tuple[Gap, ...], int] | str | None = None
    #: 공급자별로 `exhausted`(일시 쿨다운) 자격이 다시 쓰이기까지 남은 초 — 가장 늦은 것. 알 수 없으면 None.
    cooldowns: Mapping[str, float | None] | None = None
    timers: tuple[TimerJob, ...] = ()
    gateway_stopped_by_release: bool = False
    hermes_retired: bool = False
    channel_override: bool = False
    notice_bot_override: bool = False
    omo_relay: str = ""
    legacy_services: tuple[tuple[str, str], ...] = ()
    job_checks: tuple[JobCheck, ...] = ()
    google_gate: bool = False
    #: None: no ``gate_receipt_public_key`` in interop (no card releases here); "": /usr/bin/openssl verifies Ed25519
    #: release-ask receipts; else why it cannot (``release_command.openssl_ed25519_error``).
    release_receipt_openssl: str | None = None


def mask(text: str) -> str:
    """한 줄로 접고 토큰처럼 긴 문자열을 가린다 — 오류 문구가 통지로 나가기 때문이다."""
    line = " ".join(text.split())
    return _LONG_TOKEN.sub("<masked>", line)[:_ERROR_LIMIT]


def _run(argv: tuple[str, ...], extra: Mapping[str, str]) -> tuple[int, str]:
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, read-only status commands
            argv, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env={**os.environ, **extra}, timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, type(error).__name__
    return done.returncode, done.stdout


def _reached(fetch: Fetch) -> tuple[Fetch, list[str]]:
    """`fetch` 를 감싸 discord.com 에 닿지 못한 요청(transport_error)을 모은다."""
    missed: list[str] = []

    def watched(path: str):  # noqa: ANN202 - same shape as `fetch`
        response = fetch(path)
        if response.transport_error is not None:
            missed.append(path)
        return response

    return watched, missed


def _discord_probe(token: str, config: Path | None) -> tuple[CheckResult, ...] | str:
    from automation.install import discord_check as checks

    fetch, missed = _reached(checks._urllib_fetch(token))
    results = checks.run_checks(fetch, checks.load_channel_ids(config, {}))
    return DISCORD_UNREACHABLE if missed else results

def _yoodori_probe(token: str, config: Path | None, channel: str) -> tuple[CheckResult, ...] | str:
    """Use the deployed sender's channel, not the retired Hermes channel list."""
    from automation.install import discord_check as checks
    from automation.install.checks import Status

    fetch, missed = _reached(checks._urllib_fetch(token))
    result = checks.evaluate_token(fetch("/users/@me"))
    if missed:
        return DISCORD_UNREACHABLE
    if result.status is Status.FAIL:
        return (result,)
    # Q236: release and supply-chain cards follow this same sender-bot channel.
    results = [result, checks.evaluate_intents(fetch("/applications/@me"))]
    for role, key, value in (
        ("yoodori", "agent_chat_channel_id", channel),
        ("approvals", "personal_approvals_channel_id", channel),
    ):
        requirement = checks.ChannelRequirement(role, role, key, "짱돌 대화·통지 또는 릴리스 승인")
        channel_id = value if isinstance(value, str) and value else None
        response = fetch(f"/channels/{channel_id}") if channel_id else None
        history = fetch(f"/channels/{channel_id}/messages?limit=1") if response and response.status == 200 else None
        results.append(checks.evaluate_channel(requirement, channel_id, response, history))
    return DISCORD_UNREACHABLE if missed else tuple(results)


def _json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_env_file(path: Path) -> dict[str, str] | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line.removeprefix("export ").lstrip()
        key, separator, value = line.partition("=")
        if separator and key and not key.startswith("#"):
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _epoch(value: object) -> float | None:
    """Hermes 가 쓰는 재개 시각 모양(epoch 초·밀리초·ISO-8601)을 초로 읽는다."""
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, int | float):
        number = float(value)
    else:
        text = str(value).strip()
        try:
            number = float(text)
        except ValueError:
            try:
                return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
            except ValueError:
                return None
    if number <= 0:
        return None
    return number / 1000.0 if number > 1_000_000_000_000 else number


def _resume_at(entry: Mapping[str, object]) -> float | None:
    """`exhausted` 자격이 다시 쓰이는 시각의 상한 — 공급자 재개 시각, 없으면 표시 시각 + 1시간."""
    reset = _epoch(entry.get("last_error_reset_at"))
    if reset is not None:
        return reset
    marked = _epoch(entry.get("last_status_at"))
    return None if marked is None else marked + HERMES_MAX_COOLDOWN_SECONDS


def _cooldowns(path: Path, now: float) -> Mapping[str, float | None]:
    """`exhausted` 는 Hermes 의 일시 쿨다운이다(영구 인증 실패는 `dead`) — 언제 풀리는지만 옮긴다."""
    raw = _json(path)
    pool = raw.get("credential_pool") if isinstance(raw, dict) else None
    if not isinstance(pool, dict):
        return {}
    result: dict[str, float | None] = {}
    for provider, entries in pool.items():
        if not isinstance(entries, list):
            continue
        resumes = [_resume_at(entry) for entry in entries
                   if isinstance(entry, dict) and entry.get("last_status") == "exhausted"]
        if resumes:
            known = [at for at in resumes if at is not None]
            result[str(provider)] = max(known) - now if len(known) == len(resumes) else None
    return result


def _auth(path: Path) -> Mapping[str, tuple[str, ...]] | None:
    raw = _json(path)
    if not isinstance(raw, dict):
        return None
    pool = raw.get("credential_pool")
    if not isinstance(pool, dict):
        return {}
    return {
        str(provider): tuple(str(entry.get("last_status") or "") for entry in entries if isinstance(entry, dict))
        for provider, entries in pool.items()
        if isinstance(entries, list)
    }


def _blocks(path: Path) -> dict[str, list[tuple[str, str]]]:
    """최상위 키 → 그 아래 `키: 값` 쌍. 이 파일에서 doctor 가 보는 세 블록은 이 모양이면 충분하다."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    blocks: dict[str, list[tuple[str, str]]] = {}
    current: list[tuple[str, str]] | None = None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            current = blocks.setdefault(line.partition(":")[0].strip(), [])
            continue
        key, _, value = line.strip().lstrip("- ").partition(":")
        if current is not None and value.strip():
            current.append((key.strip(), value.strip().strip("'\"")))
    return blocks


def _hermes_models(
    path: Path,
) -> tuple[str, frozenset[str], tuple[str, ...], str, tuple[str, ...]]:
    """주 모델·폴백은 이 파일 하나가 정한다 — 코드는 모델을 고르지 않는다(2026-09-29)."""
    blocks = _blocks(path)
    provider = next((value for key, value in blocks.get("model", []) if key == "provider"), "")
    default = next((value for key, value in blocks.get("model", []) if key == "default"), "")
    custom = frozenset(value for key, value in blocks.get("custom_providers", []) if key == "name")
    chain = blocks.get("fallback_providers", [])
    fallback = tuple(value for key, value in chain if key == "provider")
    fallback_models = tuple(value for key, value in chain if key == "model")
    return provider, custom, fallback, default, fallback_models


def _interop(path: Path) -> frozenset[str] | None:
    raw = _json(path)
    if not isinstance(raw, dict):
        return None
    return frozenset(str(key) for key, value in raw.items() if value not in (None, ""))


def _cron(path: Path) -> tuple[CronJob, ...] | None:
    raw = _json(path)
    jobs = raw.get("jobs") if isinstance(raw, dict) else raw
    if not isinstance(jobs, list):
        return None
    return tuple(
        CronJob(
            name=str(job.get("name") or job.get("id") or "?"),
            script=str(job.get("script") or ""),
            enabled=job.get("enabled") is not False,
            paused=bool(job.get("paused_at")),
            last_status=str(job.get("last_status") or ""),
            failure_streak=int(job.get("failure_streak") or 0),
            last_error=mask(str(job.get("last_error") or "")),
            state=str(job.get("state") or ""),
        )
        for job in jobs
        if isinstance(job, dict)
    )


def _agent_chat(path: Path) -> str:
    try:
        return free_response.agent_chat_channel(path)
    except (OSError, ValueError):
        return ""


def _discord_channels(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return (), ()
    except OSError:
        return None
    return free_response.configured_channels(text)


def _timers(repo: Path, role: Role, home: Path, run: Run, uid: int, now: datetime) -> tuple[TimerJob, ...]:
    from automation.cron_timer_run import slow_site_held
    from automation.owner_timers import OwnerTimersError, read_list, MARKER

    try:
        names = [d.destination for d in all_declarations(repo)
                 if d.kind == "cron" and d.account == role and d.attr("runner") == "systemd"]
    except (ManifestError, OSError):
        return ()
    try:
        owner_off = read_list(home / MARKER, repo)
    except (OwnerTimersError, OSError):
        return tuple(TimerJob(name, "unknown", "", 0, "") for name in names)
    found: list[TimerJob] = []
    for name in names:
        if name in owner_off:
            timer = f"autophagy-cron-{name}.timer"
            _, enabled = run(("systemctl", "--user", "is-enabled", timer),
                             {"XDG_RUNTIME_DIR": f"/run/user/{uid}"})
            state = _gateway(timer, run, uid)
            found.append(TimerJob(name, "released-off" if enabled.strip() == "disabled"
                                 and state == "inactive" else "unknown", "", 0, ""))
            continue
        raw = _json(home / ".hermes" / "cron-timers" / f"{name}.json")
        state = raw if isinstance(raw, dict) else {}
        found.append(TimerJob(
            name=name,
            timer=_gateway(f"autophagy-cron-{name}.timer", run, uid)
            if (home / ".config" / "systemd" / "user" / f"autophagy-cron-{name}.timer").is_file() else "absent",
            last_status=str(state.get("last_status") or ""),
            failure_streak=int(state.get("failure_streak") or 0),
            last_error=mask(str(state.get("last_error") or "")),
            slow_held=slow_site_held(state.get("slow_since"), now),
        ))
    return tuple(found)


def _gateway(unit: str, run: Run, uid: int) -> str:
    _, out = run(("systemctl", "--user", "is-active", unit), {"XDG_RUNTIME_DIR": f"/run/user/{uid}"})
    lines = out.strip().splitlines()
    state = lines[-1].strip() if lines else ""
    known = {"active", "inactive", "failed", "activating", "deactivating", "reloading"}
    return state if state in known else "unknown"


def gather(
    *, account: str, role: Role, home: Path, gateway_unit: str, online: bool,
    run: Run = _run, discord_probe: DiscordProbe = _discord_probe, uid: int | None = None,
    repo: Path = _REPO, now: float | None = None,
) -> Facts:
    from automation.hermes_gateways import stopped_by_release
    from automation.omo_relay.client import argv as relay_argv, enabled as relay_enabled

    hermes_dir = home / ".hermes"
    relay = ""
    try:
        if relay_enabled(home):
            relay = "unchecked"
            if online:
                rc, out = run(tuple(relay_argv(home)), {"HOME": str(home)})
                relay = "up" if rc == 0 and _relay_ready(out) else "down"
    except (OSError, ValueError, RuntimeError):
        relay = "down"
    secrets = read_env_file(home / ".env.secrets")
    names = None if secrets is None else frozenset(key for key, value in (secrets or {}).items() if value)
    paths = {key: Path(secrets[key]).expanduser().exists() for key in PATH_KEYS if secrets and secrets.get(key)}
    gws_local = home / ".local" / "bin" / "gws"
    gws_binary = str(gws_local) if gws_local.is_file() else shutil.which("gws")
    gws_files = frozenset(name for name in GWS_FILES if (home / ".config" / "gws" / name).is_file())
    google_gate = google_gate_enabled(home)
    interop_path = hermes_dir / "interop" / "config.json"
    interop_keys = _interop(interop_path)
    receipt_openssl = None
    if role == "agent" and "gate_receipt_public_key" in (interop_keys or ()):
        from automation.release_command import openssl_ed25519_error

        receipt_openssl = openssl_ed25519_error()
    from automation.notice_bot import read_override, resolve_token

    sender = read_override(home)
    notice_override = sender is not None
    token = resolve_token(home=home, environ=secrets or {})
    if notice_override:
        names = frozenset({*(names or ()), TOKEN_KEY})
    provider, custom, fallback, default, fallback_models = _hermes_models(hermes_dir / "config.yaml")
    from automation.retired_jobs import JOBS as RETIRED_JOBS

    cron = _cron(hermes_dir / "cron" / "jobs.json")
    if cron is not None:
        # 은퇴 정리기(retired_jobs)는 타이머·스크립트만 지우고, 게이트웨이를 끄기 전에 Hermes 에 걸려 있던
        # 같은 이름 항목은 일시정지로 남는다(#188). 은퇴한 잡은 아무도 안 돌리는 게 정상이라 세지 않는다.
        cron = tuple(job for job in cron if job.name not in RETIRED_JOBS)
    timers = _timers(repo, role, home, run, os.getuid() if uid is None else uid,
                     datetime.fromtimestamp(time.time() if now is None else now, UTC))
    registered = frozenset(job.name for job in cron or () if job.enabled and not job.paused) | frozenset(
        timer.name for timer in timers if timer.timer == "active")
    discord: tuple[CheckResult, ...] | str | None = None
    if online and token:
        try:
            config_path = interop_path if interop_path.is_file() else None
            discord = (_yoodori_probe(token, config_path, sender.channel_id)
                       if sender is not None and discord_probe is _discord_probe
                       else discord_probe(token, config_path))
        except Exception as error:  # noqa: BLE001 - a probe failure is a verdict, never a crash
            discord = type(error).__name__
    from automation.interop.approval_directory import channel_override
    from automation import peer_retired
    from automation.legacy_services import UNITS, check, marker_path

    legacy_states = tuple(
        (name, check(home, name, "off", lambda argv: run(
            argv, {"XDG_RUNTIME_DIR": f"/run/user/{os.getuid() if uid is None else uid}"},
        )))
        for name in UNITS if marker_path(home, name).exists()
    )

    return Facts(
        account=account, role=role, home=home, gateway_unit=gateway_unit,
        hermes=(home / ".local" / "bin" / "hermes").is_file(),
        gateway="unknown",
        gateway_stopped_by_release=stopped_by_release(home),
        hermes_retired=peer_retired.retired(home),
        auth=_auth(hermes_dir / "auth.json"),
        cooldowns=_cooldowns(hermes_dir / "auth.json", time.time() if now is None else now),
        model_provider=provider,
        custom_providers=custom,
        fallback=fallback,
        secret_names=names,
        drive_publish=(secrets or {}).get(DRIVE_KEY, "") == "1",
        paths=paths,
        interop=interop_keys,
        release_receipt_openssl=receipt_openssl,
        gws_installed=gws_binary is not None,
        gws_files=gws_files,
        google_gate=google_gate,
        gws=gate_status(home, online) if google_gate else (
            _gws_status(gws_binary, run) if online and gws_binary and gws_files else None),
        cron=cron,
        timers=timers,
        channel_override=channel_override(home) is not None,
        notice_bot_override=notice_override,
        omo_relay=relay,
        legacy_services=legacy_states,
        discord=discord,
        model_default=default,
        fallback_models=fallback_models,
        agent_chat_channel=_agent_chat(interop_path),
        discord_channels=_discord_channels(hermes_dir / "config.yaml"),
        cron_env=observe_cron_env(repo=repo, role=role, registered=registered,
                                  hermes_env=read_env_file(hermes_dir / ".env"), environ=os.environ),
        job_checks=_scheduled_checks(home, repo, run, now) if role == "agent" else (),
    )


def _scheduled_checks(home: Path, repo: Path, run: Run, now: float | None) -> tuple[JobCheck, ...]:
    from automation.doctor.scheduled import observe

    return observe(home, repo, run, datetime.fromtimestamp(time.time() if now is None else now).astimezone())


def _relay_ready(text: str) -> bool:
    try:
        return json.loads(text) == {"ready": True}
    except ValueError:
        return False
