"""CLI entry point for mailon.kr backup/sync."""
from __future__ import annotations

import dataclasses

import argparse
import json
import logging
import signal
import sys
import time
import traceback
from collections.abc import Generator
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path


# --- Windows console UTF-8 fix --------------------------------------------
# On Windows, python.exe's stdout defaults to cp949 / cp1252 which mangles
# Korean text. Re-wrap stdout/stderr as UTF-8 when running interactively.
# (Has no effect when redirected or in Task Scheduler.)
if sys.platform == "win32":
    for _stream_name in ("stdout", "stderr"):
        _s = getattr(sys, _stream_name, None)
        _reconf = getattr(_s, "reconfigure", None)
        if callable(_reconf):
            try:
                _reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass

from . import send_lock
from .browser import AgentBrowser, BrowserError, unique_session_name
from .config import PROJECT_ROOT, env_seconds, load_config, load_totp_secret
from .login import LoginError, login
from .folders import resolve_folder_uid, select_drafts_folder, select_user_folders
from .heal import backfill_bcc, backfill_large_links, prune_buttons
from .resolve import parse_candidates, resolve_name
from .scraper import INBOX_WAIT_S, SYNC_LARGE_DOWNLOAD_BUDGET_S, InboxScraper, SyncStop
from .send import (
    ComposeSender,
    SendRequest,
    SendSafetyError,
    SendValidationError,
    failure_details,
    record_send_failure,
    record_send_result,
)
from .state import StateDB
from .totp import generate_code, seconds_until_next_code
from .writer import write_mail


log = logging.getLogger("mailon")


def _setup_logging(logs_dir: Path, level: str = "INFO", stream=None) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    logfile = logs_dir / f"sync-{datetime.now().strftime('%Y-%m-%d')}.log"

    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    root = logging.getLogger()
    root.setLevel(level)
    # Clear existing handlers to avoid duplication on repeated runs
    root.handlers.clear()

    fh = logging.FileHandler(logfile, encoding="utf-8")
    fh.setFormatter(logging.Formatter(fmt))
    root.addHandler(fh)

    ch = logging.StreamHandler(stream or sys.stdout)
    ch.setFormatter(logging.Formatter(fmt))
    root.addHandler(ch)


def _make_browser(cfg) -> AgentBrowser:
    return AgentBrowser(
        session_name=unique_session_name(cfg.session_name),
        headless=cfg.headless,
        ephemeral=True,
    )


def _split_addresses(values: list[str]) -> tuple[str, ...]:
    """Normalize CLI address args: the triage gate passes ONE comma-joined
    string (--to "a, b, c"); humans may pass repeated --to flags. Accept both."""
    out: list[str] = []
    for value in values:
        for part in value.replace(";", ",").split(","):
            addr = part.strip()
            if addr:
                out.append(addr)
    return tuple(out)


def _make_send_browser(cfg) -> AgentBrowser:
    """Sends get their OWN browser session: sharing the sync session let a
    concurrent send kill a running sent-folder sync (2026-07-20), and sharing one
    fixed send session let two concurrent sends overwrite each other's login form
    (2026-09-07)."""
    return AgentBrowser(
        session_name=unique_session_name(f"{cfg.session_name}-send"),
        headless=cfg.headless,
        ephemeral=True,
    )


def _make_resolve_browser(cfg) -> AgentBrowser:
    """Recipient resolution opens compose too, so it needs its own session as well."""
    return AgentBrowser(
        session_name=unique_session_name(f"{cfg.session_name}-resolve"),
        headless=cfg.headless,
        ephemeral=True,
    )


# --------------------------------------------------------- commands


def cmd_totp(args) -> int:
    """Print the current TOTP code. Useful to compare with your phone.

    Only MAILON_TOTP_SECRET is required; ID/PW may be empty.
    """
    secret = load_totp_secret()
    code = generate_code(secret)
    remaining = seconds_until_next_code()
    print(f"TOTP code: {code}  (valid for {remaining}s more)")
    return 0


