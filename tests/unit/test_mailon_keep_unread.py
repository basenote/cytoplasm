"""MailOn marks a view read. Exercise the flag at the sync boundary, including disk failures."""
from __future__ import annotations

import json
import signal
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from tests.unit.test_mailon_drafts import _cmd_sync
from tests.unit.test_mailon_user_folders import (
    DRAFTS, INBOX, PROJECT, _BODY, FakeMailOn, _messages, _parser as _parser, _row, _sync,
    mail_wrapper_read, mailon_main, scraper_mod,
)


class _Mailbox(FakeMailOn):
    def __init__(self, root: Path, folder: str = INBOX) -> None:
        super().__init__({folder: [[dict(_row("42", folder, 1), isSeen=0), _row("43", folder, 1)]]})
        self.root = root
        self.posts: list[dict[str, list[str]]] = []
        self.saved: list[tuple[bool, bool, bool]] = []
        self.reply = '{"result":true,"resultMail":[42]}'

    def eval_js(self, script: str) -> str:
        if "arrayBuffer" in script:
            return json.dumps("YWJj")
        if "/mail/manage/seen.json" not in script:
            return super().eval_js(script)
        match = _BODY.search(script)
        assert match and "POST" in script
        self.posts.append(parse_qs(json.loads(match[1])))
        self.saved.append((any(self.root.rglob("*_42.md")), (self.root / "att/42/a.txt").is_file(),
                           "42" in _messages(self.root / "state.db")))
        if not self.reply:
            raise scraper_mod.BrowserError("subject 42 sender@example.invalid")
        return json.dumps(self.reply)


def test_default_opens_the_body_but_never_posts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAILON_KEEP_UNREAD", raising=False)
    box = _Mailbox(tmp_path)
    assert _cmd_sync(tmp_path, monkeypatch, box, "inbox") == 0
    assert box.viewed == ["42", "43"] and box.posts == []


def test_wrapper_opt_in_restores_only_unread_after_files_and_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAILON_KEEP_UNREAD", raising=False)
    settings = tmp_path / "settings"
    settings.write_text("MAILON_KEEP_UNREAD=1\n", encoding="utf-8")
    env = mail_wrapper_read.build_subprocess_env({"env_file": settings})
    monkeypatch.setenv("MAILON_KEEP_UNREAD", env["MAILON_KEEP_UNREAD"])
    box = _Mailbox(tmp_path)
    parse = scraper_mod.parse_view_async_html
    monkeypatch.setattr(scraper_mod, "parse_view_async_html", lambda html: {
        **parse(html), "attachments": [{"filename": "a.txt", "href": "/mail/download/1"}]})

    assert _cmd_sync(tmp_path, monkeypatch, box, "inbox") == 0

    assert box.viewed == ["42", "43"]
    assert box.posts == [{"mailUids": ["42"], "folderUids": [INBOX], "folderUid": [INBOX], "seen": ["0"]}]
    assert box.saved == [(True, True, True)]


