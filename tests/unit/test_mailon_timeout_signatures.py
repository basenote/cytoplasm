"""A busy webmail page reads as a browser failure, never as an unknown one (2026-12-01).

agent-browser reports a page too slow to answer in its own words: a fixed 30 s CDP limit on an
eval, a 30 s socket read giving up on an open, a 25 s action limit. mailon's FAIL line names no
exception class, so these read `unclassified` and the wrapper said `auth_or_browser_error` -
the code that once sent a repair the wrong way for five days. Kept apart from
test_mailon_failure_split.py, whose cases FS3 replay evidence may pin.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "mail" / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import mail_wrapper_read  # noqa: E402
import mailon_failure  # noqa: E402


@pytest.mark.parametrize(
    ("stderr", "signature", "expected"),
    (
        ("FAIL: agent-browser failed (1): cmd=eval --stdin stderr=\u2717 CDP command timed out: "
         "Runtime.evaluate", "cdp_timeout", "browser_error"),
        ("FAIL: agent-browser failed (1): cmd=open https://webmail.example.invalid/ stderr=\u2717 "
         "Failed to read: Resource temporarily unavailable (os error 11) (after 5 retries - "
         "daemon may be busy or unresponsive)", "browser_daemon_busy", "browser_error"),
        ("FAIL: agent-browser failed (1): cmd=wait --url **/mail stderr=\u2717 Operation timed out. "
         "The page may still be loading or the element may not exist.", "operation_timeout",
         "browser_error"),
        # A fill of the login id field that timed out: nothing was submitted, so not auth.
        ("FAIL: agent-browser failed (1): cmd=fill input[name=\"ipt-id\"] stderr=\u2717 CDP "
         "command timed out: Runtime.callFunctionOn", "cdp_timeout", "browser_error"),
        # The login fields never showed, so nothing was typed: the page, not the credentials
        # (2026-12-13), also when the FAIL line names the exception class.
        ("FAIL: login form (fields and its jQuery) did not appear within 90s",
         "login_form_not_ready", "browser_error"),
        ("FAIL: LoginError: login form (fields and its jQuery) did not appear within 90s",
         "login_form_not_ready", "browser_error"),
        # The same give-up after #325 reworded it (2026-12-15 node, read `unclassified`).
        ("FAIL: login form (fields, jQuery and its ready handler) did not appear within 90s",
         "login_form_not_ready", "browser_error"),
        # mailon's own 90 s limit on one agent-browser call, and the page's script failing on an
        # element it has not built yet: the two FAIL lines of 2026-12-14 that read `unclassified`.
        ("FAIL: agent-browser timed out after 90s: eval --stdin", "command_timeout",
         "browser_error"),
        ("FAIL: agent-browser failed (1): cmd=eval --stdin stderr=\u2717 Evaluation error: "
         "TypeError: Cannot read properties of null (reading 'show')", "page_script_error",
         "browser_error"),
        # Any other error agent-browser printed itself: opening the login page timed out on the
        # network before a field was typed (2026-12-18 04:42Z, read `unclassified`).
        ("FAIL: agent-browser failed (1): cmd=open https://webmail.example.invalid/ stderr=\u2717 "
         "Navigation failed: net::ERR_TIMED_OUT", "agent_browser_error", "browser_error"),
        # A rejected login and the login id field keep their own signature over it.
        ("FAIL: LoginError: rejected (agent-browser failed (1): cmd=click stderr=\u2717 gone)",
         "login_error", "auth_error"),
        ("FAIL: agent-browser failed (1): cmd=fill input[name=\"ipt-id\"] stderr=\u2717 Element not "
         "found", "login_dom_ipt_id", "auth_error"),
        # A login that never left the form stays undecided: it may be a rejected code.
        ("FAIL: login did not leave /integrated/login. url=https://webmail.example.invalid/ "
         "snippet='Sign in'", "login_not_left", "auth_or_browser_error"),
        ("FAIL: login did not leave /integrated/login. url=https://webmail.example.invalid/ "
         "snippet='agent-browser timed out after 90s stderr=\u2717 Evaluation error'",
         "login_not_left", "auth_or_browser_error"),
        # Page text quoted in a rejected login never passes for agent-browser's own error,
        # even when it copies that error line word for word.
        ("FAIL: login did not leave /integrated/login. url=https://webmail.example.invalid/ "
         "snippet='Credentials rejected. CDP command timed out'", "login_not_left",
         "auth_or_browser_error"),
        ("FAIL: login did not leave /integrated/login. url=https://webmail.example.invalid/ "
         "snippet='Credentials rejected. stderr=\u2717 CDP command timed out'", "login_not_left",
         "auth_or_browser_error"),
        ("FAIL: LoginError: login did not leave /integrated/login", "login_error", "auth_error"),
    ),
)
def test_a_slow_page_reads_as_a_browser_failure_not_an_unknown_one(
    stderr: str, signature: str, expected: str
) -> None:
    # Given: the FAIL lines mailon printed on 2026-12-01 (they name no exception class).

    # When: the wrapper reads the stderr of an exit 2.
    found = mail_wrapper_read.classify_stderr(stderr)

    # Then: a busy page is a browser failure, and a rejected login stays an auth failure.
    assert found == signature
    assert mailon_failure.classify_exit_two(found)[0] == expected
