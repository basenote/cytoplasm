"""A failed run keeps its plain string notice: no envelope records it as executed."""
from __future__ import annotations

import pytest

from automation.effect_request import watch as effect_watch
from automation.obsidian_write import note_request_watch
from automation.project_board import proposal_watch


@pytest.mark.parametrize("build", [
    lambda: effect_watch._message(object(), "❌ 실패", "failed"),  # type: ignore[arg-type]
    lambda: note_request_watch._message(object(), "❌ 실패", "failed"),  # type: ignore[arg-type]
    lambda: proposal_watch._message(object(), "failed"),  # type: ignore[arg-type]
], ids=["effect-request", "obsidian-note", "project-board"])
def test_failed_outcome_builds_no_envelope(build) -> None:
    assert build() is None
