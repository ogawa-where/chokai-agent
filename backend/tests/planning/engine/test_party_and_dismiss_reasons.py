"""子どもの同行と人数を分け、名指しを外す根拠を返す。"""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.i18n import t
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.apply.preferences import apply_action
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import Hit, PlanContext
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.planning.write.render_notices import unavailable_reason

DATA = get_planning_data()
NOW = datetime(2026, 10, 31, 8, tzinfo=JST)
DAY = date(2026, 11, 1)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_blueline_children_intake(lang):
    st = PlanState(intake=True, asked=["voi", "agentq"])

    def step(action=None):
        nonlocal st
        p = plan(st, NOW, None, action, data=DATA, lang=lang)
        st = p.plan_state
        return p

    assert step().question.key == "values"
    assert step(PlanAction(kind="set_condition", key="values", value="view")).status == "need_experience"
    step(PlanAction(kind="set_condition", key="focus", value="ACT-0605"))
    p = step(PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()))
    assert p.question.key == "stay"
    step(PlanAction(kind="chip", chip_id="stay:full"))
    p = step(PlanAction(kind="set_condition", key="origin", value="ORG-0006"))
    assert p.question.key == "party"
    old = st.conditions.party_size.model_copy()
    p = step(p.question.options[3].action)
    assert p.question.key == "youngest"
    assert st.conditions.party_size == old
    assert ("お子さん" if lang == "ja" else "Coming with children") in p.question.text
    assert ("大人3人" if lang == "ja" else "3 adults") not in p.question.text
    assert all(a.inferred for a in p.assumptions if a.key == "party_size")
    p = step(p.question.options[1].action)
    assert p.question.key == "party_size"
    # 人数を委ねられても先頭の「1人」を選ばず、未確定のまま進む。
    from app.usecases.dialogue.plan_day_routing import omakase_action

    skip = omakase_action(p)
    assert skip.kind == "skip_question" and skip.key == "party_size"
    skipped = apply_action(st, skip, today=DAY, data=DATA, current_area=None, current_slots={}, lang=lang)
    assert skipped.state.conditions.party_size == old
    p = step(p.question.options[1].action)
    assert p.question.key == "effort"
    p = step(PlanAction(kind="set_condition", key="effort", value="easy"))
    assert p.status == "need_experience"
    assert ("冬期閉鎖" if lang == "ja" else "closed for winter") in p.question.text
    assert ("ゆっくり歩ける程度" if lang == "ja" else "Easy walking") in p.question.text
    assert p.question.lead
    p = step(p.question.options[0].action)
    text = plan_answer_text(p, data=DATA, lang=lang)
    assert ("冬期閉鎖" if lang == "ja" else "closed for winter") in text


@pytest.mark.parametrize(
    "lang,text,count",
    [
        ("ja", "子どもと一緒に行きます", None),
        ("ja", "子連れで", None),
        ("ja", "子ども2人と", 2),
        ("ja", "子ども 2人と", 2),
        ("ja", "子ども二人と", 2),
        ("ja", "子ども12人と", 12),
        ("en", "with my kids", None),
        ("en", "with my two kids", 2),
    ],
)
@pytest.mark.parametrize("model_count", [False, True])
@pytest.mark.parametrize("confirmed", [False, True])
def test_children_text_preserves_adult_count(lang, text, count, confirmed, model_count):
    st = PlanState(intake=True, asked=["party"])
    if confirmed:
        st.conditions.party_size.value = 4
        st.conditions.party_size.status = "confirmed"
    before = st.conditions.party_size.model_copy()
    # モデルが子どもの語を根拠に人数を補っても採用しない。
    args = PlanDayArgs(party_size={"value": 3, "evidence": text}) if model_count else PlanDayArgs()
    result = apply_args(args, st, text, DAY, DATA, lang=lang)
    assert result.state.conditions.party_size == before
    assert result.state.child_count == count
    assert "party_children" in result.state.asked