def cmd_login_only(args) -> int:
    """Just log in, verify we reach the mailbox, then exit."""
    cfg = load_config()
    _setup_logging(cfg.logs_dir)
    browser = _make_browser(cfg)
    try:
        login(browser, cfg)
        url = browser.current_url()
        log.info("login OK. current url: %s", url)
        print(f"OK: {url}")
        return 0
    except LoginError as e:
        log.error("login failed: %s", e)
        print(f"FAIL: {e}", file=sys.stderr)
        return 2
    finally:
        browser.close()


def cmd_probe(args) -> int:
    """Log in, navigate inbox, and dump AX-tree + HTML to logs/ for inspection."""
    cfg = load_config()
    _setup_logging(cfg.logs_dir)
    browser = _make_browser(cfg)
    try:
        login(browser, cfg)
        scraper = InboxScraper(browser, cfg.attachments_dir, all_folders=False)
        scraper.resolve_inbox_folder_uid()
        out = scraper.probe_and_dump(cfg.logs_dir)
        print(f"probe saved: {out}")
        return 0
    except Exception as e:
        log.error("probe failed: %s\n%s", e, traceback.format_exc())
        print(f"FAIL: {e}", file=sys.stderr)
        return 2
    finally:
        browser.close()



_VALID_FOLDERS = ("inbox", "sent", "user", "drafts", "all")


def _parse_folders(csv: str) -> list[str]:
    folders = [token.strip() for token in csv.split(",") if token.strip()]
    invalid = [token for token in folders if token not in _VALID_FOLDERS]
    if invalid or not folders or ("all" in folders and len(folders) != 1):
        raise ValueError(
            f"invalid --folders value {csv!r} (allowed: {','.join(_VALID_FOLDERS)})")
    return folders


def _sync_summary_line(new_count: int, retry_ok: int, retry_fail: int) -> str:
    # Contract line parsed by skills/mail/scripts/mailon_interface.py:
    #   r"^OK: (?P<new>\d+) new mail\(s\)"  — keep the prefix EXACT.
    return (f"OK: {new_count} new mail(s) "
            f"(retries: {retry_ok} recovered, {retry_fail} still failing)")


def _sync_folder(db: StateDB, scraper: InboxScraper, cfg, limit: int,
                 project_root: Path, full_scan: bool = False) -> int:
    """Fetch/write/record every new mail of one folder. Returns new-mail count.

    uid is a GLOBAL primary key in state.db; a uid already recorded under a
    DIFFERENT folder is written as markdown but NOT re-recorded (would clobber
    the other folder's row). Real fix = (folder, uid) composite key migration.
    """
    label = scraper.folder_label
    skip = db.existing_uids() if scraper.all_folders else db.existing_uids(folder=label)
    # A draft is the lowest priority: the same uid seen in any other folder replaces its 'drafts' row.
    log.info("[%s] %d already-saved uids will be skipped", label, len(skip))
    new_count = 0
    mails = scraper.iter_new_mails(skip, limit=limit, state_db=db, full_scan=full_scan)
    try:
        for mail in mails:
            if not mail.uid or mail.uid == "None":
                log.warning("skipping mail with empty uid")
                continue
            stored = db.message_row(mail.uid) if mail.uid not in skip else None
            if stored is not None and stored.get("folder") != "drafts":
                log.warning("[%s] uid %s already recorded under another folder; "
                            "markdown only (no DB row)", label, mail.uid)
                skip.add(mail.uid)  # within-run dedupe
                write_mail(mail, cfg.mails_dir, project_root)
                continue
            _save_mail(db, mail, cfg, project_root)
            skip.add(mail.uid)
            new_count += 1
    except SyncStop:
        scraper.stopping = True  # closing the generator below shows it only a GeneratorExit
        raise
    finally:
        # Unwind a suspended read before the browser closes, even if writing raises.
        if isinstance(mails, Generator):
            mails.close()
    return new_count


def _save_mail(db: StateDB, mail, cfg, project_root: Path) -> None:
    md_path = write_mail(mail, cfg.mails_dir, project_root)
    db.record_message(
        mail.uid,
        folder=mail.folder,
        subject=mail.subject,
        sender=mail.sender,
        recv_date=(mail.date.isoformat() if mail.date else ""),
        markdown_path=str(md_path.relative_to(project_root)),
    )


