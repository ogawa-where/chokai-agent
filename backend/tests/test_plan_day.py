"""plan_day（21編 §6.5・§7.3）: evidence の照合・日付・関心の検査・要約の大きさ。LLM は使わない。"""
from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest

from app.crud.activity_store import get_planning_data
from app.schemas.plan import Interest
from app.usecases.plan_day import (
    SUMMARY_MAX_CHARS,
    PlanDayArgs,
    PlanTurn,
    apply_args,
    evidence_ok,
    plan_block_text,
    resolve_date,
    run_plan_day,
    summarize_payload,
)
from app.usecases.planning.engine import plan
from app.usecases.tools import ToolContext, plan_day, use_tool_context
from tests.planning_fakes import NOW, fair, state

TODAY = NOW.date()  # 2026-10-11（日）
DAY = date(2026, 10, 18)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


def args(**kw) -> PlanDayArgs:
    return PlanDayArgs.model_validate(kw)


# --- evidence の照合 ----------------------------------------------------------


def test_evidence_is_normalized_for_width_and_spaces():
    assert evidence_ok("小学２年の子", "家族3人で 小学2年の子と行きたい")
    assert evidence_ok("車 が ない", "車がないので")
    assert evidence_ok("ＡＢＣ", "abc")
    assert not evidence_ok("", "何でも")
    assert not evidence_ok("温泉が好き", "神社が好き")


def test_items_without_evidence_in_the_latest_message_are_dropped(data):
    st = state(DAY)
    a = args(
        party_size={"value": 3, "evidence": "家族3人で"},
        has_car={"value": False, "evidence": "車がない"},  # 発話に無い
        youngest={"value": "elementary_low", "evidence": "小学2年の子"},
        interest_changes=[{"tag": "onsen", "direction": "like", "strength": "strong", "evidence": "温泉好き"}],
    )
    out = apply_args(a, st, "家族3人で、小学2年の子と行きます", TODAY, data)
    c = out.state.conditions
    assert c.party_size.value == 3 and c.party_size.status == "confirmed"
    assert c.youngest.value == "elementary_low"
    assert c.has_car.value is True and c.has_car.status == "default"  # 変えていない
    assert "onsen" not in out.state.interests
    assert any(d.startswith("has_car") for d in out.dropped)
    assert any(d.startswith("interest:onsen") for d in out.dropped)


def test_at_most_two_interest_changes(data):
    msg = "神社と滝と温泉が好き"
    a = args(interest_changes=[
        {"tag": "faith_history", "direction": "like", "strength": "strong", "evidence": "神社"},
        {"tag": "water", "direction": "like", "strength": "strong", "evidence": "滝"},
        {"tag": "onsen", "direction": "like", "strength": "strong", "evidence": "温泉が好き"},
    ])
    out = apply_args(a, state(DAY), msg, TODAY, data)
    assert set(out.state.interests) == {"faith_history", "water"}
    assert all(i.status == "inferred" for i in out.state.interests.values())
    # §6.3: 強い提案は w=1、好き v=+2
    assert out.state.interests["water"].n == 1.0 and out.state.interests["water"].mean == 2.0


def test_confirmed_interest_is_not_reversed_but_becomes_a_chip(data):
    st = state(DAY)
    st.interests["water"] = Interest(mean=2.0, n=2.0, status="confirmed")
    a = args(interest_changes=[{"tag": "water", "direction": "dislike", "strength": "strong",
                                "evidence": "滝はもういい"}])
    out = apply_args(a, st, "滝はもういいかな", TODAY, data)
    assert out.state.interests["water"].mean == 2.0
    assert [c.id for c in out.chips] == ["avoid:water"]
    assert out.chips[0].label.endswith("を控えますか？")


def test_avoid_sets_confirmed_avoid(data):
    a = args(avoid=[{"tag": "mountain", "evidence": "山登りはしない"}])
    out = apply_args(a, state(DAY), "山登りはしないです", TODAY, data)
    assert out.state.interests["mountain"].avoid is True
    assert out.state.interests["mountain"].status == "confirmed"


def test_lack_of_car_is_not_a_dislike(data):
    """「車がない」は事実で、ドライブ・自転車が嫌いという表明ではない（実際に起きた誤り）。"""
    a = args(avoid=[{"tag": "drive_cycle", "evidence": "車がない"}],
             interest_changes=[{"tag": "drive_cycle", "direction": "dislike", "strength": "strong",
                                "evidence": "車がない"}])
    out = apply_args(a, state(DAY), "車がないので電車で行けるところにして", TODAY, data)
    i = out.state.interests.get("drive_cycle")
    assert i is None or (not i.avoid and i.mean >= 0)


def test_dislike_with_negative_cue_is_applied(data):
    a = args(interest_changes=[{"tag": "onsen", "direction": "dislike", "strength": "strong",
                                "evidence": "温泉は苦手"}])
    out = apply_args(a, state(DAY), "温泉は苦手です", TODAY, data)
    assert out.state.interests["onsen"].mean < 0


def test_area_hint_and_weather_mode_need_evidence(data):
    a = args(area_hint={"value": "tobishima", "evidence": "飛島"},
             weather_mode={"value": "rain", "evidence": "雨でも"})
    out = apply_args(a, state(DAY), "飛島に行きたい", TODAY, data)
    assert out.state.weather_mode == "auto"
    assert set(out.state.excluded_areas) == set(data.areas) - {"tobishima"}


