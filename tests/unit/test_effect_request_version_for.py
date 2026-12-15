"""Which card version a Drive-save request renders with: stored first, posted legacy, new v4."""
from __future__ import annotations

from dataclasses import replace

import pytest

from automation.effect_request import render
from automation.effect_request.model import EffectRequest

BASE = EffectRequest(
    request_id="r1", key="k1", effect="drive-save", summary="s", payload={"version": 2},
    action_hash="h", created_at="2026-12-15T00:00:00+00:00",
)


@pytest.mark.parametrize(("record", "expected"), [
    (BASE, render.RENDER_VERSION),
    (replace(BASE, message_id="900"), render.RENDER_VERSION_BATCH),
    (replace(BASE, message_id="900", payload={"version": 3}), render.RENDER_VERSION_TREE),
    (replace(BASE, message_id="900", render_version=render.RENDER_VERSION_SINGLE), render.RENDER_VERSION_SINGLE),
], ids=["new", "posted-batch", "posted-tree", "stored"])
def test_version_for(record: EffectRequest, expected: str) -> None:
    assert render.version_for(record) == expected
