"""One standard approval thread per digest day (owner Q187, 2026-10-16).

The digest runs at 09:00, 13:00 and 19:00 KST (owner 2026-10-30); all runs of one KST
day share that day's thread.

The mail digest opens it through the standard per-request path (`approval_surface`
`resolve_new_binding` with a `RequestThread`), so its parent notice, name and big title
are the same as every other approval thread. Approval cards born from that digest -- a
reply draft made with a reaction or a reply, the calendar card of a mail's event --
post into it as replies under their mail card instead of opening threads of their own.

Mail and calendar run as separate processes, so the binding lives in one small state
file per KST day, written once under a file lock and read by both. Requests that did
not come from the digest never look here and keep their own threads.

The thread's mark follows its cards (`settle`): undecided cards -> the bell mark; no
undecided card -> done. Only a previous day's settled thread is archived.

The channel message the thread hangs on lists the undecided cards, each linked
(`refresh_notice`, owner 2026-12-20 "앞으로 링크도 같이 줘"); it is edited only when that list changes.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Final

STATE_ENV: Final = "AUTOPHAGY_DIGEST_THREAD_DIR"
#: Days of digest threads whose mark is still followed; older ones are left as they are.
KEEP_DAYS: Final = 7
#: Leading mark while a card in the thread still waits for the owner's decision.
PENDING_MARK: Final = "🔔 "
MARK_PENDING: Final = "pending"
MARK_DONE: Final = "done"
MARK_SETTLED: Final = "settled"
MARK_NONE: Final = ""
#: Reminders reaching one digest thread within this window share one message (Q187):
#: mail and calendar remind from different crons, so the second one edits the first.
REMINDER_WINDOW_SECONDS: Final = 120
#: A reminder that calls the owner starts with this mention (``approval_reminder.calling_owner``).
_MENTION: Final = re.compile(r"^<@\d+> ")
_MESSAGE_LIMIT: Final = 2000


def state_dir() -> Path:
    configured = os.environ.get(STATE_ENV)
    return Path(configured).expanduser() if configured else Path.home() / ".hermes" / "digest-threads"


@dataclass(frozen=True, slots=True)
class DigestThread:
    """The stored binding of one day's digest thread (a thread under the owner channel)."""

    day: str
    channel_id: str
    surface: str
    policy_version: int
    guild_id: str | None
    name: str
    mark: str = MARK_NONE
    #: sha256 of the notice text last posted on the anchor message ("" = not known yet).
    notice_sha256: str = ""


@dataclass(frozen=True, slots=True)
class DigestStore:
    """One digest kind's snapshot and its mark persistence boundary."""

    threads: tuple[DigestThread, ...]
    save: Callable[[DigestThread], None]


def _path(day: str) -> Path:
    return state_dir() / f"{day}.json"


def _parse(data: object) -> DigestThread | None:
    if not isinstance(data, Mapping):
        return None
    day, channel, surface, version = (data.get(key) for key in ("day", "channel_id", "surface", "policy_version"))
    guild, name, mark = data.get("guild_id"), data.get("name", ""), data.get("mark", MARK_NONE)
    notice = data.get("notice_sha256", "")
    if not (isinstance(day, str) and isinstance(channel, str) and channel.isdigit()
            and isinstance(surface, str) and type(version) is int
            and (guild is None or isinstance(guild, str)) and isinstance(name, str)
            and mark in {MARK_NONE, MARK_PENDING, MARK_DONE, MARK_SETTLED} and isinstance(notice, str)):
        return None
    return DigestThread(day, channel, surface, version, guild, name, str(mark), notice)


