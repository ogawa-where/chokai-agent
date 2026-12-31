"""apply_action の分岐の特性化テスト：種類ごとのハンドラへ分ける前の挙動を固定する。各ケースは「ActionError の文」か「状態＋変化の1行の指紋」を返す"""

from __future__ import annotations

import hashlib
import json
from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction
from app.usecases.planning.apply.preferences import ActionError, apply_action
from tests.support.planning_fakes import state

DAY = date(2026, 10, 24)
D = get_planning_data()
FIRST = next(iter(D.activities))
SLOTS = {"morning": FIRST}


def _digest(res):
    body = json.dumps(
        [res.state.model_dump(mode="json"), res.change_note, res.extra_chips],
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha1(body.encode()).hexdigest()[:10]


def _run(action, st=None, area=None, slots=None):
    st = st or state(DAY)
    try:
        res = apply_action(st, action, today=DAY, data=D, current_area=area, current_slots=slots or {}, lang="ja")
    except ActionError as e:
        return "ERR:" + str(e)
    return _digest(res)


def _easy():
    st = state(DAY)
    st.conditions.effort.value = "easy"
    st.conditions.effort.status = "confirmed"
    return st


def _all_excluded():
    st = state(DAY)
    st.excluded_areas = list(D.areas)
    return st


def _avoiding():
    st = state(DAY)
    st.interests["onsen"] = (
        st.interests.get("onsen") or __import__("app.schemas.plan", fromlist=["Interest"]).Interest()
    )
    st.interests["onsen"] = st.interests["onsen"].model_copy(update={"avoid": True})
    return st


A = PlanAction
CASES = {
    "remove_unknown": (A(kind="remove", activity_id="NOPE"), None, None, None),
    "remove_too_hard_at_easy": (A(kind="remove", activity_id=FIRST, reason="too_hard"), _easy, None, None),
    "pin_without_slot": (A(kind="pin"), None, None, None),
    "pin_nothing": (A(kind="pin", slot="morning"), None, None, None),
    "unpin": (A(kind="unpin", slot="morning"), None, None, None),
    "chip_origin": (A(kind="chip", chip_id="origin:ORG-0001"), None, None, None),
    "chip_easier_at_easy": (A(kind="chip", chip_id="easier"), _easy, None, None),
    "chip_no_pets": (A(kind="chip", chip_id="no_pets"), None, None, None),
    "chip_steep": (A(kind="chip", chip_id="steep"), None, None, None),
    "chip_other_area_all_excluded": (A(kind="chip", chip_id="other_area"), _all_excluded, None, None),
    "chip_other_area_with_area": (A(kind="chip", chip_id="other_area"), _all_excluded, "yuza", None),
    "chip_more_avoiding": (A(kind="chip", chip_id="more:onsen"), _avoiding, None, None),
    "chip_more_unknown": (A(kind="chip", chip_id="more:nope"), None, None, None),
    "chip_focus_unknown": (A(kind="chip", chip_id="focus:nope"), None, None, None),
    "chip_avoid_unknown": (A(kind="chip", chip_id="avoid:nope"), None, None, None),
    "chip_unknown": (A(kind="chip", chip_id="nope"), None, None, None),
    "origin_stated": (A(kind="set_condition", key="origin", value="酒田駅"), None, None, None),
    "origin_unknown": (A(kind="set_condition", key="origin", value="どこでもない場所zzz"), None, None, None),
    "count_total_out_of_range": (A(kind="set_condition", key="count_total", value=9), None, None, None),
    "count_period_out_of_range": (A(kind="set_condition", key="count_morning", value=9), None, None, None),
    "period_tag_bad": (A(kind="set_condition", key="period_tag", value="morning"), None, None, None),
    "period_tag_clear": (A(kind="set_condition", key="period_tag", value="morning:"), None, None, None),
    "lunch_near_unknown": (A(kind="set_condition", key="lunch_near", value="NOPE-ZZZ"), None, None, None),
    "focus_invalid": (A(kind="set_condition", key="focus", value="NOPE"), None, None, None),
    "restore_kind": (A(kind="restore", activity_id=FIRST), None, None, None),
    "edit_kind": (A(kind="edit"), None, None, None),
    "undo_kind": (A(kind="undo"), None, None, None),
}
EXPECTED = {
    "chip_avoid_unknown": "ERR:関心が不正です: nope",
    "chip_easier_at_easy": "3c64200a7a",
    "chip_focus_unknown": "ERR:関心が不正です: nope",
    "chip_more_avoiding": "f4cfdd08bf",
    "chip_more_unknown": "ERR:関心が不正です: nope",
    "chip_no_pets": "0512525021",
    "chip_origin": "369958b1f9",
    "chip_other_area_all_excluded": "85d3edaa0b",
    "chip_other_area_with_area": "288e03812f",
    "chip_steep": "84d6ea272d",
    "chip_unknown": "ERR:この選択肢は使えなくなりました。最新の選択肢から選び直せます",
    "count_period_out_of_range": "ERR:count must be an integer 0..4 or +1/-1",
    "count_total_out_of_range": "ERR:count must be an integer 0..4 or +1/-1",
    "edit_kind": "ERR:この操作はここでは使えません",
    "focus_invalid": "ERR:その体験は選べません",
    "lunch_near_unknown": "ERR:unknown lunch location",
    "origin_stated": "c1126f1d2b",
    "origin_unknown": "ERR:出発地が分かりません",
    "period_tag_bad": "ERR:period_tag requires period:tag",
    "period_tag_clear": "9535fb4ebb",
    "pin_nothing": "ERR:固定する体験がありません",
    "pin_without_slot": "ERR:slot が必要です",
    "remove_too_hard_at_easy": "264f8d9bcb",
    "remove_unknown": "ERR:activity_id が不正です",
    "restore_kind": "ERR:操作が不正です: restore",
    "undo_kind": "ERR:元に戻すはここでは扱いません",
    "unpin": "78b9967166",
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_apply_action_branch_is_pinned(name):
    action, make, area, slots = CASES[name]
    got = _run(action, make() if make else None, area, slots)
    assert got == EXPECTED[name], f"{name}: {got}"