# --- 日付 -------------------------------------------------------------------


def test_date_is_resolved_by_code_not_by_the_llm():
    assert resolve_date("今度の土曜", "今度の土曜、子どもと行きたい", TODAY) == date(2026, 10, 17)
    # 語句の書き換え（土曜→土曜日）でも、発話から解いた日付と同じなら採る
    assert resolve_date("今度の土曜日", "今度の土曜、子どもと", TODAY) == date(2026, 10, 17)
    # 発話に無い日付（LLM が計算した値）は採らない
    assert resolve_date("2026-10-24", "今度の土曜、子どもと", TODAY) == date(2026, 10, 17)
    assert resolve_date("10月24日", "子どもと行きたい", TODAY) is None
    # 語句が無くても発話から解ける
    assert resolve_date(None, "明日、雨でも楽しめるところ", TODAY) == date(2026, 10, 12)


def test_unresolved_date_without_state_gives_need_date():
    turn = PlanTurn(user_text="子どもと日帰りで行きたい", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(args(youngest={"value": "elementary_low", "evidence": "子ども"}), turn))
    assert p.status == "need_date"
    assert p.date_chips and p.slots == []
    assert turn.latest is p


def test_existing_date_in_state_is_kept_when_the_message_has_none():
    st = state(DAY)
    turn = PlanTurn(plan_state=st, user_text="もっと楽にして", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(args(effort={"value": "easy", "evidence": "もっと楽に"}), turn))
    assert p.status == "ok" and p.date == DAY
    assert p.plan_state.conditions.effort.value == "easy"
    assert p.change_note and "らく" in p.change_note


# --- ツールと要約 ------------------------------------------------------------


def test_tool_stores_payload_and_returns_a_short_summary():
    turn = PlanTurn(user_text="10月18日に車なしで、神社やお寺が好き", now=NOW, weather=fair(DAY))
    ctx = ToolContext(plan_turn=turn)
    with use_tool_context(ctx):
        out = asyncio.run(plan_day.ainvoke({
            "date_text": "10月18日",
            "has_car": {"value": False, "evidence": "車なし"},
            "interest_changes": [{"tag": "faith_history", "direction": "like", "strength": "strong",
                                  "evidence": "神社やお寺が好き"}],
        }))
    assert len(out) <= SUMMARY_MAX_CHARS
    body = json.loads(out)
    assert body["status"] == "ok" and body["date"].startswith("10月18日")
    assert turn.latest is not None and turn.latest.plan_state.conditions.has_car.value is False
    titles = {s.title for s in turn.latest.slots}
    assert {s["title"] for s in body["slots"]} == titles


def test_summary_is_within_the_limit_for_many_dates(data):
    for offset in range(0, 365, 15):
        d = date.fromordinal(TODAY.toordinal() + offset)
        p = plan(state(d), NOW, fair(d), data=data)
        assert len(summarize_payload(p)) <= SUMMARY_MAX_CHARS
        assert len(plan_block_text(p, p.plan_state, data)) <= 600


def test_tool_schema_is_compact():
    from langchain_core.utils.function_calling import convert_to_openai_tool

    schema = json.dumps(convert_to_openai_tool(plan_day), ensure_ascii=False)
    assert len(schema) < 3200  # 文脈の予算（21編 §7.3）。増やすなら settings の予算も見直す
    for tag in ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle"):
        assert tag in schema


def test_day_over_is_summarized_like_need_date(data):
    from datetime import datetime

    from app.usecases.answer_check import fallback_text
    from app.usecases.planning.dates import JST

    late = datetime(2026, 10, 11, 18, 30, tzinfo=JST)
    p = plan(state(late.date()), late, fair(late.date()), data=data)
    assert p.status == "day_over"
    body = json.loads(summarize_payload(p))
    assert body["status"] == "day_over" and "slots" not in body
    assert "別の日" in body["instruction"]
    assert "過ぎています" in fallback_text(p)
    assert "行程の時間は過ぎた" in plan_block_text(p, p.plan_state, data)


def test_slots_with_two_items_are_all_listed(data):
    from app.usecases.plan_day import _slot_titles

    for offset in range(0, 120, 7):
        d = date.fromordinal(TODAY.toordinal() + offset)
        p = plan(state(d), NOW, fair(d), data=data)
        titles = _slot_titles(p)
        assert sum(len(v) for v in titles.values()) == sum(1 for s in p.slots if s.activity_id)
        block = plan_block_text(p, p.plan_state, data)
        for s in p.slots:
            if len(block) < 590:
                assert s.title in block


def test_vague_child_evidence_marks_youngest_as_inferred(data):
    a = args(youngest={"value": "preschool", "evidence": "子ども"})
    out = apply_args(a, state(DAY), "子どもと日帰りで行きたい", TODAY, data)
    assert out.state.conditions.youngest.value == "preschool"
    assert out.state.conditions.youngest.status == "inferred"
    a = args(youngest={"value": "elementary_low", "evidence": "小学2年の子"})
    out = apply_args(a, state(DAY), "小学2年の子と", TODAY, data)
    assert out.state.conditions.youngest.status == "confirmed"
