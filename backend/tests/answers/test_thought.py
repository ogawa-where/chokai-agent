"""短い散文は表示済みの事実だけを使い、言語と直前の文を守る。"""

import json
import re
from types import SimpleNamespace

import pytest

from app.schemas.plan import (
    Area,
    Departure,
    Excluded,
    ExcludedReason,
    HistoryEntry,
    LunchInfo,
    PlanPayload,
    PlanState,
    PlanTraceRow,
    Question,
    ReturnLeg,
    Slot,
)
from app.usecases.answers.thought import chat_thought, plan_thought
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.run.plan_edit import run_edit
from tests.planning.edit.test_planning_edit_engine import DAY, NOW, D, run, setup
from tests.support.planning_fakes import fair

TRACE = [PlanTraceRow(key="weather"), PlanTraceRow(key="plan")]
JP = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def sentences(text):
    return re.findall(r"[^。]+。", text) if "。" in text else re.findall(r"[^.]+\.", text)


def grounded(text, *materials):
    """数値・引用語・出力に現れた体験名を元の記録と照らす。日付のみ表示形を正規化。"""
    source = " ".join(
        x.model_dump_json() if hasattr(x, "model_dump_json") else json.dumps(x, ensure_ascii=False, default=str)
        for x in materials
    )
    for number in re.findall(r"\d+", text):
        assert re.search(rf"(?<!\d)0*{int(number)}(?!\d)", source), (number, text)
    for quoted in re.findall(r"「([^」]+)」", text):
        for name in quoted.split("、"):
            assert name in source, (name, text)
    for p in materials:
        if isinstance(p, PlanPayload):
            for item in [*p.slots, *p.excluded]:
                # フィクスチャは短い名前をそのまま title として持つ。
                if item.title in text:
                    assert item.title in source
    assert 2 <= len(sentences(text)) <= 4, text


def payload(lang="ja"):
    p = PlanPayload(
        status="ok", date=DAY, area=Area(id="coast", name="海辺"), plan_state=PlanState(), mode="rain", first_ok=True
    )
    p.plan_state.conditions.visit_date.value = DAY
    p.weather.available = True
    p.slots = [
        Slot(
            slot="afternoon",
            no=1,
            span=1,
            start="14:00",
            end="15:00",
            kind="activity",
            activity_id="bath",
            title="Coastal bath" if lang == "en" else "海辺の湯",
        ),
        Slot(
            slot="lunch",
            no=2,
            span=1,
            start="12:00",
            end="13:00",
            kind="lunch",
            title="Lunch" if lang == "en" else "昼食",
            lunch=LunchInfo(name="Harbor café" if lang == "en" else "港の食堂"),
        ),
    ]
    p.excluded = [
        Excluded(
            activity_id="snow",
            title="Snow walk" if lang == "en" else "雪の散策",
            reason=ExcludedReason(rule_id="SEASON-SNOW", level="stop", text="季節外"),
        )
    ]
    p.departure = Departure(
        label="Roadside station" if lang == "en" else "道の駅おおうち", time="11:10", travel_minutes=50
    )
    return p


DATA = SimpleNamespace(activities={}, sites={})


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_rain_season_lunch_departure_grounding(lang):
    p = payload(lang)
    text = plan_thought(p, None, TRACE, DATA, lang)
    grounded(text, p, TRACE)
    assert ("rain" if lang == "en" else "雨") in text
    assert p.excluded[0].title in text and p.slots[1].lunch.name in text
    assert "50" in text and p.departure.label in text
    if lang == "en":
        assert not JP.search(text)


@pytest.mark.parametrize("available", [False, True])
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_fair_and_no_forecast(available, lang):
    p = payload(lang)
    p.mode, p.weather.available = "fair", available
    text = plan_thought(p, None, TRACE, DATA, lang)
    grounded(text, p)
    assert ("forecast" if lang == "en" else "予報") in text
    if lang == "en":
        assert not JP.search(text)


@pytest.mark.parametrize("status", ["applied", "offered", "refused"])
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_edits(status, lang):
    before = run(setup(), lang)
    spec = EditSpec(op="extend", until=1140) if status == "applied" else EditSpec(op="add_one")
    p = run_edit(spec, before.plan_state, before, NOW, fair(DAY, now=NOW), D, lang).payload
    if status == "refused":
        p.plan_state.history[-1].reason = status
        detail = json.loads(p.plan_state.history[-1].change)
        detail["reason"] = "season"
        p.plan_state.history[-1].change = json.dumps(detail)
    text = plan_thought(p, before, TRACE, D, lang)
    grounded(text, p, before)
    assert text != p.change_note
    if lang == "en":
        assert not JP.search(text)


@pytest.mark.parametrize("key", ["party", "has_car", "effort", "interest", "values"])
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_question(key, lang):
    p = payload(lang)
    p.status = "need_question"
    p.question = Question(key=key, text="", options=[])
    text = plan_thought(p, None, TRACE, DATA, lang)
    grounded(text, p)
    no_weather = plan_thought(p, None, [PlanTraceRow(key="next_question")], DATA, lang)
    assert not any(word in no_weather for word in ("天気", "weather", "forecast"))
    grounded(no_weather, p)
    if lang == "en":
        assert not JP.search(text + no_weather)


