"""種類を最後へ、プランに無い種類を外す、おまかせの返事。ja/en。"""

import pytest

from app.usecases.i18n import t
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.edit_request import absent_kind_removal, boundary_request, ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.planning.edit.test_edit_ops import turn
from tests.planning.edit.test_planning_edit_engine import NOW, D, run, setup


def with_second_bath(lang):
    shown = run(setup(540), lang)
    last = shown.slots[-1]
    new = last.model_copy(
        deep=True,
        update={
            "activity_id": "ACT-1002",
            "title": D.activities["ACT-1002"].name(lang),
            "start": "15:35",
            "end": "16:35",
        },
    )
    shown.slots.append(new)
    return shown


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "帰りに温泉よりたい"),
        ("ja", "最後に温泉に寄りたい"),
        ("ja", "温泉は最後にして"),
        ("en", "put hot springs last"),
        ("en", "I want a hot spring on the way back"),
    ],
)
def test_boundary_is_read_not_removal(lang, text):
    assert boundary_request(text, D)
    shown = with_second_bath(lang)
    ops = ops_from_text(text, turn(shown, text, lang))
    assert ops and all(o.op != "remove" for o in ops)


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "温泉は最後にして"),
        ("ja", "帰りに温泉よりたい"),
        ("en", "put hot springs last"),
        ("en", "I would like a hot spring on the way back"),
    ],
)
def test_already_last_says_so_and_records(lang, text):
    shown = with_second_bath(lang)
    tr = turn(shown, text, lang)
    result = run_plan_edit(ops_from_text(text, tr), tr, user_text=text)
    assert result.slots == shown.slots
    assert result.edit_result and result.edit_result["reply"] == result.change_note  # 記録される（LLM の文に任せない）
    assert tr.payloads and tr.payloads[-1] is result
    if lang == "ja":
        assert "最後はもう" in result.change_note and "（温泉）です" in result.change_note
        assert "あぽん西浜も温泉ですが、移動と営業時間の都合で午後の早い時間のままです" in result.change_note
        assert "並べ直" not in result.change_note
    else:
        assert "already" in result.change_note and "also hot spring" in result.change_note
    assert result.question is None


@pytest.mark.parametrize("lang,text", [("ja", "帰りに温泉よりたい"), ("en", "I want a hot spring on the way back")])
def test_single_bath_last_has_no_other_clause(lang, text):
    shown = run(setup(540), lang)
    first = True
    keep = []
    for s in shown.slots:
        if s.activity_id and D.activities[s.activity_id].primary_tag == "onsen":
            if not first:
                continue
            first = False
        keep.append(s)
    shown.slots = keep
    tr = turn(shown, text, lang)
    result = run_plan_edit(ops_from_text(text, tr), tr, user_text=text)
    assert result.slots == shown.slots
    assert "移動と営業時間" not in result.change_note and "also" not in result.change_note


@pytest.mark.parametrize(
    "lang,text", [("ja", "やっぱ温泉なしで"), ("en", "no hot springs after all, please skip them")]
)
def test_removing_absent_kind_says_so(lang, text):
    shown = run(setup(540), lang)
    # 温泉を外したプラン
    shown.slots = [s for s in shown.slots if not (s.activity_id and D.activities[s.activity_id].primary_tag == "onsen")]
    assert absent_kind_removal(text, shown, D)
    tr = turn(shown, text, lang)
    ops = ops_from_text(text, tr)
    assert ops and ops[0].op == "remove"
    result = run_plan_edit(ops, tr, user_text=text)
    assert result.slots == shown.slots
    assert result.question is None
    assert ("温泉はもう入っていません" if lang == "ja" else "no hot spring") in result.change_note
    assert "替える" not in result.change_note and "replace" not in result.change_note.lower()


def test_removal_with_kind_present_is_not_absent():
    shown = run(setup(540), "ja")
    assert absent_kind_removal("温泉なしで", shown, D) is None


@pytest.mark.parametrize("text", ["温泉は午後にして", "温泉の最後の営業時間は？", "最後に何を見ればいい？"])
def test_not_boundary(text):
    assert boundary_request(text, D) is None