def _sync_user_folders(db: StateDB, scraper: InboxScraper, cfg, limit: int,
                       project_root: Path, since_days: int) -> int:
    """Save new mails of the user folders received in the last ``since_days`` days.

    Issue #251: webmail rules file mail straight into user folders, past the inbox.
    Trash, spam and drafts are never collected, nor a folder whose name is unknown;
    nothing older than the cutoff is fetched, so a first run does not backfill.
    Each user folder is listed on its own, so inbox volume never hides its mail."""
    since = datetime.now() - timedelta(days=since_days)
    since_millis = int(since.timestamp() * 1000)
    known = {scraper.folder_uid or "", scraper.sent_uid or ""} - {""}
    folders = select_user_folders(scraper.browser, exclude_uids=known)
    skip = db.all_uids() - db.existing_uids(folder="drafts")  # a draft's row gives way to this folder's mail
    new_refs = []
    for uid, name in folders.items():
        db.record_folder(uid, name=name)
        refs, capped = scraper.list_recent_folder(uid, since_millis)
        if capped:
            log.warning("[user] folder %s: page cap reached before the %d-day cutoff; newest rows only",
                        uid, since_days)
        new_refs.extend(ref for ref in refs if ref.uid not in skip)
    log.info("[user] %d folder(s), %d new mail(s) since %s", len(folders), len(new_refs),
             since.date().isoformat())
    new_count = 0
    for ref in new_refs[:limit] if limit else new_refs:
        with scraper.collecting(ref, db) as mail:
            if mail is not None:
                _save_mail(db, mail, cfg, project_root)
                new_count += 1
    return new_count


def _sync_drafts(db: StateDB, scraper: InboxScraper, cfg, limit: int, project_root: Path) -> int:
    """Make the stored drafts match the drafts box (2026-12-09, review of #296). Returns drafts (re)read.

    A draft is read when new, or again when the list shows another subject or date (the owner edited it);
    its row keeps the list's date so the next run compares like with like. Only after a complete list are
    stored drafts no longer in the box forgotten (sent or deleted). A uid stored under another folder is that
    folder's mail and is left alone."""
    refs, complete = scraper.list_whole_folder(scraper.folder_uid or "")
    fetched = 0
    for ref in refs:
        if limit and fetched >= limit:
            break
        row = db.message_row(ref.uid)
        listed_date = ref.date.isoformat() if ref.date else ""
        if row is not None and (row.get("folder") != "drafts"
                                or (row.get("subject"), row.get("recv_date")) == (ref.subject, listed_date)):
            continue
        with scraper.collecting(ref, db, label="[drafts] ") as mail:
            if mail is not None:
                _save_mail(db, dataclasses.replace(mail, date=ref.date or mail.date), cfg, project_root)
                fetched += 1
    if complete:
        gone = db.existing_uids(folder="drafts") - {ref.uid for ref in refs}
        for uid in gone:
            db.delete_message(uid)
        log.info("[drafts] %d listed, %d (re)read, %d no longer in the box forgotten", len(refs), fetched, len(gone))
    else:
        log.warning("[drafts] the drafts list did not read to its end; no stored draft was forgotten")
    return fetched


class SyncTerminated(SyncStop):
    """The caller asked the sync to stop (SIGTERM from the wrapper's timeout)."""


def _raise_terminated(signum, _frame) -> None:
    raise SyncTerminated(f"terminated by signal {signum} (caller timeout)")


