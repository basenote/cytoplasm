"""owner-ko-v6 shows what came, the ask and urgency; record-only fields stay off the post."""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from automation.interop import owner_message as om

HERE = om.Ref("self")
FRAME_LABELS = ("결정:", "취소 시", "다음:", "되돌리기:", "위치:", "-# 참조", "만료 없음")


def approval() -> om.OwnerMessage:
    return om.OwnerMessage(
        subject_key="draft 12", subject="캘린더 변경", fact="2026-12-16 10:00 회의 추가",
        location=HERE, owner=om.Action("react", HERE, "✅ 실행 / ⛔ 취소"),
        agent_next="승인된 변경만 실행", recovery="not_applicable",
        detail=om.Approval(None, "변경하지 않음"), render_version="owner-ko-v6",
    )


def test_v6_approval_keeps_fact_and_ask_but_no_record_fields() -> None:
    message = approval()
    rendered = om.render(message, destination=HERE)
    assert message.fact in rendered
    assert message.owner.argument in rendered
    for hidden in (message.subject_key, message.agent_next, "변경하지 않음", *FRAME_LABELS):
        assert hidden not in rendered


def test_v6_approval_puts_deadline_and_irreversible_on_the_ask_line() -> None:
    message = replace(approval(), recovery="irreversible",
                      detail=om.Approval(datetime(2026, 12, 16, 1, 0, tzinfo=UTC), "변경하지 않음"))
    ask = om.render(message, destination=HERE).splitlines()[-1]
    assert message.owner.argument in ask
    assert "12-16 10:00" in ask
    assert "되돌릴 수 없음" in ask


def test_v6_remote_target_is_a_link_and_nothing_asked_adds_no_line() -> None:
    target = om.Ref("message", space="guild", guild_id="901", channel_id="902", message_id="903")
    message = replace(approval(), location=target, owner=om.Action("open", target, "원인 확인"),
                      detail=om.Result("executed"))
    rendered = om.render(message, destination=om.Ref("channel", channel_id="904"))
    link = om.discord_link(space="guild", guild_id="901", channel_id="902", message_id="903").url
    assert link is not None and rendered.count(link) == 1
    quiet = replace(message, owner=om.Action("none"), location=HERE)
    assert om.render(quiet, destination=HERE).splitlines()[1:] == [message.fact]


def test_v6_is_advertised_for_separately_deployed_producers() -> None:
    assert "owner-ko-v6" in om.RENDER_VERSIONS
