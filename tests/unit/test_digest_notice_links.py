"""The digest's channel post lists the cards still waiting, each linked (owner 2026-12-20).

Owner: "앞으로 링크도 같이 줘". The end-to-end screen is in test_digest_one_thread_e2e.py; these
cases pin the edges that path does not reach: a list too long for one Discord message, a
card whose place is unknown, a subject that carries a mention, when the anchor edit is made
or retried, an older state file, an older calendar mount and an older interop runtime.
All ids are synthetic.
"""
from __future__ import annotations

import json
import subprocess
import sys
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO))
sys.path.insert(0, str(_REPO / "skills" / "mail" / "scripts"))

import triage_digest_thread  # noqa: E402
import triage_transport  # noqa: E402

from automation.interop import approval_surface, digest_thread  # noqa: E402
from automation.interop.approval_surface import ApprovalKind, RequestThread, WaitingCard  # noqa: E402

GUILD = "1529000000000000001"
PARENT = "1529000000000000002"
THREAD = "1529000000000000010"


def _notice(*cards: WaitingCard) -> str:
    request = RequestThread(title="다이제스트 12-20", label="기관메일", icon="📬", waiting=cards)
    return approval_surface.request_thread_notice(ApprovalKind.MAIL_REPLY, request)


def _card(index: int, label: str = "") -> WaitingCard:
    return WaitingCard(label=label or f"RE: 합성 과제 회의 일정 문의 {index:02d} 번째 메일",
                       channel_id=str(1529000000000001000 + index),
                       message_id=str(1529000000000002000 + index), guild_id=GUILD)


@pytest.fixture(autouse=True)
def _state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(digest_thread.STATE_ENV, str(tmp_path / "digest-threads"))
    return tmp_path


def _stored(notice_sha256: str = "") -> digest_thread.DigestThread:
    thread = digest_thread.DigestThread(
        day="2026-12-20", channel_id=THREAD, surface="agent-chat-thread", policy_version=8,
        guild_id=GUILD, name="🔔 📬 다이제스트 12-20", notice_sha256=notice_sha256,
    )
    return digest_thread.open_thread(thread.day, lambda: thread)


