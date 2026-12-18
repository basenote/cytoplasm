"""A run that met a slow webmail waits the slow-site hour whatever its last line says (2026-12-18).

mail-sync-watch opened a fault on the second tick four times for the same slow webmail: #322
(2026-12-13), #324 (12-14), #332 (12-15) and 2026-12-18. Each time the run's last FAIL line was one
the signature list did not know yet, or (12-18) a mailon exit 3 crash that never met the exit 2
split at all, so the line carried no ``error_code=browser_error`` for the cron runner. The run's own
output already said the page was slow (mailon's slow-page retry lines, agent-browser's timeout
errors); the wrapper now reads it as ``slow_page_seen``.

Each case runs mailon's output (stdout log, stderr, exit code) through the real wrapper
``cmd_list``, the real ``mail_sync_watch.main`` and ``cron_timer_run.deliver`` into the fault inbox,
so a gap between any two of them fails here. Kept apart from test_mail_sync_watch.py and
test_cron_timer_slow_site.py, which test one layer each.
"""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

_SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "mail" / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import mail_sync_watch  # noqa: E402
import mail_wrapper  # noqa: E402
from automation import cron_timer, cron_timer_run, fault_inbox  # noqa: E402

START = datetime(2026, 12, 18, 3, 20, tzinfo=UTC)
#: mailon's own warnings when it judged an attempt a slow-page failure (main.cmd_sync), on stdout.
RETRIED = ("2026-12-18 03:24:36,123 [WARNING] mailon: sync attempt 1/2 failed on a slow page after 275s "
           "(agent-browser failed (1): cmd=eval --stdin stderr=\u2717 CDP command timed out: "
           "Runtime.evaluate); retrying once with a fresh browser in 30s\n")
NO_TIME = ("2026-12-18 03:40:39,988 [WARNING] mailon: sync attempt 1 failed after 416s, no time left for a "
           "second one (retry budget 300s, deadline 840s); not retrying: could not resolve inbox folderUid "
           "from DOM after 50 attempt(s)\n")
#: agent-browser's own timeout met earlier in the run (an attachment fetch, a login check).
CDP = ("2026-12-18 01:21:57,287 [INFO] mailon.scraper: in-page fetch timed out (agent-browser failed (1): "
       "cmd=eval --stdin stderr=\u2717 CDP command timed out: Runtime.evaluate); streaming via urllib\n")
QUIET = "2026-12-18 03:20:01,000 [INFO] mailon: skipping 0 uids\n"

SLOW_RUNS = {
    # 2026-12-13 (#322): the login fields never showed.
    "12-13": (2, QUIET, "FAIL: login form (fields and its jQuery) did not appear within 90s"),
    # 2026-12-14 (#324): mailon's own 90 s limit on one agent-browser call.
    "12-14": (2, QUIET, "FAIL: agent-browser timed out after 90s: eval --stdin"),
    # 2026-12-15 (#332): the same login give-up, reworded by #325.
    "12-15": (2, QUIET, "FAIL: login form (fields, jQuery and its ready handler) did not appear within 90s"),
    # 2026-12-18: the slow-page retry crashed on the inbox (exit 3), then a first attempt ran out of time.
    "12-18 retry": (3, RETRIED, "FAIL: could not resolve inbox folderUid from DOM after 49 attempt(s)"),
    "12-18 no time": (3, NO_TIME, "FAIL: could not resolve inbox folderUid from DOM after 50 attempt(s)"),
    # The retry itself ran out of the run's time (main.SyncRetryDeadline, exit 3).
    "retry deadline": (3, RETRIED, "FAIL: sync retry deadline reached (110s left at the retry)"),
    # 2026-12-18 04:42Z: opening the login page died on the network in 40 s, no slow page logged first.
    "12-18 navigation": (2, QUIET, "FAIL: agent-browser failed (1): cmd=open https://webmail.example.invalid/ "
                                   "stderr=\u2717 Navigation failed: net::ERR_TIMED_OUT"),
    # The next agent-browser error nobody has seen yet: the class is held, not that one wording.
    "agent-browser new": (2, QUIET, "FAIL: agent-browser failed (1): cmd=click a.mail stderr=\u2717 Something new"),
    # Last lines nobody has seen yet, after the same slow page: exit 2 and exit 3.
    "new wording": (2, CDP, "FAIL: the mailbox frame answered with something new"),
    "new crash": (3, RETRIED, "FAIL: KeyError: 'folderTree'"),
}

REAL_FAULTS = {
    # A rejected login opens at once, slow page or not.
    "rejected login": (2, CDP, "FAIL: LoginError: login did not leave /integrated/login", 0),
    # A form that never left the login page may be a rejected code or a locked account: never the
    # slow site, even after one, and even when the page text quotes a browser error.
    "locked account": (2, RETRIED, "FAIL: login did not leave /integrated/login. url=https://webmail.example.invalid/ "
                       "snippet='Account locked. stderr=\u2717 CDP command timed out'", 10),
    # A crash or an unknown failure in a run that met no slow page.
    "plain crash": (3, QUIET, "FAIL: database disk image is malformed", 10),
    "unknown": (2, QUIET, "FAIL: the mailbox frame answered with something new", 10),
}