# One more attempt inside the same sync run, for a page that was only slow (2026-11-30 on):
# agent-browser 0.38.1 ends every eval at a fixed 30 s CDP limit and every open at a fixed
# 30 s socket read, neither settable from here, and on 2026-12-01 6 of 20 afternoon runs died
# on one of them while login had worked every time. The browser markers are agent-browser's
# own stderr as BrowserError quotes it ("stderr=" + its "✗ " error prefix), so page text in
# a message can never pass for one; anything else, a rejected login above all, ends the run.
_TRANSIENT_BROWSER_FAILURES = (
    "stderr=✗ CDP command timed out",
    "stderr=✗ Failed to read: Resource temporarily unavailable",
)
_INBOX_UID_UNRESOLVED = "could not resolve inbox folderUid"
#: Pause before the second attempt: one TOTP step, so the next login never reuses a code.
SYNC_RETRY_PAUSE_S = 30.0
#: Retry only a first attempt that ended within this long: 300 s + the pause + the slowest
#: whole successful run seen on the node (537 s, 2026-11-26) stays inside the wrapper's 900 s.
SYNC_RETRY_WITHIN_S = 300.0
#: The second attempt is cut at this many seconds from the run's start and recorded as failed,
#: a minute before the wrapper's default 900 s timeout would kill the process.
SYNC_RETRY_DEADLINE_S = 840.0
#: The retry phase of failed attachments stops this many seconds after the run started: it
#: starts no file after that and cuts the one streaming (scraper.RETRY_LARGE_DOWNLOAD_BUDGET_S
#: per file). Over 14 days to 2026-12-09, 99 % of successful runs ended within 250 s and the
#: steps after the retry phase took at most 1 s, so 600 s leaves the 840 s deadline above and
#: the wrapper's 900 s untouched.
SYNC_RETRY_PHASE_END_S = 600.0


class SyncRetryDeadline(SyncStop):
    """The second attempt ran into SYNC_RETRY_DEADLINE_S; the alarm fires only once."""


def _arm_retry_deadline(seconds: float) -> bool:
    """End the running attempt after ``seconds`` with SyncRetryDeadline (POSIX only)."""
    if not hasattr(signal, "SIGALRM"):
        return False

    def _expire(_signum, _frame) -> None:
        raise SyncRetryDeadline(f"sync retry deadline reached ({seconds:.0f}s left at the retry)")

    signal.signal(signal.SIGALRM, _expire)
    signal.alarm(max(1, int(seconds)))
    return True


def _transient_sync_failure(error: BaseException) -> bool:
    """A slow-page failure worth one fresh attempt; never a login rejection, and never once
    the credentials were submitted (a retry would send them a second time)."""
    if isinstance(error, BrowserError):
        return (not error.credentials_submitted
                and any(marker in str(error) for marker in _TRANSIENT_BROWSER_FAILURES))
    return (isinstance(error, RuntimeError) and not isinstance(error, LoginError)
            and str(error).startswith(_INBOX_UID_UNRESOLVED))