def load(day: str) -> DigestThread | None:
    try:
        return _parse(json.loads(_path(day).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def recent() -> list[DigestThread]:
    try:
        days = sorted(path.stem for path in state_dir().glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].json"))
    except OSError:
        return []
    threads = (load(day) for day in days[-KEEP_DAYS:])
    return [thread for thread in threads if thread is not None]


def find(channel_id: str) -> DigestThread | None:
    if not channel_id:
        return None
    return next((thread for thread in recent() if thread.channel_id == channel_id), None)


def _write(thread: DigestThread) -> None:
    path = _path(thread.day)
    temporary = path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(asdict(thread), handle, ensure_ascii=False)
    os.replace(temporary, path)


class _DayLock:
    """Exclusive lock for one state file (class-based so a raise is never masked)."""

    def __init__(self, day: str) -> None:
        self._path = state_dir() / f"{day}.lock"
        self._handle = None

    def __enter__(self) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._handle = self._path.open("a")
        fcntl.flock(self._handle, fcntl.LOCK_EX)

    def __exit__(self, *_exc: object) -> None:
        if self._handle is not None:
            self._handle.close()


def open_thread(day: str, opener: Callable[[], DigestThread]) -> DigestThread:
    """That day's thread -- opened once by ``opener`` and then reused by every caller."""
    with _DayLock(day):
        existing = load(day)
        if existing is not None:
            return existing
        thread = opener()
        _write(thread)
        return thread


def binding(surface: object, kind: object, thread: DigestThread, directory: object, owner_id: str) -> object:
    """The thread as an approval binding of ``kind``, re-validated against live channel facts."""
    return surface.validate_stored_binding(  # type: ignore[attr-defined]
        surface.ApprovalBinding(  # type: ignore[attr-defined]
            kind, surface.ApprovalSurface(thread.surface),  # type: ignore[attr-defined]
            thread.channel_id, thread.policy_version, thread.guild_id,
        ),
        directory, owner_id,
    )


def post_reminder(
    channel_id: str, body: str, *,
    post: Callable[[str, str], object], edit: Callable[[str, str, str], object],
    now: float | None = None,
) -> None:
    """Deliver a reminder; inside a digest thread, join one still-fresh reminder message.

    Outside a digest thread this is ``post`` unchanged. A failed edit posts a new
    message instead, so a reminder line is never dropped. An edit never notifies, so a
    reminder that calls the owner joins only a message that already called them, and
    joins without repeating the mention.
    """
    if find(channel_id) is None:
        post(channel_id, body)
        return
    moment = time.time() if now is None else now
    record = state_dir() / f"reminder-{channel_id}.json"
    with _DayLock(f"reminder-{channel_id}"):
        try:
            last = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last = None
        if (isinstance(last, dict) and isinstance(last.get("message_id"), str) and last["message_id"]
                and isinstance(last.get("at"), (int, float)) and isinstance(last.get("body"), str)
                and 0 <= moment - last["at"] <= REMINDER_WINDOW_SECONDS
                and (_MENTION.match(body) is None or _MENTION.match(last["body"]) is not None)):
            combined = f"{last['body']}\n{_MENTION.sub('', body)}"
            if len(combined) <= _MESSAGE_LIMIT:
                try:
                    edit(channel_id, last["message_id"], combined)
                except Exception as error:  # noqa: BLE001 — the line goes out as its own message
                    print(f"DIGEST-REMINDER-EDIT-FAIL thread={channel_id} err={type(error).__name__}",
                          file=sys.stderr)
                else:
                    _write_json(record, {**last, "body": combined})
                    return
        message_id = post(channel_id, body)
        if isinstance(message_id, str) and message_id:
            _write_json(record, {"message_id": message_id, "at": moment, "body": body})


def _write_json(path: Path, data: Mapping[str, object]) -> None:
    temporary = path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(dict(data), handle, ensure_ascii=False)
    os.replace(temporary, path)


#: HTTP answers to the anchor edit that a retry cannot change (no access, message gone).
_PERMANENT_HTTP: Final = frozenset({403, 404})


def notice_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def refresh_notice(thread: DigestThread, text: str, api: Callable[..., object]) -> None:
    """Edit the message the thread hangs on to ``text`` when it differs (never raises).

    A thread opened on a message has that message's id, and the message lives in the
    thread's parent channel. An edit does not notify. A failed edit keeps the stored
    digest, so the next tick tries again, unless the failure cannot pass by itself (the
    anchor is gone or belongs to another bot: 403/404, or no parent): that text is then
    stored as done and only a changed list tries again.
    """
    digest = notice_digest(text)
    if digest == thread.notice_sha256:
        return
    try:
        facts = api("GET", f"/channels/{thread.channel_id}")
        parent = facts.get("parent_id") if isinstance(facts, Mapping) else None
        if not isinstance(parent, str) or not parent.isdigit():
            raise ValueError("thread has no parent channel")
        api("PATCH", f"/channels/{parent}/messages/{thread.channel_id}", {"content": text})
    except Exception as error:  # noqa: BLE001 — the notice is a convenience; cards stay in the thread
        permanent = isinstance(error, ValueError) or getattr(error, "code", None) in _PERMANENT_HTTP
        print(f"DIGEST-NOTICE-FAIL thread={thread.channel_id} err={type(error).__name__}"
              f"{' permanent=1' if permanent else ''}", file=sys.stderr)
        if not permanent:
            return
    try:
        with _DayLock(thread.day):
            current = load(thread.day)
            if current is not None and current.channel_id == thread.channel_id:
                _write(replace(current, notice_sha256=digest))
    except OSError as error:  # the next tick edits again; the other threads still get theirs
        print(f"DIGEST-NOTICE-FAIL thread={thread.channel_id} stage=save err={type(error).__name__}", file=sys.stderr)


def wanted_mark(thread: DigestThread, *, pending: int, latest: bool) -> str:
    if pending > 0:
        return MARK_PENDING
    return MARK_SETTLED if latest else MARK_DONE


def settle(
    counts: Mapping[str, int], api: Callable[..., object], *,
    store: DigestStore | None = None,
) -> None:
    """Bring each recent thread's mark in line with its undecided-card count.

    ``counts`` maps a thread id to its undecided cards; a thread missing from it is left
    alone (its count is unknown, so nothing is closed on a guess). Discord renames are
    made only when the mark changes, and a failed rename leaves the stored mark so the
    next tick retries. A separate kind passes its snapshot and save callback in
    ``DigestStore``: a calendar-only digest must never age out a mail digest.
    """
    from . import origin_notice

    snapshot = recent() if store is None else store.threads
    latest = max((thread.day for thread in snapshot), default="")
    for thread in snapshot:
        if thread.channel_id not in counts:
            if thread.day < latest:
                print(f"DIGEST-THREAD-SKIP thread={thread.channel_id} reason=unknown-cards", file=sys.stderr)
            continue
        if thread.day < latest and counts[thread.channel_id] > 0:
            print(f"DIGEST-THREAD-SKIP thread={thread.channel_id} reason=live-cards", file=sys.stderr)
        mark = wanted_mark(thread, pending=counts[thread.channel_id], latest=thread.day == latest)
        if mark == thread.mark:
            continue
        if mark == MARK_DONE and thread.day < latest:
            changed = origin_notice.close_thread(
                api, thread.channel_id, origin_notice.ThreadOutcome.DONE, record_id=f"digest:{thread.day}",
                base_name=thread.name)
        else:
            name = origin_notice.state_thread_name(
                thread.name, PENDING_MARK.strip() if mark == MARK_PENDING else "✅")
            changed = origin_notice.rename_thread(api, thread.channel_id, name, record_id=f"digest:{thread.day}")
        if not changed:
            continue
        if store is not None:
            store.save(replace(thread, mark=mark))
        else:
            with _DayLock(thread.day):
                current = load(thread.day)
                if current is not None and current.channel_id == thread.channel_id:
                    _write(replace(current, mark=mark))
        print(f"DIGEST-THREAD-MARK day={thread.day} mark={mark or 'none'}", file=sys.stderr)