@pytest.mark.parametrize("folder", [PROJECT, DRAFTS])
def test_restore_uses_the_listed_folder_not_inbox(folder: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILON_KEEP_UNREAD", "on")
    box = _Mailbox(tmp_path, folder)
    if folder == PROJECT:
        assert _sync(tmp_path, box)[0] == 2
    else:
        assert _cmd_sync(tmp_path, monkeypatch, box, "drafts") == 0
    assert box.posts == [{"mailUids": ["42"], "folderUids": [folder], "folderUid": [folder], "seen": ["0"]}]


def test_write_failure_restores_before_propagating(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILON_KEEP_UNREAD", "1")
    box = _Mailbox(tmp_path)
    (tmp_path / "data").touch()  # the Markdown directory cannot be created
    assert _cmd_sync(tmp_path, monkeypatch, box, "inbox") == 3
    assert box.viewed == ["42"] and [form["seen"] for form in box.posts] == [["0"]]


@pytest.mark.parametrize("reply", ["", "not json", '{"result":false}', '{"result":true}', '{"result":true,"resultMail":[43]}'])
def test_restore_failure_warns_without_mail_data_and_keeps_collection(
    reply: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("MAILON_KEEP_UNREAD", "1")
    box = _Mailbox(tmp_path)
    box.reply = reply
    with caplog.at_level("INFO"):
        assert _cmd_sync(tmp_path, monkeypatch, box, "inbox") == 0
    assert _messages(tmp_path / "state.db") == {"42": "inbox", "43": "inbox"}
    assert len(box.posts) == 1
    assert any(r.levelname == "WARNING" and "unread" in r.getMessage() for r in caplog.records)
    assert "subject 42" not in caplog.text and "sender@example.invalid" not in caplog.text


def test_a_backfill_reread_in_the_same_sync_leaves_the_mail_unread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A quoted reply names the large-file box without a link, so the backfill opens both mails again.
    monkeypatch.setenv("MAILON_KEEP_UNREAD", "1")
    steps: list[str] = []

    class Box(_Mailbox):
        def eval_js(self, script: str) -> str:
            if "/mail/view_async" in script and "mailUid=42&" in script:
                steps.append("open")
            elif "/mail/manage/seen.json" in script:
                steps.append("restore")
            return super().eval_js(script)

    box = Box(tmp_path)
    parse = scraper_mod.parse_view_async_html
    monkeypatch.setattr(scraper_mod, "parse_view_async_html", lambda html: {
        **parse(html), "body_text": "> 대용량 첨부파일", "date": datetime.now()})

    assert _cmd_sync(tmp_path, monkeypatch, box, "inbox", skipped=()) == 0

    assert sorted(box.viewed) == ["42", "42", "43", "43"]
    assert steps == ["open", "restore", "open", "restore"]
    assert [form["mailUids"] for form in box.posts] == [["42"], ["42"]]


@pytest.mark.parametrize("stop", ["terminate", "deadline"])
@pytest.mark.parametrize("folder", [INBOX, DRAFTS])
@pytest.mark.parametrize("during", ["read", "save"])
def test_a_stopped_sync_ends_at_once_without_a_restore_request(
    during: str, folder: str, stop: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAILON_KEEP_UNREAD", "1")
    box = _Mailbox(tmp_path, folder)

    def stopped(*_a: object, **_k: object) -> None:
        if stop == "terminate":
            mailon_main._raise_terminated(signal.SIGTERM, None)
        raise mailon_main.SyncRetryDeadline("deadline")

    monkeypatch.setattr(*((scraper_mod, "parse_view_async_html") if during == "read" else (mailon_main, "write_mail")), stopped)

    assert _cmd_sync(tmp_path, monkeypatch, box, "inbox" if folder == INBOX else "drafts") == 3

    assert box.viewed == ["42"] and box.posts == []


@pytest.mark.parametrize(("folder", "prefix"), [(INBOX, ""), (DRAFTS, "[drafts] ")])
@pytest.mark.parametrize(("stderr", "reason"), [
    ("stderr=✗ Error: HTTP 403", "HTTP 403"),
    ("stderr=✗ CDP command timed out: Runtime.evaluate", "timed out"),
    ("stderr=✗ sender@example.invalid", "at test_mailon_keep_unread.py:"),
])
def test_a_failed_read_says_why_without_quoting_the_error(
    stderr: str, reason: str, folder: str, prefix: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("MAILON_KEEP_UNREAD", raising=False)
    monkeypatch.setattr(scraper_mod, "MAIL_FETCH_RETRY_DELAY_S", 0)

    class Box(_Mailbox):
        def eval_js(self, script: str) -> str:
            if "/mail/view_async" in script:
                raise scraper_mod.BrowserError(f"agent-browser failed (1): cmd=eval subject 42 {stderr}", command="eval")
            return super().eval_js(script)

    assert _cmd_sync(tmp_path, monkeypatch, Box(tmp_path, folder), "inbox" if folder == INBOX else "drafts") == 0

    lines = [r.getMessage() for r in caplog.records if "failed uid=42" in r.getMessage()]
    assert len(lines) == 1 and lines[0].startswith(f"{prefix}failed uid=42 (BrowserError: ")
    assert reason in lines[0]
    assert "subject 42" not in lines[0] and "example.invalid" not in lines[0]


def test_a_failure_outside_the_fetch_says_where_it_happened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(_html: str) -> dict:
        raise ValueError("subject 42 sender@example.invalid")

    monkeypatch.setattr(scraper_mod, "parse_view_async_html", broken)
    assert _cmd_sync(tmp_path, monkeypatch, _Mailbox(tmp_path), "inbox") == 0
    line = next(r.getMessage() for r in caplog.records if "failed uid=42" in r.getMessage())
    assert line.startswith("failed uid=42 (ValueError: at test_mailon_keep_unread.py:") and "example" not in line