def test_claim_without_change_is_replaced():
    from app.usecases.chat_turn.finalize import CLAIMS_CHANGE

    assert CLAIMS_CHANGE.search("温泉を最後に並べ直します。")
    assert CLAIMS_CHANGE.search("I'll move the hot spring to the end.")
    assert not CLAIMS_CHANGE.search("最後はもう眺海の湯（温泉）です。")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text", [("ja", "帰りに温泉よりたい"), ("ja", "温泉は最後にして"), ("en", "put hot springs last")]
)
async def test_bubble_through_plan_day(lang, text):
    """入口（plan_day）でも、記録された「もう最後です」の文が返事になり、外す・並べ直すと言わない。"""
    from app.core.settings import Settings
    from app.usecases.chat_turn.plan_narration import chat_plan_text

    shown = with_second_bath(lang)
    tr = turn(shown, text, lang)
    out = await run_plan_day(PlanDayArgs(), tr, Settings())
    assert tr.latest is out and out.slots == shown.slots
    bubble = chat_plan_text(out, tr, Settings())
    assert ("最後はもう" if lang == "ja" else "already") in bubble
    for bad in ("外しました", "並べ直", "Removed", "reorder"):
        assert bad not in bubble


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "やっぱ温泉なしで"), ("en", "no hot springs, please skip them")])
async def test_absent_removal_through_plan_day(lang, text):
    from app.core.settings import Settings
    from app.usecases.chat_turn.plan_narration import chat_plan_text

    shown = run(setup(540), lang)
    shown.slots = [s for s in shown.slots if not (s.activity_id and D.activities[s.activity_id].primary_tag == "onsen")]
    tr = turn(shown, text, lang)
    out = await run_plan_day(PlanDayArgs(), tr, Settings())
    assert tr.latest is out and out.slots == shown.slots and out.question is None
    bubble = chat_plan_text(out, tr, Settings())
    assert ("温泉はもう入っていません" if lang == "ja" else "no hot spring") in bubble
    assert "替える" not in bubble and "Swap" not in bubble


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_omakase_card_without_place_has_no_mountain_name(lang):
    from app.usecases.planning.write.experience import decide
    from tests.support.planning_fakes import fair

    st = setup(540)
    d = decide(st, NOW, fair(st.conditions.visit_date.value, now=NOW), D, lang, area=None, place_label=None)
    if d.question is None:
        pytest.skip("no card")
    text = d.question.text
    assert "鳥海山なら" not in text and "Mt. Chokai" not in text and "your time in" not in text
    assert text  # 自然な1文
    d2 = decide(
        st,
        NOW,
        fair(st.conditions.visit_date.value, now=NOW),
        D,
        lang,
        area=None,
        place_label="遊佐" if lang == "ja" else "Yuza",
    )
    assert d2.question is None or ("遊佐" in d2.question.text or "Yuza" in d2.question.text or d2.question.text == text)


def test_area_any_texts():
    assert t("experience.area_any", "ja") == "いまの時期に合いそうな過ごし方を選びました。どれが気になりますか？"
    assert (
        t("experience.area_any", "en")
        == "Here are a few ways to spend the day that suit this season. Which appeals to you?"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,first,text", [("ja", "景色", "任せる"), ("en", "scenery", "up to you")])
async def test_omakase_bubble_has_no_unspoken_place(lang, first, text):
    from tests.planning.intake.test_intake_remainder import Talk

    talk = Talk(lang)
    await talk.say("なんかいい感じのプランつくって" if lang == "ja" else "any good day trip here")
    await talk.say(text)
    for bubble in talk.bubbles:
        assert "鳥海山なら" not in bubble and "Mt. Chokai" not in bubble


# 登録の関心は引用してよい。言っていない関心は引用しない


def _registered_state(tags, lang_day=None):
    from datetime import date

    from app.schemas.plan import PlanState
    from app.usecases.planning.apply.preferences import observe
    from tests.planning.intake.test_intake_remainder import DAY

    st = PlanState(intake=True)
    st.conditions.visit_date.value = DAY
    st.conditions.visit_date.status = "confirmed"
    for tag in tags:
        observe(st, tag, 2.0, 1.0, status="inferred")
        st.interests[tag] = st.interests[tag].model_copy(update={"registered": True})
    return st


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_registered_interests_are_quoted(lang):
    from app.usecases.planning.write.experience import decide
    from tests.planning.intake.test_intake_remainder import DAY
    from tests.planning.intake.test_intake_remainder import NOW as N
    from tests.support.planning_fakes import fair

    st = _registered_state(["food", "onsen"])
    d = decide(st, N, fair(DAY, now=N), D, lang, area=None, place_label=None)
    assert d.question is not None
    assert ("お好き" if lang == "ja" else "Since you like") in d.question.text
    assert "鳥海山なら" not in d.question.text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_registered_mountain_out_of_season_is_said(lang):
    from app.usecases.planning.write.experience import decide
    from tests.planning.intake.test_intake_remainder import DAY
    from tests.planning.intake.test_intake_remainder import NOW as N
    from tests.support.planning_fakes import fair

    st = _registered_state(["mountain"])
    d = decide(st, N, fair(DAY, now=N), D, lang, area=None, place_label=None)
    assert d.question is not None
    assert ("季節外" if lang == "ja" else "out of season") in d.question.text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_unregistered_unspoken_interest_is_not_quoted(lang):
    """登録は滝・湧水・海だけ。言っていない山（推測・既定値）は引用しない。"""
    from app.usecases.planning.write.experience import decide
    from tests.planning.intake.test_intake_remainder import DAY
    from tests.planning.intake.test_intake_remainder import NOW as N
    from tests.support.planning_fakes import fair

    st = _registered_state(["water"])
    from app.usecases.planning.apply.preferences import observe

    observe(st, "mountain", 2.0, 1.0, status="inferred")  # 推測：evidence も registered も無い
    d = decide(st, N, fair(DAY, now=N), D, lang, area=None, place_label=None)
    if d.question is not None:
        text = d.question.text
        assert "登山" not in text and "climbing" not in text and "hiking" not in text.lower()
        assert ("out of season" not in text and "季節外" not in text) or "mountain" not in (d.season_out or [])


def test_registered_flag_round_trips():
    from app.usecases.records.state_merge import merge_state, split_state

    st = _registered_state(["onsen"])
    prefs, _ = split_state(st)
    assert merge_state(None, prefs).interests["onsen"].registered is True
    assert "registered" not in split_state(_registered_state([]))[0]["interests"]