class _Api:
    def __init__(self, fail: BaseException | None = None, *, fail_get: BaseException | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.sent: list[str] = []
        self.fail = fail
        self.fail_get = fail_get

    def __call__(self, method: str, path: str, payload: dict | None = None) -> object:
        self.calls.append((method, path))
        if method == "GET":
            if self.fail_get is not None:
                raise self.fail_get
            return {"id": THREAD, "parent_id": PARENT, "type": 11}
        if self.fail is not None:
            raise self.fail
        self.sent.append((payload or {})["content"])
        return {"id": THREAD}


def _http(code: int) -> HTTPError:
    return HTTPError("https://discord.invalid", code, "refused", Message(), None)


def test_a_long_list_stays_inside_one_discord_message_and_counts_the_rest() -> None:
    text = _notice(*(_card(index) for index in range(40)))

    assert len(text) <= approval_surface.NOTICE_LIMIT
    lines = text.splitlines()
    assert lines[1] == "**🔔 승인 대기 40건**"
    shown = [line for line in lines if line.startswith("- [")]
    assert lines[-2] == f"- 외 {40 - len(shown)}건" and 0 < len(shown) < 40


def test_a_card_whose_message_is_unknown_is_named_without_a_link() -> None:
    lines = _notice(WaitingCard("일정 카드", THREAD, "", GUILD)).splitlines()

    assert lines[2] == "- 일정 카드"


def test_a_card_without_a_server_shows_its_message_id() -> None:
    card = WaitingCard("RE: 합성 공지", THREAD, "1529000000000002001")

    assert _notice(card).splitlines()[2] == "- RE: 합성 공지 · 카드 `1529000000000002001`"


def test_a_mention_in_a_subject_renders_as_text() -> None:
    text = _notice(_card(1, "@everyone <@1529000000000000009> <#1529000000000000008> 회의"))

    assert "@everyone" not in text and "<@1" not in text and "<#1" not in text
    assert "@\u200beveryone" in text


def test_the_anchor_is_edited_once_per_new_list() -> None:
    thread = _stored()
    api = _Api()
    digest_thread.refresh_notice(thread, "새 목록", api)

    assert api.calls == [("GET", f"/channels/{THREAD}"), ("PATCH", f"/channels/{PARENT}/messages/{THREAD}")]
    stored = digest_thread.load(thread.day)
    assert stored is not None and stored.notice_sha256 == digest_thread.notice_digest("새 목록")
    digest_thread.refresh_notice(stored, "새 목록", api)
    assert len(api.calls) == 2
    changed = digest_thread.load(thread.day)
    assert changed is not None
    digest_thread.refresh_notice(changed, "바뀐 목록", api)
    assert api.sent == ["새 목록", "바뀐 목록"]


def test_a_passing_failure_is_retried_next_tick(capsys: pytest.CaptureFixture[str]) -> None:
    thread = _stored()
    digest_thread.refresh_notice(thread, "새 목록", _Api(fail=_http(500)))

    stored = digest_thread.load(thread.day)
    assert stored is not None and stored.notice_sha256 == ""
    assert f"DIGEST-NOTICE-FAIL thread={THREAD} err=HTTPError\n" in capsys.readouterr().err


@pytest.mark.parametrize("step", ["get", "patch"])
@pytest.mark.parametrize("code", [403, 404])
def test_a_failure_a_retry_cannot_change_stops_until_the_list_changes(code: int, step: str) -> None:
    thread = _stored()
    api = _Api(fail_get=_http(code)) if step == "get" else _Api(fail=_http(code))
    digest_thread.refresh_notice(thread, "새 목록", api)

    stored = digest_thread.load(thread.day)
    assert stored is not None and stored.notice_sha256 == digest_thread.notice_digest("새 목록")


def test_a_state_file_written_before_the_notice_field_still_loads(_state: Path) -> None:
    directory = _state / "digest-threads"
    directory.mkdir(parents=True)
    (directory / "2026-12-19.json").write_text(json.dumps({
        "day": "2026-12-19", "channel_id": THREAD, "surface": "agent-chat-thread",
        "policy_version": 8, "guild_id": GUILD, "name": "✅ 📬 다이제스트 12-19", "mark": "done",
    }), encoding="utf-8")

    loaded = digest_thread.load("2026-12-19")
    assert loaded is not None and loaded.notice_sha256 == ""


@pytest.mark.parametrize(("stdout", "expected"), [
    # An older calendar mount prints the count only: its cards are counted, not linked.
    (f"DIGEST-PENDING thread={THREAD} count=2\n", ["", ""]),
    (f"DIGEST-PENDING thread={THREAD} count=0\n", []),
    (f"DIGEST-PENDING thread={THREAD} count=2\nDIGEST-PENDING-CARD thread={THREAD} message=1529000000000002001\n",
     ["1529000000000002001", ""]),
    (f"DIGEST-PENDING thread={THREAD} count=1\nDIGEST-PENDING-CARD thread={THREAD} message=1529000000000002001\n",
     ["1529000000000002001"]),
])
def test_calendar_cards_come_back_per_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             stdout: str, expected: list[str]) -> None:
    cli = tmp_path / "calendar_cli.py"
    cli.write_text("", encoding="utf-8")
    monkeypatch.setenv("TRIAGE_CALENDAR_CLI", str(cli))
    monkeypatch.setattr(triage_transport.subprocess, "run",
                        lambda argv, **_k: subprocess.CompletedProcess(argv, 0, stdout, ""))

    assert triage_transport._calendar_digest_cards([THREAD]) == {THREAD: expected}


def test_a_failing_calendar_cli_is_unknown_not_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cli = tmp_path / "calendar_cli.py"
    cli.write_text("", encoding="utf-8")
    monkeypatch.setenv("TRIAGE_CALENDAR_CLI", str(cli))
    monkeypatch.setattr(triage_transport.subprocess, "run",
                        lambda argv, **_k: subprocess.CompletedProcess(argv, 1, "", "boom"))

    assert triage_transport._calendar_digest_cards([THREAD]) is None