@pytest.mark.parametrize("hits", [(1,), (0, 1), (0, 0)])
@pytest.mark.parametrize("grep", [True, False])
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_search(hits, grep, lang):
    tools = [
        dict(tool="search_knowledge", queries=[q], hit_count=n)
        for q, n in zip(["丸池様 営業時間", "丸池様 利用"], hits)
    ]
    if grep:
        tools.append(dict(tool="grep_knowledge", queries=["丸池様"], hit_count=hits[-1]))
    text = chat_thought(tools, None, None, DATA, lang)
    grounded(text, tools)
    if lang == "en":
        assert not JP.search(text)
    else:
        assert ("探し直" in text or "言葉を替え" in text) == (len(hits) > 1)
        assert ("原文" in text) == grep
        assert ("確かなこと" in text or "確実に言える" in text) == (not any(hits))


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_deterministic_and_avoid(lang):
    p = payload(lang)
    first = plan_thought(p, None, TRACE, DATA, lang)
    assert first == plan_thought(p, None, TRACE, DATA, lang)
    second = plan_thought(p, None, TRACE, DATA, lang, avoid=first)
    assert first != second
    assert not set(sentences(first)) & set(sentences(second))
    grounded(second, p)
    tools = [dict(tool="search_knowledge", queries=["鳥海"], hit_count=1)]
    first = chat_thought(tools, None, None, DATA, lang)
    second = chat_thought(tools, None, None, DATA, lang, avoid=first)
    assert not set(sentences(first)) & set(sentences(second))


def test_empty_and_chat_plan():
    p = payload()
    assert plan_thought(p, None, [], DATA) is None
    assert chat_thought([], p, None, DATA) is None
    assert chat_thought([{"tool": "plan_day"}], p, None, DATA) == plan_thought(p, None, TRACE, DATA)


def test_evening_hours_are_verified():
    st = setup()
    st.day.evening_until = 1260
    st.day.include = {"ACT-1001": "evening"}
    p = run(st)
    p.theme = None
    text = plan_thought(p, None, TRACE, D)
    assert "営業している" in text
    from copy import deepcopy

    data = deepcopy(D)
    data.activities["ACT-1001"].raw["operating_hours"] = []
    text = plan_thought(p, None, TRACE, data)
    assert "営業している" not in text


def test_no_car_and_packed_lunch():
    p = payload()
    p.plan_state.conditions.has_car.value = False
    p.slots[1].lunch = LunchInfo(packed=True)
    text = plan_thought(p, None, TRACE, DATA)
    assert "車" not in text and "持参" in text


def test_already_included_does_not_claim_it_failed_to_fit():
    before = run(setup())
    p = run_edit(EditSpec(op="add", target="ACT-1001"), before.plan_state, before, NOW, fair(DAY, now=NOW), D).payload
    text = plan_thought(p, before, TRACE, D)
    assert "含まれていた" in text or "行程にある" in text
    assert "入らなかった" not in text and "入らない" not in text
    grounded(text, p, before)


def test_minimal_payload_still_has_two_sentences():
    p = PlanPayload(status="ok", date=DAY, plan_state=PlanState())
    p.plan_state.conditions.visit_date.value = DAY
    for lang in ("ja", "en"):
        text = plan_thought(p, None, TRACE, DATA, lang)
        grounded(text, p)


def test_reason_clauses_join_naturally():
    from app.usecases.answers.thought import _why_en, _why_ja

    assert _why_ja("乗馬体験は予約が必要です") == "乗馬体験は予約が必要なので"
    assert (
        _why_ja("10月28日（水）は雨の予報（降水確率80%）です", past=True)
        == "10月28日（水）は雨の予報（降水確率80%）だったので"
    )
    assert _why_ja("前回のプランでは象潟を入れていました") == "前回のプランでは象潟を入れていましたので"
    assert _why_en("Rain is forecast for Sat, Oct 31") == "rain is forecast for Sat, Oct 31"
    assert _why_en("Horse Riding Experience needs a reservation") == "Horse Riding Experience needs a reservation"


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("key", ["stay", "has_car", "visit_date"])
def test_question_explains_received_conditions_and_purpose(lang, key):
    p = payload(lang)
    p.status = "need_question"
    p.question = Question(key=key, text="", options=[])
    c = p.plan_state.conditions
    c.party_size.value, c.party_size.status = 2, "confirmed"
    c.has_car.value, c.has_car.status = False, "confirmed"
    text = plan_thought(p, None, [PlanTraceRow(key="next_question")], DATA, lang)
    assert "2" in text
    assert ("without a car" if lang == "en" else "車なし") in text
    assert ("to " if lang == "en" else "ため") in text
    assert not any(x in text for x in ("推定", "問いを用意", "希望を確かめることに"))
    assert not any(x in text for x in ("予報", "forecast"))


def test_chat_question_does_not_invent_weather_stage():
    p = payload()
    p.status = "need_question"
    p.question = Question(key="stay", text="", options=[])
    text = chat_thought([{"tool": "plan_day"}, {"tool": "_plan_action", "planKey": "next_question"}], p, None, DATA)
    assert "天気" not in text and "予報" not in text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_explicit_answer_matching_default_is_still_acknowledged(lang):
    previous = payload(lang)
    p = previous.model_copy(deep=True)
    p.status = "need_question"
    p.question = Question(key="stay", text="", options=[])
    p.plan_state.conditions.has_car.status = "confirmed"
    p.plan_state.conditions.party_size.status = "confirmed"
    text = plan_thought(p, previous, [PlanTraceRow(key="next_question")], DATA, lang)
    assert ("traveling by car" if lang == "en" else "車あり") in text
    assert "2" in text