def _sync_once(browser: AgentBrowser, cfg, db: StateDB, folders: list[str], args,
               since_days: int | None, counted: list[int], *,
               retry_until: float | None = None) -> tuple[int, int]:
    """One login-to-backfill pass; ``counted[0]`` grows as folders finish, so the mails a
    failed attempt already saved stay counted (the next attempt skips them as saved).
    ``retry_until`` (time.monotonic()) ends the failed-attachment retry phase."""
    login(browser, cfg)
    all_folders = folders == ["all"]
    unread_uids: set[str] = set()
    scraper = InboxScraper(
        browser,
        cfg.attachments_dir,
        folder_label="all" if all_folders else "inbox",
        all_folders=all_folders,
        large_download_budget_s=SYNC_LARGE_DOWNLOAD_BUDGET_S,
        inbox_wait_s=env_seconds("MAILON_INBOX_WAIT_S", INBOX_WAIT_S),
        unread_uids=unread_uids,
    )
    # Inbox uid is resolved unconditionally: cheap, proven, and the sent
    # folder inference (allFolder histogram) needs it as the exclusion uid.
    scraper.resolve_inbox_folder_uid()

    limit = args.limit if args.limit is not None else cfg.max_mails_per_run
    full_scan = args.full_scan

    folder_uids: dict[str, str] = {}
    sent_uid = None
    if all_folders or "sent" in folders or "user" in folders:
        # The all-folder and user-folder walks need it too: a sent mail stays folder 'sent'.
        sent_uid = resolve_folder_uid(
            browser, "보낸메일함",
            inbox_uid=scraper.folder_uid or "",
            account_email=cfg.mailon_id,
        )
        scraper.sent_uid = sent_uid
    if all_folders or "inbox" in folders:
        counted[0] += _sync_folder(db, scraper, cfg, limit, PROJECT_ROOT, full_scan)
    if not all_folders and "drafts" in folders:
        # The drafts box (2026-12-09), read only: stored as folder 'drafts', which triage, the digest and the
        # attachment archive never read.
        drafts_uid = select_drafts_folder(browser)
        if drafts_uid:
            drafts_scraper = InboxScraper(
                browser, cfg.attachments_dir, folder_label="drafts", all_folders=False,
                large_download_budget_s=SYNC_LARGE_DOWNLOAD_BUDGET_S, unread_uids=unread_uids)
            drafts_scraper.folder_uid = drafts_uid
            counted[0] += _sync_drafts(db, drafts_scraper, cfg, limit, PROJECT_ROOT)

    if not all_folders and "sent" in folders:
        if sent_uid:
            folder_uids["sent"] = sent_uid
            sent_scraper = InboxScraper(
                browser, cfg.attachments_dir, folder_label="sent", all_folders=False,
                large_download_budget_s=SYNC_LARGE_DOWNLOAD_BUDGET_S, unread_uids=unread_uids)
            sent_scraper.folder_uid = sent_uid
            counted[0] += _sync_folder(db, sent_scraper, cfg, limit, PROJECT_ROOT, full_scan)
        # unresolvable -> warning already logged; sync stays fail-open
    if "user" in folders:
        user_scraper = InboxScraper(
            browser, cfg.attachments_dir, folder_label="user", all_folders=True,
            large_download_budget_s=SYNC_LARGE_DOWNLOAD_BUDGET_S, unread_uids=unread_uids)
        user_scraper.folder_uid, user_scraper.sent_uid = scraper.folder_uid, sent_uid
        counted[0] += _sync_user_folders(db, user_scraper, cfg, limit, PROJECT_ROOT, since_days)

    # Retry previously-failed attachments (global, once per run).
    retry_ok, retry_fail = scraper.retry_failed_attachments(db, deadline=retry_until)
    if retry_ok or retry_fail:
        log.info("attachment retry phase: %d succeeded, %d still failing",
                 retry_ok, retry_fail)
    prune_buttons(db, PROJECT_ROOT, cfg.attachments_dir)
    backfill_large_links(db, scraper, cfg.mails_dir, PROJECT_ROOT, folder_uids=folder_uids)
    backfill_bcc(db, scraper, PROJECT_ROOT, folder_uids=folder_uids)
    return retry_ok, retry_fail


def _sync_failed(db: StateDB, run_id: int, new_count: int, error: BaseException) -> int:
    """Record a failed run exactly as before the retry existed: 2 browser/login, 3 crash."""
    if isinstance(error, (LoginError, BrowserError)):
        db.finish_run(run_id, status="fail", new_mails=new_count, error=str(error))
        log.error("sync failed: %s", error)
        print(f"FAIL: {error}", file=sys.stderr)
        return 2
    trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    db.finish_run(run_id, status="fail", new_mails=new_count, error=f"{error}\n{trace}")
    log.error("sync crashed: %s\n%s", error, trace)
    print(f"FAIL: {error}", file=sys.stderr)
    return 3


