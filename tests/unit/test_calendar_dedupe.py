"""Same-event check before a calendar create (owner 2026-10-21, Q62; reworked from PR #163).

The same event is the same calendar, the same start and end (all-day dates included), no
attendee other than the owner on the existing event, and a title whose words equal or
contain the other's words. Every Google call goes through a fake ``subprocess.run``;
titles, ids and dates are invented.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/calendar/scripts"))
calendar_cli = import_module("calendar_cli")
calendar_core = import_module("calendar_core")
calendar_card = import_module("calendar_card")
calendar_confirm = import_module("calendar_confirm")
calendar_gate = import_module("calendar_gate")
calendar_preflight = import_module("calendar_preflight")

TITLE = "(금) 예시관 2층 회의실 예시분야 로봇 기술교류회"
SAME = "(금) 예시관 2층 예시분야 로봇 기술교류회"
DAY = "2031-10-24"
START = f"{DAY}T10:30:00+09:00"
END = f"{DAY}T11:30:00+09:00"
CHANNEL = "111111111111111111"
MESSAGE = "222222222222222222"


def _dedupe():
    """The module this change adds, imported per test so old code fails by behaviour, not collection."""
    return import_module("calendar_dedupe")


def _event(event_id: str, title: str, start: object, end: object, **extra: object) -> dict[str, object]:
    def bound(value: object) -> object:
        return {"dateTime": value} if isinstance(value, str) else value

    return {"id": event_id, "summary": title, "status": "confirmed",
            "start": bound(start), "end": bound(end), **extra}


EXISTING = _event("old-1", TITLE, START, END, created="2031-10-01T00:00:00Z")


class FakeGws:
    """Answers list/insert/get; each list returns the next queued day."""

    def __init__(self, days: list[list[dict[str, object]]], *, list_rc: int = 0) -> None:
        self.days = days
        self.list_rc = list_rc
        self.calls: list[list[str]] = []
        self.saved: dict[str, object] = {}

    def __call__(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(argv))
        operation = argv[1:4]
        if operation == ["calendar", "events", "list"]:
            if self.list_rc:
                return subprocess.CompletedProcess(argv, self.list_rc, "", "synthetic list failure")
            items = self.days.pop(0) if self.days else []
            return subprocess.CompletedProcess(argv, 0, json.dumps({"items": items}), "")
        if operation == ["calendar", "events", "insert"]:
            self.saved = json.loads(argv[argv.index("--json") + 1])
            return subprocess.CompletedProcess(argv, 0, json.dumps({"id": "new-1"}), "")
        if operation == ["calendar", "events", "get"]:
            return subprocess.CompletedProcess(
                argv, 0, json.dumps({"id": "new-1", "summary": self.saved.get("summary", "")}), "")
        if operation == ["calendar", "calendars", "get"]:
            return subprocess.CompletedProcess(argv, 0, json.dumps({"id": "owner@example.invalid"}), "")
        pytest.fail(f"unexpected gws call {argv}")

    def ops(self) -> list[str]:
        return [call[3] for call in self.calls if call[2] == "events"]


@pytest.fixture
def node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    monkeypatch.setenv("CALENDAR_GATE_DIR", str(tmp_path / "gate"))
    monkeypatch.setenv("CALENDAR_APPROVAL_LOG", str(tmp_path / "approvals.jsonl"))
    monkeypatch.setenv("CALENDAR_PEERS_CONFIG", str(tmp_path / "absent-peers.yaml"))
    monkeypatch.setenv("CALENDAR_GWS_BIN", "fake-gws")
    monkeypatch.setenv("AUTOPHAGY_SKILL_LIVE_ROOT", str(tmp_path / "no-live"))
    monkeypatch.setattr(calendar_confirm, "owner_id", lambda: "synthetic-owner")
    monkeypatch.setattr(calendar_confirm, "_api", lambda *_a, **_kw: pytest.fail("real Discord forbidden"))
    (tmp_path / "hermes").mkdir()
    return tmp_path


def _fake(monkeypatch: pytest.MonkeyPatch, *days: list[dict[str, object]], list_rc: int = 0) -> FakeGws:
    fake = FakeGws(list(days), list_rc=list_rc)
    monkeypatch.setattr(calendar_gate.subprocess, "run", fake)
    return fake


def _draft(title: str = SAME, text: str = f"{DAY} 오전 10시 30분 회의") -> dict:
    return calendar_cli._build_create_draft(argparse.Namespace(
        text=text, summary=title, calendar="primary", channel_id="dm",
        origin_channel_id=CHANNEL, origin_message_id=MESSAGE,
    ))


def _approval() -> calendar_gate.Approval:
    return calendar_gate.Approval(ref="synthetic-ref", method="owner_dm_reaction", owner="synthetic-owner")


def _audit(node: Path) -> list[dict]:
    return [json.loads(line) for line in (node / "approvals.jsonl").read_text().splitlines()]


@pytest.mark.parametrize(("first", "second", "same"), [
    (TITLE, SAME, True),                          # the follow-up mail added one word ("회의실")
    ("Weekly Sync", "weekly  sync!", True),       # case, spacing, punctuation
    ("주간 회의", "주간 회의", True),
    # The PR's 0.6 ratio called these the same event (review 2026-10-21); they are not.
    ("팀 회의", "팀 회식", False),
    ("연구실 미팅", "연구실 회식", False),
    ("A과제 회의", "B과제 회의", False),
    ("김박사 미팅", "이박사 미팅", False),
    ("ABC 킥오프", "ABD 킥오프", False),
    ("Call John", "Call Jane", False),
    ("1차 기술교류회", "2차 기술교류회", False),
    ("301호 회의", "302호 회의", False),
    ("주간 회의", "예산 회의", False),
])
def test_title_words_must_match_or_be_contained(first, second, same) -> None:
    assert _dedupe().same_title(first, second) is same
    assert _dedupe().same_title(second, first) is same


@pytest.mark.parametrize(("event", "found"), [
    (EXISTING, True),
    (_event("x", TITLE, f"{DAY}T01:30:00Z", f"{DAY}T02:30:00Z"), True),   # same instants in UTC
    ({**EXISTING, "start": {"dateTime": f"{DAY}T10:30:00", "timeZone": "Asia/Seoul"},
      "end": {"dateTime": f"{DAY}T11:30:00", "timeZone": "Asia/Seoul"}}, True),
    ({**EXISTING, "attendees": [{"email": "owner@example.invalid", "self": True}]}, True),
    # Review ③ (2026-11-02): overlap is not enough, start and end must both be the same.
    (_event("x", TITLE, f"{DAY}T11:00:00+09:00", f"{DAY}T12:00:00+09:00"), False),
    (_event("x", TITLE, START, f"{DAY}T12:00:00+09:00"), False),
    (_event("x", TITLE, "2031-10-25T10:30:00+09:00", "2031-10-25T11:30:00+09:00"), False),
    ({**EXISTING, "attendees": [{"email": "guest@example.invalid"}]}, False),
    (_event("x", "장비 시연", START, END), False),
    ({**EXISTING, "status": "cancelled"}, False),
    ({**EXISTING, "start": {"date": DAY}, "end": {"date": "2031-10-25"}}, False),
])
def test_same_event_needs_same_bounds_no_guests_and_title(node, event, found) -> None:
    assert bool(_dedupe().duplicates(_draft(), [event])) is found


def test_all_day_event_with_the_same_days_is_the_same(node) -> None:
    draft = _draft("워크숍", "2031년 12월 9일(화)~10일(수) 워크숍")
    same = _event("d1", "워크숍", {"date": "2031-12-09"}, {"date": "2031-12-11"})
    shorter = _event("d2", "워크숍", {"date": "2031-12-09"}, {"date": "2031-12-10"})
    assert [item.event_id for item in _dedupe().duplicates(draft, [same, shorter])] == ["d1"]


@pytest.mark.parametrize("version", ["7", "8"])
def test_draft_card_shows_existing_event_and_keeps_hash(node, monkeypatch, capsys, version) -> None:
    # Given: the calendar already has the event under a title with one more word.
    if version == "7":
        from tests.unit.skill_notice_runtime import before_v6
        before_v6(monkeypatch)
    _fake(monkeypatch, [EXISTING])
    plain = _draft()
    # When
    marked = _dedupe().annotate(plain)
    card = calendar_card.prepare_draft(marked)
    # Then: the mark is outside the content hash and the card says it will not create.
    assert marked["duplicate_of"]["event_id"] == "old-1"
    assert calendar_core.draft_sha256(marked) == plain["sha256"] == marked["sha256"]
    assert card["render_version"] == version
    assert calendar_card.prepare_draft(card)["approval_content"] == card["approval_content"]
    assert f"이미 있음: {TITLE} · {DAY} 10:30~11:30" in card["approval_content"]
    assert "생성 안 함" in card["approval_content"]
    assert f"DUPLICATE-FOUND draft={plain['id']} existing=old-1" in capsys.readouterr().out


def test_draft_card_is_unchanged_when_the_day_cannot_be_read(node, monkeypatch, capsys) -> None:
    _fake(monkeypatch, list_rc=1)
    plain = _draft()
    marked = _dedupe().annotate(plain)
    assert marked == plain
    assert calendar_card.prepare_draft(marked)["render_version"] == "8"
    assert "DUPLICATE-CHECK-UNAVAILABLE" in capsys.readouterr().err


def test_marked_card_never_creates_even_if_the_old_event_is_gone(node, monkeypatch) -> None:
    # Given: a card that showed '이미 있음', and the live day is now empty.
    fake = _fake(monkeypatch, [])
    draft = {**_draft(), "duplicate_of": _dedupe().Existing("old-1", TITLE, START, END).record()}
    calendar_gate.persist_draft(draft)
    # When / Then
    with pytest.raises(_dedupe().AlreadyExists):
        calendar_preflight.guarded_execute_draft(draft, _approval())
    assert fake.ops() == []
    sealed = json.loads(calendar_gate._draft_path(draft["id"]).read_text())
    assert sealed["status"] == "duplicate"
    assert _audit(node)[-1]["result"]["status"] == "skipped-duplicate"


def test_execution_finds_an_event_made_after_the_card(node, monkeypatch) -> None:
    fake = _fake(monkeypatch, [EXISTING])
    draft = _draft()
    calendar_gate.persist_draft(draft)
    with pytest.raises(_dedupe().AlreadyExists):
        calendar_preflight.guarded_execute_draft(draft, _approval())
    assert fake.ops() == ["list"]


def test_owner_command_does_not_create_an_existing_event(node, monkeypatch, capsys) -> None:
    fake = _fake(monkeypatch, [EXISTING])
    monkeypatch.setattr(sys, "argv", [
        "calendar_cli.py", "owner-create", "--text", f"{DAY} 오전 10시 30분 회의", "--summary", SAME,
        "--origin-channel-id", CHANNEL, "--origin-message-id", MESSAGE,
    ])
    assert calendar_cli.main() == 0
    out = capsys.readouterr().out
    assert "insert" not in fake.ops()
    assert "OWNER-COMMAND-ALREADY-EXISTS calendar" in out
    assert "OWNER-COMMAND-WRITTEN" not in out


def test_unreadable_day_refuses_the_insert(node, monkeypatch) -> None:
    fake = _fake(monkeypatch, list_rc=1)
    draft = _draft()
    calendar_gate.persist_draft(draft)
    with pytest.raises(calendar_gate.GateError) as raised:
        calendar_preflight.guarded_execute_draft(draft, _approval())
    assert raised.value.exit_code == 6
    assert "insert" not in fake.ops()


@pytest.mark.parametrize("neighbour", [
    _event("other", "장비 시연", START, END),
    _event("other", TITLE, f"{DAY}T10:00:00+09:00", f"{DAY}T12:00:00+09:00"),
    {**EXISTING, "attendees": [{"email": "guest@example.invalid"}]},
])
def test_a_different_event_at_that_hour_is_created_once(node, monkeypatch, neighbour) -> None:
    fake = _fake(monkeypatch, [neighbour])
    draft = _draft()
    calendar_gate.persist_draft(draft)
    assert calendar_preflight.guarded_execute_draft(draft, _approval()) == "new-1"
    assert fake.ops() == ["list", "insert", "get"]


def test_watcher_answers_already_exists_under_the_card(node, monkeypatch) -> None:
    reactions = import_module("test_calendar_confirm_reactions")
    watch = reactions.watch
    draft_id = "abc123"
    entry = replace(reactions._entry(), draft_id=draft_id, dm_channel_id="222", channel_id="222", dm_message_id="333")
    store = reactions.PendingConfirmStore(node / "pending-confirms.jsonl")
    store.append(entry)

    class Sealing:
        def confirm(self, entry, _owner):
            calendar_gate.write_json(calendar_gate._draft_path(entry.draft_id), {"id": entry.draft_id, "status": "duplicate"})

        def discard(self, _draft_id):
            pytest.fail("not cancelled")

    notices: list[str] = []
    monkeypatch.setattr(watch, "_notify_result", lambda _d, _r, content, _o="": notices.append(content))
    monkeypatch.setattr(watch.calendar_gate, "list_drafts", lambda: [])
    watch.run_once(
        store=store, owner_id="111", discord=reactions.FakeDiscord({"✅": ({"id": "111", "bot": False},)}),
        commands=Sealing(), draft_sha256=lambda _draft: "sha-123",
        draft_record=lambda _draft: {"id": draft_id, "action": "create", "digest_day": DAY},
        now=datetime(2026, 7, 17, 12, 0, tzinfo=UTC),
    )
    assert len(notices) == 1 and notices[0].startswith("🔁") and "이미 있음" in notices[0]
    assert TITLE not in notices[0]
