"""스크립트가 스스로 건너뛴 정기 틱은 성공이 아니다 — 열린 고장을 닫지도, 연속 실패를 지우지도 않는다.

2026-12-21 노드: mail-sync-watch 가 05:00·05:10 연속 실패로 고장을 연 뒤, 05:20 틱은 손 수집이 쥔
수집 잠금 때문에 0초 만에 종료 0 으로 건너뛰었고 러너가 그것을 성공으로 세어 고장을 닫았다(로그인은
한 번도 되지 않았다). `test_cron_timer.py` 와 같은 가짜 홈을 쓰지만 새 계약이라 새 파일에 둔다.
"""
from __future__ import annotations

import fcntl
import json
import sys
from pathlib import Path

import pytest

from automation import cron_timer, cron_timer_run

_SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "mail" / "scripts"
_FAIL = "import sys\nprint('mail-sync-watch error: rc=2 error_code=browser_error failure_signature=cdp_timeout')\nsys.exit(1)\n"
_SKIP = "print('CRON-TIMER-SKIP reason=collection-busy')\n"


def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, cron_timer.Job, list[object]]:
    home = tmp_path
    (home / ".hermes" / "scripts").mkdir(parents=True)
    (home / ".hermes" / ".env").write_text("DISCORD_HOME_CHANNEL=111\nDISCORD_HOME_CHANNEL_THREAD_ID=222\n", encoding="utf-8")
    (home / ".env.secrets").write_text("DISCORD_BOT_TOKEN=fixture-token\n", encoding="utf-8")
    sent: list[object] = []
    monkeypatch.setattr(cron_timer_run, "_discord_send", lambda *a: sent.append(a))
    monkeypatch.setattr("automation.notice_bot.fault_channel", lambda home=None: "333")
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    return home, cron_timer.Job("mail-sync-watch", "* * * * *", "m.py", (), "discord"), sent


def _tick(home: Path, job: cron_timer.Job, script: str) -> int:
    (home / ".hermes" / "scripts" / "m.py").write_text(script, encoding="utf-8")
    return cron_timer_run.run(home, job)


def _open(home: Path) -> dict[str, object]:
    path = home / ".hermes" / "state" / "zz-alerts" / "open.json"
    return json.loads(path.read_text()) if path.exists() else {}


def _state(home: Path) -> dict[str, object]:
    return json.loads((home / ".hermes" / "cron-timers" / "mail-sync-watch.json").read_text())


def test_a_skipped_tick_leaves_an_open_fault_and_the_failure_streak_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Given: 연속 두 번 실패로 고장이 열린 정기 작업.
    home, job, sent = _home(tmp_path, monkeypatch)
    _tick(home, job, _FAIL)
    _tick(home, job, _FAIL)
    before = _state(home)
    assert "cron:mail-sync-watch" in _open(home)

    # When: 다음 틱이 다른 수집의 잠금 때문에 스스로 건너뛴다.
    capsys.readouterr()
    assert _tick(home, job, _SKIP) == 0

    # Then: 고장은 열린 채, 연속 실패 기록도 그대로, 채널에는 아무것도 안 간다.
    assert "cron:mail-sync-watch" in _open(home)
    assert _state(home) == before
    assert sent == []
    assert "CRON-TIMER-SKIP name=mail-sync-watch reason=script-skipped" in capsys.readouterr().out


def test_a_real_success_after_the_skip_still_closes_the_fault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: 열린 고장과 건너뛴 틱 하나.
    home, job, _ = _home(tmp_path, monkeypatch)
    _tick(home, job, _FAIL)
    _tick(home, job, _FAIL)
    _tick(home, job, _SKIP)

    # When: 진짜로 수집이 된 틱.
    assert _tick(home, job, "") == 0

    # Then: 그때 고장이 닫히고 연속 실패가 0 이 된다.
    assert "cron:mail-sync-watch" not in _open(home)
    assert (_state(home)["last_status"], _state(home)["failure_streak"]) == ("ok", 0)


@pytest.mark.parametrize("text", ["CRON-TIMER-SKIP reason=collection-busy\n새 메일 1통\n", "CRON-TIMER-SKIP\n",
                                  "skip CRON-TIMER-SKIP reason=x\n"])
def test_only_a_lone_well_formed_skip_line_counts_as_a_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    # Given / When: 표식이 다른 글과 섞였거나 모양이 틀린 출력.
    home, job, _ = _home(tmp_path, monkeypatch)
    assert _tick(home, job, f"print({text!r}, end='')\n") == 0

    # Then: 건너뜀으로 읽지 않고 평소처럼 결과를 남긴다.
    assert _state(home)["last_status"] == "ok"


def test_a_failing_script_that_prints_the_skip_line_is_still_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given / When: 표식을 찍고도 0 이 아닌 코드로 끝난 스크립트.
    home, job, _ = _home(tmp_path, monkeypatch)
    assert _tick(home, job, "import sys\nprint('CRON-TIMER-SKIP reason=collection-busy')\nsys.exit(1)\n") == 1

    # Then: 실패로 센다.
    assert (_state(home)["last_status"], _state(home)["failure_streak"]) == ("error", 1)


def test_mail_sync_watch_prints_the_skip_line_while_another_collection_holds_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Given: 다른 수집이 쥔 수집 잠금.
    lock = tmp_path / "mail-sync.lock"
    monkeypatch.setenv("MAIL_SYNC_LOCK", str(lock))
    monkeypatch.delenv("MAIL_SYNC_LOCK_FD", raising=False)
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    import mail_sync_watch

    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)

        # When: 정기 틱이 돈다.
        assert mail_sync_watch.main() == 0

    # Then: 러너가 알아보는 건너뜀 한 줄만 낸다.
    assert cron_timer_run.SCRIPT_SKIP.fullmatch(capsys.readouterr().out.strip())
