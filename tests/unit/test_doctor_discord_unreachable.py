"""doctor: discord.com 에 잠깐 닿지 못한 점검 한 번은 Discord 봇 고장을 열지 않는다.

2026-12-16 19:17Z 노드의 이름 찾기가 1분 끊긴 사이 hourly doctor 의 Discord GET 이 연결 오류를 받아
`discord-bot` 을 FAIL 로 판정했고, doctor 는 첫 FAIL 에 고장을 열었다(19:18Z 수동 재실행은 PASS).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from automation import fault_inbox
from automation.doctor import alarm, facts
from automation.doctor.capabilities import UNREACHABLE, Finding, evaluate
from automation.install import discord_check
from automation.install.checks import Status
from tests.unit.test_doctor import _connected_home, _facts

START = datetime(2026, 12, 16, 19, 17, tzinfo=UTC)
_BOT = discord_check.ApiResponse(200, {"id": "bot", "username": "sender", "bot": True})


def _rows(home: Path) -> list[str]:
    path = fault_inbox.ledger_path(home)
    return [line for line in path.read_text().splitlines()] if path.exists() else []


def _fetch_failing(prefix: str):
    def fetch(path: str) -> discord_check.ApiResponse:
        if path.startswith(prefix):
            return discord_check.ApiResponse(0, transport_error="connection")
        if path == "/users/@me":
            return _BOT
        if path == "/applications/@me":
            return discord_check.ApiResponse(200, {"flags": 1 << 18})
        if path.endswith("messages?limit=1"):
            return discord_check.ApiResponse(200, [])
        return discord_check.ApiResponse(200, {"id": "1", "type": 0})

    return fetch


def test_a_probe_that_never_reached_discord_is_unreachable_not_a_broken_bot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(discord_check, "_urllib_fetch", lambda _token: _fetch_failing("/users/@me"))
    assert facts._discord_probe("test-token", None) == facts.DISCORD_UNREACHABLE

    finding = {f.key: f for f in evaluate(_facts(_connected_home(tmp_path), discord_probe=facts._discord_probe))}
    assert finding["discord-bot"].status is Status.WARN
    assert finding["discord-bot"].subjects == (UNREACHABLE,)


def test_the_sender_probe_is_unreachable_when_a_later_channel_read_misses(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(discord_check, "_urllib_fetch", lambda _token: _fetch_failing("/channels/"))
    assert facts._yoodori_probe("test-token", tmp_path / "missing", "live") == facts.DISCORD_UNREACHABLE


def test_a_rejected_token_is_still_broken_on_the_first_check(monkeypatch) -> None:
    monkeypatch.setattr(discord_check, "_urllib_fetch",
                        lambda _token: lambda _path: discord_check.ApiResponse(401))
    results = facts._discord_probe("test-token", None)
    assert not isinstance(results, str)
    assert results[0].status is Status.FAIL


def _unreachable() -> Finding:
    return Finding("discord-bot", "Discord 봇", Status.WARN, "detail", "affects", ("step",), (UNREACHABLE,))


def test_one_unreachable_check_opens_nothing_and_two_in_a_row_open_once(tmp_path: Path) -> None:
    passed = Finding("discord-bot", "Discord 봇", Status.PASS, "ok", "affects", ())
    hour = timedelta(hours=1)

    assert alarm.to_inbox("agent", (_unreachable(),), home=tmp_path, now=START) == "DOCTOR-ALARM-INBOX events=none"
    assert alarm.to_inbox("agent", (passed,), home=tmp_path, now=START + hour) == "DOCTOR-ALARM-INBOX events=none"
    assert _rows(tmp_path) == []

    assert alarm.to_inbox("agent", (_unreachable(),), home=tmp_path, now=START + 2 * hour).endswith("events=none")
    assert alarm.to_inbox("agent", (_unreachable(),), home=tmp_path, now=START + 3 * hour).endswith("fault-open")
    assert len(_rows(tmp_path)) == 1


def test_a_broken_finding_without_the_mark_still_opens_on_the_first_check(tmp_path: Path) -> None:
    broken = Finding("discord-bot", "Discord 봇", Status.FAIL, "401", "affects", ("step",), ("token",))
    assert alarm.to_inbox("agent", (broken,), home=tmp_path, now=START).endswith("fault-open")
