"""The login fill never puts a value on agent-browser's command line or into a failure message.

PR #274 review follow-up (2026-12-01): ``AgentBrowser.fill`` passed the value as an argv
positional, so while the password field was being filled ``ps`` showed the password, and a
failed or timed-out fill quoted it in ``BrowserError`` (``cmd=fill input[name="ipt-pw"] <value>``),
which mailon writes to its log, to ``runs.error`` in state.db and to its ``FAIL:`` stderr line.
The fake agent-browser below records its own argv (what ``ps`` shows) and stdin, and on failure
echoes everything it got back on stderr, so a message that quotes stderr is checked too.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_VENDOR = Path(__file__).resolve().parents[2] / "skills" / "mail" / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

from mailon.browser import AgentBrowser, BrowserError  # noqa: E402

_SECRET = "Fake-pw 7%q'\"x"
_FIELD = 'input[name="ipt-pw"]'

_STUB = f"""#!{sys.executable}
import json, os, sys, time
data = sys.stdin.read()
with open(os.environ["AB_STUB_RECORD"], "a", encoding="utf-8") as out:
    out.write(json.dumps({{"argv": sys.argv[1:], "stdin": data}}) + "\\n")
mode = os.environ["AB_STUB_MODE"]
if mode == "hang":
    time.sleep(30)
if mode == "fail":
    sys.stderr.write("✗ CDP command timed out: " + " ".join(sys.argv[1:]) + " " + data + "\\n")
    sys.exit(1)
print('"filled"')
"""


@pytest.fixture
def browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[AgentBrowser, Path]:
    stub = tmp_path / "agent-browser"
    stub.write_text(_STUB, encoding="utf-8")
    stub.chmod(0o755)
    record = tmp_path / "calls.jsonl"
    monkeypatch.setenv("AB_STUB_RECORD", str(record))
    return AgentBrowser(session_name="t", executable=str(stub), timeout=5), record


def _calls(record: Path) -> list[dict]:
    return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]


def test_fill_hands_the_value_over_stdin_never_argv(browser, monkeypatch) -> None:
    ab, record = browser
    monkeypatch.setenv("AB_STUB_MODE", "ok")

    ab.fill(_FIELD, _SECRET)

    (call,) = _calls(record)
    assert not any(_SECRET in arg for arg in call["argv"])
    assert json.dumps(_SECRET) in call["stdin"]  # the value still reaches the page


def test_failed_fill_names_the_field_but_not_the_value(browser, monkeypatch) -> None:
    ab, _record = browser
    monkeypatch.setenv("AB_STUB_MODE", "fail")

    with pytest.raises(BrowserError) as caught:
        ab.fill(_FIELD, _SECRET)

    message = str(caught.value)
    assert _SECRET not in message and json.dumps(_SECRET) not in message
    # login's timed-out retry and the sync's transient-failure retry still read it
    assert "stderr=✗ CDP command timed out" in message
    assert _FIELD in message


def test_timed_out_fill_does_not_quote_the_value(browser, monkeypatch) -> None:
    ab, _record = browser
    ab.timeout = 1
    monkeypatch.setenv("AB_STUB_MODE", "hang")

    with pytest.raises(BrowserError) as caught:
        ab.fill(_FIELD, _SECRET)

    assert "timed out" in str(caught.value)
    assert _SECRET not in str(caught.value)
