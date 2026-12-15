"""Protocol receipt values survive retirement of the Hermes delivery hook."""
from __future__ import annotations

import pytest

from automation.interop.delegation import InteropEnvelope, result_message
from automation.interop.owner_message import Action, Ref, Result, render


@pytest.mark.parametrize("intent", ["response_confirm_slot", "response_custom"])
def test_fields_when_peer_declines(intent: str) -> None:
    # Given: declined responses are receipts, not evidence of calendar execution.
    envelope = InteropEnvelope("corr-1", "peer-test", "agent-test", intent, {"result": "declined"})
    # When: a receipt is built without Discord coordinates.
    message = result_message("corr-1", envelope, None)
    assert message is not None and message.detail == Result("executed")
    assert message.subject_key == "corr-1" and message.owner == Action("none")
    assert message.location == Ref("channel", search=("Discord 검색", "corr-1"))
    body = render(message, destination=Ref("none"))
    assert "peer-test" in body and "declined" not in body
    assert ("일정" in message.subject) == (intent == "response_confirm_slot")
    assert not any(label in body for label in ("-# 참조", "다음:", "취소 시", "위치:", "되돌리기:"))


def test_fields_when_only_correlation_is_available() -> None:
    # Given / When: a legacy internal caller has only the protocol correlation.
    message = result_message("corr-1", None, None)
    # Then: no coordinates or completion details are invented.
    assert message is not None and message.detail == Result("executed")
    assert message.subject_key == "corr-1" and message.owner == Action("none")
    assert message.location == Ref("channel", search=("Discord 검색", "corr-1"))
    assert message.fact and message.agent_next and message.recovery == "not_applicable"
