"""Meaning checks beside timer results; never read or write the retired failure ledger."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

from automation.doctor.facts import JobCheck, Run
from automation.install.checks import Status
from automation.runtime_root import RELEASE_CURRENT

KST: Final = ZoneInfo("Asia/Seoul")
# rag-ingest ticks every 10 minutes: one hour of a source never reading is a fault.
RAG_SKIP_FAIL: Final = 6
# A release swaps the code tree first and rebuilds the mailon runtime about two minutes later
# (2026-12-16 v2.7.80: tree 10:15:23Z, runtime 10:17:11Z); a check inside that gap saw drift.
DEPLOY_GRACE_SECONDS: Final = 600


def _landed(repo: Path, current: Path) -> float | None:
    """When this release tree went live: its own mtime, or the later swap of `current` onto it.

    A rollback re-points `current` at an older tree, so the tree's mtime alone would miss it.
    """
    times: list[float] = []
    try:
        times.append(repo.stat().st_mtime)
        if current.resolve() == repo.resolve():
            times.append(current.lstat().st_mtime)
    except OSError:
        pass
    return max(times, default=None)


def _deploying(repo: Path, current: Path, now: datetime) -> bool:
    landed = _landed(repo, current)
    return landed is not None and 0 <= now.timestamp() - landed < DEPLOY_GRACE_SECONDS


def _state(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def observe(home: Path, repo: Path, run: Run, now: datetime, *,
            current: Path = RELEASE_CURRENT) -> tuple[JobCheck, ...]:
    checks: list[JobCheck] = []
    collection = _state(home / ".local/state/autophagy/mail-sync/collection.json")
    if now.astimezone(KST).weekday() < 5 and collection.get("zero_weekday_streak", 0) >= 36:
        # Six workday hours at 10-minute ticks in which no sync stored a newer mail (issue #256).
        checks.append(JobCheck("mail-sync-quiet", Status.FAIL,
                               "평일 기관메일 수집은 성공하지만 저장소에 새 메일이 6시간 넘게 없음"))
    runtime = home / ".hermes/mailon-runtime"
    if runtime.exists():
        code, _ = run(
            ("bash", str(repo / "skills/mail/scripts/mailon_runtime_drift.sh")),
            {"HOME": str(home), "AUTOPHAGY_REPO_ROOT": str(repo), "MAILON_RUNTIME_ROOT": str(runtime)},
        )
        # Drift that is still there after the grace window is reported by the next hourly check.
        if code != 0 and not (code == 1 and _deploying(repo, current, now)):
            checks.append(JobCheck("mailon-runtime-drift", Status.FAIL if code == 1 else Status.WARN,
                                   "기관메일 런타임 드리프트" if code == 1 else "기관메일 런타임 판정 불가"))
    supply = _state(home / ".hermes/supply-chain-watch/tick.json")
    failures = supply.get("reminder_failures", {})
    if isinstance(failures, dict) and failures:
        attempts = max((int(row.get("attempts", 0)) for row in failures.values() if isinstance(row, dict)),
                       default=0)
        checks.append(JobCheck("supply-chain-reminder", Status.FAIL if attempts >= 2 else Status.WARN,
                               f"공급망 승인 리마인더 전송 실패({attempts}회)"))
    rag = home / ".hermes/rag-ingest"
    state_dir = _state(rag / "config.json").get("state_dir")
    health = Path(state_dir).expanduser() if isinstance(state_dir, str) and state_dir else rag
    skipped = _state(health / "source-health.json").get("skipped", {})
    for source, row in sorted(skipped.items() if isinstance(skipped, dict) else ()):
        streak = row.get("streak") if isinstance(row, dict) else None
        if isinstance(streak, int) and streak > 0:
            checks.append(JobCheck(f"rag-ingest-{source}", Status.FAIL if streak >= RAG_SKIP_FAIL else Status.WARN,
                                   f"RAG 적재 {source} 원천이 {streak}회 연속 건너뜀"
                                   f"({row.get('reason', '')}) — 그동안 새 내용이 색인되지 않는다"))
    return tuple(checks)
