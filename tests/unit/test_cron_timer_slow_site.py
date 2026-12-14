"""A slow outside site is not a fault until it lasts; a rejected login is one at once (2026-12-13).

The webmail sent its login page slowly for hours, so mail-sync-watch failed on CDP timeouts with
successful ticks in between and the fault inbox opened and closed the same issue twice in one
hour. Kept apart from test_cron_timer.py, which covers the channel alerts.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from automation import cron_timer, cron_timer_run, fault_inbox

SLOW = "mail-sync-watch error: rc=2 error_code=browser_error failure_signature=cdp_timeout"
FORM = "mail-sync-watch error: rc=2 error_code=browser_error failure_signature=login_form_not_ready"
AUTH = "mail-sync-watch error: rc=2 error_code=auth_error failure_signature=login_error"
UNKNOWN = "mail-sync-watch error: rc=2 error_code=auth_or_browser_error failure_signature=unclassified"
START = datetime(2026, 12, 13, 4, 20, tzinfo=UTC)


@pytest.fixture
def tick(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """`tick(minutes, stdout)` runs one 10-minute mail-sync-watch result through the inbox install."""
    home = tmp_path / "agent"
    home.mkdir()
    monkeypatch.setattr("automation.notice_bot.fault_channel", lambda home=None: "333")
    job = cron_timer.Job("mail-sync-watch", "*/10 7-23 * * *", "mail_sync_watch.py", (), "discord")

    def run(minutes: int, text: str) -> list[tuple[str, int]]:
        rc = 1 if text else 0
        assert cron_timer_run.deliver(home, job, rc, text, send=_no_post, now=START + timedelta(minutes=minutes)) == ""
        path = fault_inbox.ledger_path(home)
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [(row["kind"], row["count"]) for row in rows]

    return run


def _no_post(*_: str) -> None:
    raise AssertionError("an inbox install posts no failure to any channel")


def test_two_slow_ticks_open_no_fault(tick) -> None:
    tick(0, SLOW)
    assert tick(10, FORM) == []
    assert tick(20, "") == [], "recovering from an unopened slow spell writes nothing"


def test_a_slow_site_that_lasts_an_hour_opens_one_fault(tick) -> None:
    for minutes in range(0, 60, 10):
        assert tick(minutes, SLOW) == [], f"still under an hour at {minutes} min"
    assert tick(60, SLOW) == [("fault-open", 7)]
    assert tick(70, "") == [("fault-open", 7), ("fault-close", 7)]


def test_a_rejected_login_opens_on_its_first_tick(tick) -> None:
    assert tick(0, AUTH) == [("fault-open", 1)]


def test_an_unknown_failure_still_opens_on_the_second_tick(tick) -> None:
    assert tick(0, UNKNOWN) == []
    assert tick(10, UNKNOWN) == [("fault-open", 2)]


def test_a_real_fault_after_slow_ticks_is_not_held_for_the_hour(tick) -> None:
    tick(0, SLOW)
    assert tick(10, UNKNOWN) == [("fault-open", 2)]


def test_the_run_record_keeps_when_an_all_slow_streak_began(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """doctor reads `slow_since` to wait out the same hour (2026-12-14: it opened its own fault on 3 slow ticks)."""
    home = tmp_path / "agent"
    scripts = home / ".hermes" / "scripts"
    scripts.mkdir(parents=True)
    monkeypatch.setattr("automation.notice_bot.fault_channel", lambda home=None: "333")
    job = cron_timer.Job("mail-sync-watch", "*/10 7-23 * * *", "w.py", (), "discord")

    def run(line: str) -> dict[str, object]:
        _ = (scripts / "w.py").write_text(f"print({line!r})\nraise SystemExit(1)\n" if line else "", encoding="utf-8")
        _ = cron_timer_run._execute(home, job)
        return json.loads((home / cron_timer.STATE_DIR / "mail-sync-watch.json").read_text(encoding="utf-8"))

    first = run(SLOW)
    assert first["failure_streak"] == 1 and first["slow_since"]
    assert run(FORM)["slow_since"] == first["slow_since"], "a second slow failure keeps the start"
    assert "slow_since" not in run(UNKNOWN)
    assert "slow_since" not in run(SLOW), "a streak that already holds an unknown failure is not all slow"
    assert "slow_since" not in run("")
    assert run(SLOW)["failure_streak"] == 1, "a success starts a new streak"


def test_slow_site_held_is_the_same_hour_the_inbox_waits() -> None:
    assert cron_timer_run.slow_site_held((START - timedelta(minutes=59)).isoformat(), START)
    assert not cron_timer_run.slow_site_held((START - timedelta(minutes=60)).isoformat(), START)
    assert not cron_timer_run.slow_site_held(None, START)
    assert not cron_timer_run.slow_site_held("", START)
