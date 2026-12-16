"""배포 중의 순서 차이는 doctor 고장이 아니고, 유예가 지나도 남은 드리프트는 고장이다.

2026-12-16 v2.7.80: 릴리스 트리는 10:15:23Z 에 바뀌고 기관메일 런타임은 10:17:11Z 에 새 판이
됐는데, 그 사이 10:17:00Z doctor 가 mailon-runtime-drift 를 고장으로 열었다. 새 파일로 둔 이유는
기존 드리프트 시험 파일에 케이스를 더하지 않기 위해서다(tests/AGENTS.md 「FS3 정산 레코드」).
"""
from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

from automation.doctor.scheduled import DEPLOY_GRACE_SECONDS, observe
from automation.install.checks import Status

_LANDED = datetime(2026, 12, 16, 10, 15, 23, tzinfo=UTC).timestamp()


def _node(tmp_path: Path, *, tree_age: float = 0, swap_age: float = 0) -> tuple[Path, Path, Path]:
    home = tmp_path / "home"
    (home / ".hermes/mailon-runtime").mkdir(parents=True)
    release = tmp_path / "releases/fb62b7b3"
    release.mkdir(parents=True)
    os.utime(release, (_LANDED - tree_age, _LANDED - tree_age))
    current = tmp_path / "agent-current"
    current.symlink_to(release)
    os.utime(current, (_LANDED - swap_age, _LANDED - swap_age), follow_symlinks=False)
    return home, release, current


def _drift(code: int):
    return lambda _argv, _env: (code, "DRIFT mailon-runtime-drift")


def _at(seconds: float) -> datetime:
    return datetime.fromtimestamp(_LANDED + seconds, tz=UTC)


def _checks(home: Path, release: Path, current: Path, code: int, seconds: float) -> list[tuple[str, Status]]:
    return [(c.name, c.status) for c in observe(home, release, _drift(code), _at(seconds), current=current)]


def test_drift_right_after_release_swap_is_not_a_fault(tmp_path: Path) -> None:
    # 10:17:00Z — 97 seconds after the tree swap, before the runtime rebuild finished.
    assert _checks(*_node(tmp_path), 1, 97) == []


def test_drift_that_outlives_the_grace_window_still_fails(tmp_path: Path) -> None:
    assert _checks(*_node(tmp_path), 1, DEPLOY_GRACE_SECONDS) == [("mailon-runtime-drift", Status.FAIL)]


def test_rollback_onto_an_old_tree_is_timed_by_the_swap(tmp_path: Path) -> None:
    assert _checks(*_node(tmp_path, tree_age=7200), 1, 97) == []


def test_swap_onto_another_tree_does_not_cover_this_one(tmp_path: Path) -> None:
    home, release, current = _node(tmp_path, tree_age=7200)
    other = tmp_path / "releases/other"
    other.mkdir()
    current.unlink()
    current.symlink_to(other)
    os.utime(current, (_LANDED, _LANDED), follow_symlinks=False)
    assert _checks(home, release, current, 1, 97) == [("mailon-runtime-drift", Status.FAIL)]


def test_pointer_passed_as_the_tree_is_timed_by_its_swap(tmp_path: Path) -> None:
    home, _release, current = _node(tmp_path, tree_age=7200)
    assert _checks(home, current, current, 1, 97) == []


def test_unknown_runtime_is_still_reported_during_a_deploy(tmp_path: Path) -> None:
    assert _checks(*_node(tmp_path), 2, 97) == [("mailon-runtime-drift", Status.WARN)]


def test_release_tree_newer_than_now_is_not_a_grace(tmp_path: Path) -> None:
    assert _checks(*_node(tmp_path), 1, -60) == [("mailon-runtime-drift", Status.FAIL)]