@pytest.mark.parametrize("lang,text", [("ja", "大人2人で、子どもも一緒"), ("en", "2 adults with my kids")])
def test_explicit_adults_and_children(lang, text):
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA, lang=lang)
    assert result.state.conditions.party_size.value == 2
    assert result.state.conditions.party_size.status == "confirmed"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_children_action_preserves_confirmed_count(lang):
    st = PlanState(intake=True)
    st.conditions.party_size.value, st.conditions.party_size.status = 4, "confirmed"
    st.conditions.youngest.status = "confirmed"
    p = apply_action(
        st,
        PlanAction(kind="set_conditions", items=[{"key": "party_children", "value": True}]),
        today=DAY,
        data=DATA,
        lang=lang,
        current_area=None,
        current_slots={},
    )
    assert p.state.conditions.party_size == st.conditions.party_size
    assert p.state.conditions.youngest.status == "default"


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "rid",
    [
        "GATE-ROAD-1",
        "PLAN-SEASON",
        "PLAN-SEASON-EDGE",
        "PLAN-SEASON-UNKNOWN",
        "PLAN-RAIN-MODE",
        "GATE-WX-1",
        "PLAN-HOURS-CLOSED",
        "GATE-FAC-1",
        "PLAN-HOURS-TIME",
        "PLAN-DAYLIGHT-START",
        "PLAN-EFFORT",
        "PLAN-STEEP",
        "PLAN-NOCAR",
        "PLAN-ACCESS",
        "PLAN-BOOKING",
        "GATE-LEAD-1",
        "GATE-FERRY-2",
        "PLAN-FERRY-UNCONFIRMED",
        "GATE-VOL-2",
        "PLAN-STAY",
        "PLAN-EXPIRED",
        "GATE-SNOW-5",
        "GATE-BEAR-1",
        "GATE-AGE-1",
        "GATE-SOLO-2",
        "GATE-CAP-1",
        "GATE-MOBILITY-1",
        "PLAN-WHEELCHAIR-UNKNOWN",
        "PLAN-PETS",
    ],
)
def test_major_blocks_have_specific_reasons(lang, rid):
    st = PlanState()
    st.conditions.visit_date.value = DAY
    st.conditions.effort.value = "easy"
    ctx = PlanContext.build(DATA, st, NOW, None)
    # ID は実際の判定が返すもの。テンプレート規則も同じ Hit の形で検査する。
    rule = SimpleNamespace(id=rid, what="", why="", do="", text_en=None)
    reason = unavailable_reason(ctx, DATA.activities["ACT-0605"], SimpleNamespace(block=Hit(rule, block=True)), lang)
    assert reason != t("experience.reason.conditions", lang)
    assert not ("{" in reason or "experience.reason." in reason)
    if rid in ("PLAN-EFFORT", "PLAN-STEEP"):
        assert ("歩く量の目安（らく）" if lang == "ja" else "walking effort level (Easy)") in reason


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_unknown_block_fallback(lang):
    st = PlanState()
    st.conditions.visit_date.value = DAY
    ctx = PlanContext.build(DATA, st, NOW, None)
    rule = SimpleNamespace(id="UNKNOWN", what="", why="", do="", text_en=None)
    assert unavailable_reason(ctx, DATA.activities["ACT-0605"], SimpleNamespace(block=Hit(rule)), lang) == t(
        "experience.reason.conditions", lang
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "ゆっくり歩ける程度がいいです"), ("en", "Easy walking, please")])
async def test_text_effort_ack_survives_unavailable_card(lang, text):
    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload

    st = PlanState(intake=True, asked=["values", "experience", "party", "youngest", "party_size", "has_car", "effort"])
    st.focus = "ACT-0605"
    for key, value in [
        ("visit_date", DAY),
        ("start_time", 540),
        ("end_time", 960),
        ("party_size", 2),
        ("youngest", "elementary_low"),
        ("has_car", True),
    ]:
        c = getattr(st.conditions, key)
        c.value, c.status = value, "confirmed"
    shown = PlanPayload(status="need_question", plan_state=st)
    turn = PlanTurn(user_text=text, plan_payload=shown, now=NOW, lang=lang)
    result = await run_plan_day(
        PlanDayArgs(effort={"value": "easy", "evidence": text}), turn, Settings(question_writer=False)
    )
    assert result.status == "need_experience"
    assert ("ゆっくり歩ける程度" if lang == "ja" else "Easy walking") in result.question.text
    assert ("冬期閉鎖" if lang == "ja" else "closed for winter") in result.question.text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_season_range_and_actual_road_opening(lang):
    from dataclasses import replace

    st = PlanState()
    st.conditions.visit_date.value = DAY
    ctx = PlanContext.build(DATA, st, NOW, None)
    act = replace(
        DATA.activities["ACT-0605"],
        raw={"open_windows": [{"start": "2026-05-01", "end": "2026-10-31", "basis": "actual", "year": 2026}]},
    )
    rule = SimpleNamespace(id="PLAN-SEASON", what="", why="", do="", text_en=None)
    reason = unavailable_reason(ctx, act, SimpleNamespace(block=Hit(rule)), lang)
    assert ("期間外（5月1日〜10月31日の体験）の" if lang == "ja" else "it runs May 1 to October 31") in reason
    rule.id = "GATE-ROAD-1"
    reason = unavailable_reason(ctx, act, SimpleNamespace(block=Hit(rule)), lang)
    # 11月の閉鎖に、その年の春の開通実績（4月24日）は添えない
    assert ("例年11月上旬〜4月下旬" if lang == "ja" else "early November to late April") in reason
    assert "4月24日" not in reason and "April 24" not in reason
    st.conditions.visit_date.value = date(2026, 4, 10)
    spring = PlanContext.build(DATA, st, datetime(2026, 4, 1, 8, tzinfo=JST), None)
    reason = unavailable_reason(spring, act, SimpleNamespace(block=Hit(rule)), lang)
    assert ("今年の開通は4月24日" if lang == "ja" else "opens on April 24 this year") in reason


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_unavailable_after_intake_has_finished(lang):
    st = PlanState(intake=True, asked=["intake_done"], focus="ACT-0605")
    st.conditions.visit_date.value, st.conditions.visit_date.status = DAY, "confirmed"
    st.conditions.start_time.value, st.conditions.start_time.status = 540, "confirmed"
    result = plan(st, NOW, None, data=DATA, lang=lang)
    assert result.status == "need_experience"
    assert ("冬期閉鎖" if lang == "ja" else "closed for winter") in result.question.text
