"""Coordination card selection and frozen v1 wording."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TYPE_CHECKING, NotRequired, TypedDict
import coordinate_io as io

if TYPE_CHECKING:
    from automation.interop.approval_card import PreparedCard


def prepare_owner_card(render: Callable[[str], str], version: str | None) -> PreparedCard:
    """Keep the original optional-renderer fallback, but never downgrade stored or oversized cards."""
    from automation.interop.approval_card import CardRenderError, prepare

    if version is not None:
        return prepare(render, version)
    try:
        from automation.interop import owner_message
    except ImportError:
        return prepare(render, "1")
    if "owner-ko-v6" not in getattr(owner_message, "RENDER_VERSIONS", ()):
        return prepare(render)
    try:
        content = render("4")
    except (ImportError, CardRenderError):
        return prepare(render, "1")
    return prepare(lambda _: content, "4")


class OwnerCardDraft(TypedDict):
    id: str
    sha256: str
    created: str
    start: str
    render_version: NotRequired[str]


def legacy(draft: OwnerCardDraft, args: argparse.Namespace, correlation: str) -> str:
    """Replay the original card without following shared wording changes."""
    label = io.kst_label(str(draft["start"]), args.duration_min)
    return (
        f"📅 일정 조율 ({correlation}): 상대 에이전트({args.peer})가 "
        f"{label} 슬롯을 승인했습니다.\n제목: {args.summary}\n"
        "이 메시지에 ✅ 실행 / ⛔ 취소 — 또는 "
        f"`실행 {draft['id']}`/`취소 {draft['id']}` 텍스트도 가능\n"
        f"sha256:{draft['sha256']}"
    )