@pytest.fixture
def tick(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """`tick(minutes, mailon_result)` runs one 10-minute tick and returns the fault inbox rows."""
    home = tmp_path / "agent"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    with sqlite3.connect(repo / "data" / "state.db") as db:
        db.execute("CREATE TABLE messages (uid TEXT PRIMARY KEY, folder TEXT NOT NULL DEFAULT 'inbox', "
                   "subject TEXT, sender TEXT, recv_date TEXT, markdown_path TEXT, saved_at INTEGER NOT NULL)")
        db.execute("INSERT INTO messages VALUES ('u-1', 'inbox', 'fixture', 'a@example.invalid', "
                   "'2026-12-18T02:08:17', 'data/mails/f.md', 1)")
    env_file = tmp_path / "env.secrets"
    env_file.write_text("MAILON_ID=DUMMY-id\n", encoding="utf-8")
    monkeypatch.setenv("MAIL_WRAPPER_REPO", str(repo))
    monkeypatch.setenv("MAIL_WRAPPER_PYTHON", sys.executable)
    monkeypatch.setenv("MAIL_WRAPPER_ENV_FILE", str(env_file))
    monkeypatch.setenv(mail_sync_watch.LOCK_ENV, str(tmp_path / "mail-sync.lock"))
    monkeypatch.setenv(mail_sync_watch.CLI_ENV, str(_SCRIPTS / "mail_wrapper.py"))
    monkeypatch.setattr("automation.notice_bot.fault_channel", lambda home=None: "333")
    job = cron_timer.Job("mail-sync-watch", "*/10 7-23 * * *", "mail_sync_watch.py", (), "discord")
    current: list[tuple[int, str, str]] = []
    monkeypatch.setattr(mail_wrapper, "run_mailon", lambda _cfg, _argv: current[0])

    def wrapper(argv: list[str], **kwargs):
        # The watcher hands its held lock to the wrapper it runs; the wrapper here runs in-process.
        monkeypatch.setenv(mail_sync_watch.LOCK_FD_ENV, kwargs["env"][mail_sync_watch.LOCK_FD_ENV])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = mail_wrapper.cmd_list(mail_wrapper.build_parser().parse_args(argv[2:]))
        return mail_sync_watch.subprocess.CompletedProcess(argv, rc, out.getvalue(), "")

    monkeypatch.setattr(mail_sync_watch.subprocess, "run", wrapper)

    def run(minutes: int, result: tuple[int, str, str]) -> list[tuple[str, int]]:
        current[:] = [result]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = mail_sync_watch.main()
        assert cron_timer_run.deliver(home, job, rc, out.getvalue().strip(), send=_no_post,
                                      now=START + timedelta(minutes=minutes)) == ""
        path = fault_inbox.ledger_path(home)
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [(row["kind"], row["count"]) for row in rows]

    return run


def _no_post(*_: str) -> None:
    raise AssertionError("an inbox install posts no failure to any channel")


@pytest.mark.parametrize("name", SLOW_RUNS)
def test_a_run_that_met_a_slow_page_waits_the_hour(tick, name: str) -> None:
    rc, stdout, stderr = SLOW_RUNS[name]
    # Given / When: two ticks in a row end the same way, as on 2026-12-18 03:33Z and 03:40Z.
    assert tick(0, (rc, stdout, stderr)) == []
    # Then: the second one still opens nothing; the slow site is a fault only once it lasts an hour.
    assert tick(10, (rc, stdout, stderr)) == []
    for minutes in range(20, 60, 10):
        assert tick(minutes, (rc, stdout, stderr)) == []
    assert tick(60, (rc, stdout, stderr)) == [("fault-open", 7)]


@pytest.mark.parametrize("name", REAL_FAULTS)
def test_a_real_fault_opens_as_before(tick, name: str) -> None:
    rc, stdout, stderr, second = REAL_FAULTS[name]
    opened = [tick(minutes, (rc, stdout, stderr)) for minutes in (0, 10)]
    # Then: a rejected login on its first tick, anything else on the second; never held for the hour.
    expected = [[("fault-open", 1)], [("fault-open", 1)]] if second == 0 else [[], [("fault-open", 2)]]
    assert opened == expected


def test_a_healthy_tick_after_a_slow_spell_writes_nothing(tick) -> None:
    rc, stdout, stderr = SLOW_RUNS["12-18 retry"]
    tick(0, (rc, stdout, stderr))
    tick(10, (rc, stdout, stderr))
    ok = (0, QUIET + "OK: 0 new mail(s) (retries: 0 recovered, 0 still failing)\n", "")
    assert tick(20, ok) == []