def cmd_sync(args) -> int:
    """Full sync: log in, save new mails from the requested folders as Markdown.

    A slow-page failure of the first attempt gets one more attempt with a fresh browser
    (``_transient_sync_failure``); a second failure, or any other failure, ends the run
    with the same exit code and record as before.
    """
    cfg = load_config()
    _setup_logging(cfg.logs_dir)
    db = StateDB(cfg.state_db_path)
    run_id = db.start_run()
    started = time.monotonic()
    # SIGTERM ends the sync through the failure path below, so the run is recorded and
    # `finally` closes the browser (2026-10-13: killed syncs left both behind).
    signal.signal(signal.SIGTERM, _raise_terminated)

    since_days = getattr(args, "since_days", None)
    try:
        folders = _parse_folders(args.folders)
        if ("user" in folders) != (since_days is not None) or (since_days is not None and since_days < 1):
            raise ValueError("--folders user needs --since-days N (N >= 1), and only it takes one")
    except ValueError as e:
        db.finish_run(run_id, status="fail", error=str(e))
        print(f"FAIL: {e}", file=sys.stderr)
        return 2

    counted = [0]
    pause_s = env_seconds("MAILON_SYNC_RETRY_PAUSE_S", SYNC_RETRY_PAUSE_S)
    within_s = env_seconds("MAILON_SYNC_RETRY_WITHIN_S", SYNC_RETRY_WITHIN_S)
    deadline_s = env_seconds("MAILON_SYNC_RETRY_DEADLINE_S", SYNC_RETRY_DEADLINE_S)
    retry_until = started + env_seconds("MAILON_SYNC_RETRY_PHASE_END_S", SYNC_RETRY_PHASE_END_S)
    for attempt in (1, 2):
        failure: BaseException | None = None
        browser = _make_browser(cfg)
        armed = attempt == 2 and _arm_retry_deadline(deadline_s - (time.monotonic() - started))
        try:
            retry_ok, retry_fail = _sync_once(browser, cfg, db, folders, args, since_days, counted,
                                              retry_until=retry_until)
        except (Exception, SyncStop) as e:  # classified by _sync_failed, as before
            failure = e
        finally:
            if armed:
                signal.alarm(0)
        try:
            browser.close()
        except SyncTerminated as stopped:  # the caller's timeout still ends with a record
            failure = failure or stopped
        if failure is None:
            break
        elapsed = time.monotonic() - started
        if attempt == 1 and _transient_sync_failure(failure):
            if elapsed > within_s or elapsed + pause_s >= deadline_s:
                log.warning("sync attempt 1 failed after %.0fs, no time left for a second one "
                            "(retry budget %.0fs, deadline %.0fs); not retrying: %s",
                            elapsed, within_s, deadline_s, failure)
            else:
                log.warning("sync attempt 1/2 failed on a slow page after %.0fs (%s); "
                            "retrying once with a fresh browser in %.0fs",
                            elapsed, failure, pause_s)
                try:
                    time.sleep(pause_s)
                    continue
                except SyncTerminated as stopped:
                    failure = stopped
        return _sync_failed(db, run_id, counted[0], failure)

    new_count = counted[0]
    db.finish_run(run_id, status="ok", new_mails=new_count)
    att_stats = db.attachment_stats()
    log.info("sync OK: %d new mail(s); attachments ok=%d fail=%d",
             new_count, att_stats["ok"], att_stats["fail"])
    print(_sync_summary_line(new_count, retry_ok, retry_fail))
    return 0