@pytest.mark.parametrize(("subject", "kept", "gone"), [
    ("[가짜](https://evil.invalid)", "가짜(https:\u200b//evil.invalid)", "https://"),
    ("<https://evil.invalid/2>", "<https:\u200b//evil.invalid/2>", "https://"),
    ("한 줄\n둘째 줄", "한 줄 둘째 줄", "\n"),
    ("@here 회의", "@\u200bhere 회의", "@here"),
    ("<@&1529000000000000007> 회의", "<@\u200b&1529000000000000007> 회의", "<@&"),
    ("끝이 역슬래시\\", "끝이 역슬래시", "\\"),
])
def test_a_subject_cannot_make_its_own_link_or_line(subject: str, kept: str, gone: str) -> None:
    linked = _notice(_card(1, subject)).splitlines()
    unlinked = _notice(WaitingCard(subject, THREAD, "1529000000000002001")).splitlines()

    assert len(linked) == len(unlinked) == 4
    assert linked[2] == f"- [{kept}](<https://discord.com/channels/{GUILD}/1529000000000001001/1529000000000002001>)"
    assert unlinked[2] == f"- {kept} · 카드 `1529000000000002001`"
    assert gone not in linked[2].split("](<")[0] and gone not in unlinked[2]


def _surface_spy(monkeypatch: pytest.MonkeyPatch, broken_title: str = "") -> None:
    def notice(kind: ApprovalKind, request: RequestThread) -> str:
        if request.title == broken_title:
            raise ValueError("render broke")
        return approval_surface.request_thread_notice(kind, request)

    fake = SimpleNamespace(ApprovalKind=ApprovalKind, RequestThread=RequestThread, WaitingCard=WaitingCard,
                           request_thread_notice=notice)
    monkeypatch.setattr(triage_digest_thread.triage_approval, "_repo_module", lambda _name: fake)
    monkeypatch.setattr(triage_digest_thread.triage_confirm, "_api", object())


def test_only_a_card_inside_the_digest_thread_borrows_its_server(monkeypatch: pytest.MonkeyPatch) -> None:
    _surface_spy(monkeypatch)
    texts: list[str] = []
    shared = SimpleNamespace(refresh_notice=lambda _thread, text, _api: texts.append(text))
    elsewhere = "1529000000000001099"
    own_guild = "1529000000000000005"
    cards = {THREAD: [("RE: 옛 DM 카드", elsewhere, "1529000000000002001", ""),
                      ("일정 카드", THREAD, "1529000000000002002", ""),
                      ("RE: 메일 스레드 카드", elsewhere, "1529000000000002003", own_guild)]}

    triage_digest_thread._refresh_notices(shared, [_stored()], cards)

    lines = texts[0].splitlines()
    assert lines[2] == "- RE: 옛 DM 카드 · 카드 `1529000000000002001`"
    assert lines[3] == f"- [일정 카드](<https://discord.com/channels/{GUILD}/{THREAD}/1529000000000002002>)"
    assert lines[4] == f"- [RE: 메일 스레드 카드](<https://discord.com/channels/{own_guild}/{elsewhere}/1529000000000002003>)"


def test_one_threads_broken_list_does_not_stop_the_others(monkeypatch: pytest.MonkeyPatch,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    _surface_spy(monkeypatch, broken_title="다이제스트 12-19")
    edited: list[str] = []
    shared = SimpleNamespace(refresh_notice=lambda thread, _text, _api: edited.append(thread.day))
    other = "1529000000000000011"
    first = digest_thread.DigestThread("2026-12-19", other, "agent-chat-thread", 8, GUILD, "📬 다이제스트 12-19")

    triage_digest_thread._refresh_notices(shared, [first, _stored()], {other: [], THREAD: []})

    assert edited == ["2026-12-20"]
    assert f"DIGEST-NOTICE-FAIL thread={other} stage=notice err=ValueError" in capsys.readouterr().err


def test_a_failed_save_does_not_raise(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    thread = _stored()

    def broken(_thread: digest_thread.DigestThread) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(digest_thread, "_write", broken)
    digest_thread.refresh_notice(thread, "새 목록", _Api())

    assert f"DIGEST-NOTICE-FAIL thread={THREAD} stage=save err=OSError" in capsys.readouterr().err


def test_an_older_interop_runtime_leaves_the_notice_as_posted(monkeypatch: pytest.MonkeyPatch) -> None:
    old_surface = SimpleNamespace(ApprovalKind=ApprovalKind, RequestThread=RequestThread)
    monkeypatch.setattr(triage_digest_thread.triage_approval, "_repo_module", lambda _name: old_surface)
    edits: list[str] = []
    shared = SimpleNamespace(refresh_notice=lambda *a: edits.append("edit"))

    triage_digest_thread._refresh_notices(shared, [_stored()], {THREAD: []})

    assert edits == []
