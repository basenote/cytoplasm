"""그림자 탐지 통지 봉투 — 이름 대조·틱 상태는 워처가 소유한다."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from automation.interop.owner_message import OwnerMessage


def shadow_message(content: str, names: tuple[str, ...], home: Path) -> OwnerMessage | None:
    """관측 구간 없는 단일 탐지 결과에 실제 자가 스킬 루트 검색 위치를 붙인다."""
    try:
        from automation.interop.owner_message import Action, OwnerMessage, Ref, Result
    except Exception:  # noqa: BLE001 - optional module initialization must preserve string delivery
        return None
    return OwnerMessage(
        render_version="owner-ko-v6",
        subject_key=" ".join(names), subject="자가 스킬 이름 충돌",
        fact=content.partition(" — ")[0] + " — 자가 스킬이 승인을 확인하는 배포본을 가립니다.",
        location=Ref(scope="resource", search=("자가 스킬 루트", str(home / ".hermes" / "skills"))),
        owner=Action("open", argument="자가 스킬을 보관하거나 이름을 바꾼 뒤 배포본이 보이는지 확인해 주세요."),
        agent_next="다음 틱에서 이름 대조",
        recovery="not_applicable", detail=Result("executed"),
    )