def cmd_status(args) -> int:
    """Show current state: count of stored mails + last run info.

    Does NOT require credentials - reads only from the local SQLite DB.
    """
    from .config import PROJECT_ROOT as _ROOT
    state_db_path = _ROOT / "data" / "state.db"
    if not state_db_path.exists():
        print("No database yet. Run a sync first.")
        return 0

    db = StateDB(state_db_path)
    import sqlite3
    conn = sqlite3.connect(state_db_path)
    conn.row_factory = sqlite3.Row

    print(f"Saved mails: {db.message_count('inbox')}")
    print(f"Sent mails: {db.message_count('sent')}")
    row = conn.execute(
        "SELECT * FROM runs ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        print("No runs recorded yet.")
    else:
        print(
            f"Last run #{row['run_id']}: status={row['status']} "
            f"new={row['new_mails']} "
            f"started={datetime.fromtimestamp(row['started_at']).isoformat(timespec='seconds')} "
            + (f"finished={datetime.fromtimestamp(row['finished_at']).isoformat(timespec='seconds')} "
               if row['finished_at'] else "")
        )
        if row["error"]:
            print(f"  error: {row['error'][:300]}")
    conn.close()
    return 0


def cmd_send(args) -> int:
    if not args.dry_run and not args.confirm_send:
        _print_send_error(args.json, "confirmation_required")
        return 1

    cfg = load_config()
    _setup_logging(cfg.logs_dir, stream=sys.stderr if args.json else sys.stdout)
    try:
        if args.dry_run:
            return _perform_send(args, cfg)
        # Only the irreversible step is serialized. The loser of a race re-runs its own
        # duplicate check and finds the winner's mail already in the mailbox.
        with send_lock.hold(send_lock.lock_path(cfg.data_dir)):
            return _perform_send(args, cfg)
    except (LoginError, BrowserError, SendSafetyError, SendValidationError) as error:
        # 2026-09-07: an auth_error that blocked an approved mail left no line in the log
        # file, because this branch only ever wrote to stdout/stderr.
        log.error("send failed [%s]: %s", type(error).__name__, error)
        _print_send_error(args.json, error)
        if not args.dry_run:
            try:
                record_send_failure(cfg.logs_dir, _send_error_payload(error))
            except OSError as record_error:
                log.warning("send-attempts failure line not written: %s", record_error)
        return 2


def _perform_send(args, cfg) -> int:
    browser = _make_send_browser(cfg)
    try:
        request = SendRequest(
            recipients=_split_addresses(args.to),
            cc=_split_addresses(args.cc),
            bcc=_split_addresses(getattr(args, "bcc", [])),
            subject=args.subject,
            body=args.body,
            body_html=args.body_html,
            attachments=tuple(Path(item) for item in args.attachment),
        )
        login(browser, cfg)
        browser.clear_network_requests()
        result = ComposeSender(browser).send(request, dry_run=args.dry_run)
        record_send_result(cfg.logs_dir, result)
        if args.json:
            print(result.to_json())
        else:
            print(f"OK: {result.status}; POST={result.network_post_count}")
        return 0
    finally:
        browser.close()


_SAFE_SEND_ERROR_MESSAGES = {
    "confirmation_required": "실제 발송에는 명시적인 발송 확인이 필요합니다.",
    "validation_error": "메일 입력값을 확인한 후 다시 시도하세요.",
    "attachment_invalid": "첨부 파일이 존재하는 일반 파일인지 확인한 후 새 초안을 만드세요.",
    "attachment_unsupported": (
        "현재 첨부 업로드 기능을 사용할 수 없습니다. "
        "첨부를 제거하거나 기능이 활성화된 후 다시 시도하세요."
    ),
    "attachment_upload_failed": "첨부 업로드에 실패했습니다. 잠시 후 다시 시도하세요.",
    "auth_error": "메일 서비스 인증에 실패했습니다. 재인증 후 다시 시도하세요.",
    "external_service_error": "메일 서비스 또는 브라우저 연결에 실패했습니다. 잠시 후 다시 시도하세요.",
    "send_failed": "메일 발송에 실패했습니다. 잠시 후 다시 시도하세요.",
}


def _send_error_payload(error: BaseException | str) -> dict:
    """Return a stable, provider-neutral error contract without raw details."""
    cause = None
    if isinstance(error, str):
        error_code = error
        stage = "validation" if error == "confirmation_required" else "send"
        retryable = error != "confirmation_required"
    elif isinstance(error, LoginError):
        error_code, stage, retryable = "auth_error", "authentication", False
        cause = "login_failed"
    elif isinstance(error, BrowserError) and not isinstance(error, SendSafetyError):
        error_code, stage, retryable = "external_service_error", "provider", True
        cause = "browser_command_failed"
    else:
        error_code = str(getattr(error, "error_code", "send_failed"))
        stage = str(getattr(error, "stage", "send"))
        retryable = bool(getattr(error, "retryable", True))
        cause = getattr(error, "cause", None)
    payload = {
        "status": "error",
        "error_code": error_code,
        "stage": stage,
        "retryable": retryable,
        "message": _SAFE_SEND_ERROR_MESSAGES.get(
            error_code, _SAFE_SEND_ERROR_MESSAGES["send_failed"]
        ),
    }
    # 2026-10-12: two approved sends stopped and the record could not say whether
    # login or the webmail page failed. A fixed cause code names the check; the
    # free-text message still never leaves the log file.
    if isinstance(cause, str) and cause:
        payload["cause"] = cause
    if isinstance(error, BaseException):
        payload.update(failure_details(error))
        if isinstance(error, LoginError):
            payload["step"] = "login"
    return payload


def _print_send_error(json_mode: bool, error: BaseException | str) -> None:
    payload = _send_error_payload(error)
    if json_mode:
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    else:
        print(
            f"FAIL [{payload['error_code']}]: {payload['message']}",
            file=sys.stderr,
        )


def cmd_resolve(args) -> int:
    """Resolve a recipient name to email candidates via compose autocomplete.

    Read-only: opens compose, types the name, scrapes the suggestion grid.
    Nothing is submitted.
    """
    cfg = load_config()
    _setup_logging(cfg.logs_dir, stream=sys.stderr if args.json else sys.stdout)
    browser = _make_resolve_browser(cfg)
    try:
        login(browser, cfg)
        cells, post_count = resolve_name(browser, args.name)
        candidates = parse_candidates(cells, args.name)
        if args.json:
            print(json.dumps({
                "status": "ok",
                "query": args.name,
                "candidates": [asdict(c) for c in candidates],
                "post_count": post_count,
            }, separators=(",", ":")))
        else:
            for c in candidates:
                print(f'{c.group}\t"{c.name}" <{c.email}>\t{c.org}')
            print(f"OK: {len(candidates)} candidate(s) for {args.name!r}; "
                  f"POST={post_count}")
        return 0
    except (LoginError, BrowserError) as error:
        _print_send_error(args.json, error)
        return 2
    finally:
        browser.close()


# ----------------------------------------------------------- dispatch


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m mailon.main",
        description="Automated mailon.kr inbox backup + incremental sync.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("totp", help="print current TOTP code")
    sub.add_parser("login", help="log in and stop (smoke-test credentials)")
    sub.add_parser("probe", help="dump inbox HTML / AX-tree for inspection")

    s_sync = sub.add_parser(
        "sync", help="log in + save new mails (normal cron mode)"
    )
    s_sync.add_argument(
        "--limit", type=int, default=None,
        help="max mails to process PER FOLDER this run "
             "(default: config MAX_MAILS_PER_RUN)",
    )
    s_sync.add_argument(
        "--folders", default="inbox,sent",
        help="comma-separated folders to sync: inbox,sent,user,drafts; or all (default: inbox,sent). "
             "drafts = the drafts box, stored as folder 'drafts' (read only, never triaged). "
             "user = the user folders (never trash, spam, drafts) within --since-days",
    )
    s_sync.add_argument(
        "--since-days", type=int, default=None,
        help="with --folders ...,user: collect user-folder mail received in the last N days only",
    )
    s_sync.add_argument(
        "--full-scan", action="store_true",
        help="walk every list page instead of stopping at the first page of "
             "already-saved mails (picks up older unsaved mails; slow on big folders)",
    )

    s_send = sub.add_parser("send", help="compose a mail with an explicit dry-run mode")
    s_send.add_argument("--to", action="append", required=True)
    s_send.add_argument("--cc", action="append", default=[])
    s_send.add_argument("--bcc", action="append", default=[])
    s_send.add_argument("--subject", required=True)
    s_send.add_argument("--body", required=True)
    s_send.add_argument("--body-html", default="",
                        help="HTML put in the editor instead of --body (the gate still checks --body)")
    s_send.add_argument("--attachment", action="append", default=[])
    s_send.add_argument("--dry-run", action="store_true")
    s_send.add_argument("--confirm-send", action="store_true")
    s_send.add_argument("--json", action="store_true")

    s_resolve = sub.add_parser(
        "resolve",
        help="recipient name→email autocomplete resolution (read-only)",
    )
    s_resolve.add_argument(
        "--name", required=True,
        help="recipient name to type into the compose To field",
    )
    s_resolve.add_argument("--json", action="store_true")

    sub.add_parser("status", help="show DB state + last run result")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.cmd == "totp":
            return cmd_totp(args)
        if args.cmd == "login":
            return cmd_login_only(args)
        if args.cmd == "probe":
            return cmd_probe(args)
        if args.cmd == "sync":
            return cmd_sync(args)
        if args.cmd == "status":
            return cmd_status(args)
        if args.cmd == "send":
            return cmd_send(args)
        if args.cmd == "resolve":
            return cmd_resolve(args)
    except RuntimeError as e:
        # Config errors, etc.
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
