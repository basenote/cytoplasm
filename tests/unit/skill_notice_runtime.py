"""Exercise the shipped pre-v6 renderer with its original capabilities."""
from __future__ import annotations

import pytest

from automation.interop import owner_message


def before_v6(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(owner_message, "RENDER_VERSIONS", owner_message.RENDER_VERSIONS - {"owner-ko-v6"})
