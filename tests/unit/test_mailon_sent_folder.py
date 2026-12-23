"""Resolve Sent without trusting the display language or a neighbouring Inbox link."""
from __future__ import annotations

import json

import pytest

from tests.unit.test_mailon_user_folders import INBOX, SENT, FakeMailOn, _row

from mailon.folders import resolve_folder_uid


class _Sidebar(FakeMailOn):
    label_uid: str | None = None

    def eval_js(self, script: str) -> str:
        if "const NAME" in script:
            return json.dumps(self.label_uid)
        return super().eval_js(script)


def _sent(box: _Sidebar) -> str | None:
    return resolve_folder_uid(box, "보낸메일함", inbox_uid=INBOX, account_email="owner@example.invalid")


def test_english_tree_wins_even_when_the_label_points_elsewhere() -> None:
    box = _Sidebar({})
    box.label_uid = "999"
    assert _sent(box) == SENT
    assert box.all_pages == []


@pytest.mark.parametrize("tree", [None, [{"nodeId": INBOX, "actionType": 4, "folderType": 0}]])
def test_neither_the_tree_nor_the_label_can_turn_inbox_into_sent(tree: list[dict] | None) -> None:
    box = _Sidebar({}, tree=tree)
    box.label_uid = INBOX
    assert _sent(box) is None


def test_missing_tree_keeps_the_label_fallback() -> None:
    box = _Sidebar({}, tree=None)
    box.label_uid = SENT
    assert _sent(box) == SENT


def test_a_rejected_label_still_allows_outgoing_row_inference() -> None:
    rows = [dict(_row(uid, SENT, 1), adrFrom="owner@example.invalid", adrTo="other@example.invalid")
            for uid in ("51", "52")]
    box = _Sidebar({SENT: [rows]}, tree=None)
    box.label_uid = INBOX
    assert _sent(box) == SENT


def test_an_inbox_alias_is_not_a_candidate_even_with_outgoing_rows() -> None:
    alias = "0" + INBOX
    rows = [dict(_row(uid, alias, 1), adrFrom="owner@example.invalid", adrTo="other@example.invalid")
            for uid in ("51", "52")]
    assert _sent(_Sidebar({alias: [rows]}, tree=None)) is None
