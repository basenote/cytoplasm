"""mailon 로그인 제출 뒤 대기 — 느린 아침의 정상 로그인을 거부로 끊지 않는다.

2026-12-21 노드 실측: 08-23~12-21 로그인 7,431번의 제출→성공은 중앙값 0.73초·p99 4.3초였지만
최대 30.9초(12-18 06:26Z)가 있었고, 25초 대기는 느린 아침 여섯 번(10-02·12-13·12-14·12-18·
12-19·12-21)을 25.5초에 `login did not leave` 로 끊었다. 다음 틱은 매번 같은 자격증명으로 성공했다.
대기만 60초로 늘리고(노드 값 `MAILON_LOGIN_LEAVE_S`) 제출은 여전히 한 번이다.

`test_mailon_login_detection.py` 와 같은 가짜를 쓰지만 시계로 URL 을 바꾸는 가짜라 새 파일에 둔다.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

_VENDOR = Path(__file__).resolve().parents[2] / "skills" / "mail" / "vendor"


def _install_third_party_stubs() -> None:
    """vendor 트리는 스코프 venv 에 pyotp/dotenv 를 두므로 메인 환경엔 없다."""
    if "pyotp" not in sys.modules:
        pyotp = types.ModuleType("pyotp")
        pyotp.TOTP = lambda *_a, **_k: None  # type: ignore[attr-defined]
        sys.modules["pyotp"] = pyotp
    if "dotenv" not in sys.modules:
        dotenv = types.ModuleType("dotenv")
        dotenv.load_dotenv = lambda *_a, **_k: None  # type: ignore[attr-defined]
        sys.modules["dotenv"] = dotenv


_install_third_party_stubs()
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

from mailon import login as login_mod  # noqa: E402
from mailon.login import LoginError  # noqa: E402

_LOGIN_URL = "https://mailon.kr/integrated/login"
_MAILBOX_URL = "https://mailon.kr/mail/list"
_CLOCK = {"now": 0.0}


class _FakeConfig:
    mailon_id = "someone@example.invalid"
    mailon_pw = "dummy"
    totp_secret = "AAAAAAAAAAAAAAAA"
    login_url = _LOGIN_URL


class _SlowLeaveBrowser:
    """제출 뒤 `leave_after` 초가 지나야 메일함으로 넘어가는 브라우저(None 이면 끝내 안 넘어감)."""

    def __init__(self, leave_after: float | None) -> None:
        self._leave_after = leave_after
        self._submitted_at: float | None = None
        self.submits = 0

    def waited_since_submit(self) -> float:
        assert self._submitted_at is not None
        return _CLOCK["now"] - self._submitted_at

    def open(self, url: str) -> None:
        self.opened = url

    def wait_load(self, _event: str) -> None:
        return None

    def current_url(self) -> str:
        if self._submitted_at is None or self._leave_after is None:
            return _LOGIN_URL
        if _CLOCK["now"] - self._submitted_at >= self._leave_after:
            return _MAILBOX_URL
        return _LOGIN_URL

    def wait_ms(self, milliseconds: int) -> None:
        _CLOCK["now"] += milliseconds / 1000.0

    def find_click(self, *_a, **_k) -> None:
        return None

    def fill(self, _selector: str, _value: str) -> None:
        return None

    def eval_js(self, script: str) -> str:
        if "ipt-otp" in script:  # the login form readiness check
            return '"ready"'
        if "login()" in script:
            self.submits += 1
            self._submitted_at = _CLOCK["now"]
        return "ok"

    def eval_json(self, _script: str):
        return "Sign in | Reset password | Reset OTP"


@pytest.fixture(autouse=True)
def _deterministic_login_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _CLOCK["now"] = 0.0
    monkeypatch.delenv("MAILON_LOGIN_LEAVE_S", raising=False)
    monkeypatch.setattr(login_mod, "generate_code", lambda _secret: "123456")
    monkeypatch.setattr(login_mod, "seconds_until_next_code", lambda: 30)
    monkeypatch.setattr(login_mod.time, "monotonic", lambda: _CLOCK["now"])


@pytest.mark.parametrize("leave_after", [30.9, 40.0])
def test_slow_morning_login_succeeds_with_one_submit(leave_after: float) -> None:
    # Given: 제출 뒤 30.9초(관측 최대)·40초 만에 넘어가는 느린 웹메일.
    browser = _SlowLeaveBrowser(leave_after)

    # When / Then: 거부로 끊지 않고 통과하며, 제출은 한 번뿐이다.
    login_mod.login(browser, _FakeConfig())
    assert browser.submits == 1


def test_login_that_never_leaves_fails_after_the_default_wait() -> None:
    # Given: 끝내 로그인 화면에 머무는 브라우저(진짜 거부).
    browser = _SlowLeaveBrowser(None)

    # When / Then: 60초를 다 쓴 뒤 LoginError, 다시 제출하지 않는다.
    with pytest.raises(LoginError, match="login did not leave"):
        login_mod.login(browser, _FakeConfig())
    assert 60.0 <= browser.waited_since_submit() <= 60.5
    assert browser.submits == 1


def test_node_knob_sets_the_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: 노드가 MAILON_LOGIN_LEAVE_S=10 을 준다.
    monkeypatch.setenv("MAILON_LOGIN_LEAVE_S", "10")
    browser = _SlowLeaveBrowser(None)

    # When / Then: 10초에서 끊는다.
    with pytest.raises(LoginError):
        login_mod.login(browser, _FakeConfig())
    assert 10.0 <= browser.waited_since_submit() <= 10.5


def test_bad_node_knob_keeps_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: 오타 난 값 — 대기가 0 이 되거나 죽지 않고 기본 60초로 돈다.
    monkeypatch.setenv("MAILON_LOGIN_LEAVE_S", "soon")
    browser = _SlowLeaveBrowser(45.0)

    login_mod.login(browser, _FakeConfig())
    assert browser.submits == 1


def test_wrapper_passes_the_knob_to_the_vendor_process() -> None:
    # Given / When / Then: 래퍼 환경 허용 목록에 있어야 노드 값이 수집 프로세스에 닿는다.
    scripts = Path(__file__).resolve().parents[2] / "skills" / "mail" / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import mailon_interface

    assert "MAILON_LOGIN_LEAVE_S" in mailon_interface.MAILON_ENV_ALLOWLIST
