"""ガイド付きの会話：簡潔な答え・任意の質問・答えのない質問のターンの取り消し"""

from datetime import timedelta

import pytest

from app.catalog.activity_store import get_planning_data
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import Interest, PlanAction
from app.usecases.i18n import t
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.date_proposals import apply_period_chips
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.records.conversations import ConversationNotFound, cancel_turn
from app.usecases.records.state_merge import merge_state, split_state
from tests.support.planning_fakes import NOW, fair, rain, state

DAY = NOW.date() + timedelta(days=2)
DATA = get_planning_data()


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("weather", [fair, rain])
def test_short_answer_keeps_change_and_hint(lang, weather):
    p = plan(state(DAY), NOW, weather(DAY), lang=lang)
    text = plan_answer_text(p, lang=lang)
    assert str(sum(bool(s.activity_id) for s in p.slots)) in text
    assert all(s.title in text for s in p.slots if s.activity_id)  # 英語も英名で言う
    assert t("answer.plan_closing", lang) not in text
    assert "雨の日版" not in p.model_dump_json()
    assert "晴れの日版" not in p.model_dump_json()
    if weather == rain:
        assert t("answer.made_rain", lang) in text
        for e in p.excluded:
            if e.reason.rule_id == "PLAN-RAIN-MODE":
                assert e.reason.text == t("rule.PLAN-RAIN-MODE.what", lang)
    p.change_note = "Changed" if lang == "en" else "変更しました"
    p.notes.append(t("answer.unparsed_datetime", lang))
    text = plan_answer_text(p, lang=lang)
    assert p.change_note in text and t("answer.unparsed_datetime", lang) in text


def test_far_future_and_empty_answer():
    from tests.support.planning_fakes import unknown

    day = DAY + timedelta(days=20)
    p = plan(state(day), NOW, unknown(day))
    assert "予報はまだ無いので、晴れの前提で組んでいます。" in plan_answer_text(p)
    empty = p.model_copy(update={"slots": []})
    assert "見つかりませんでした" in plan_answer_text(empty)
    assert t("answer.empty_closing") in plan_answer_text(empty)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_question_priority_once_and_answers(lang):
    st = state(DAY)
    st.conditions.youngest.value = "elementary_low"
    st.conditions.youngest.status = "inferred"
    p = plan(st, NOW, fair(DAY), lang=lang)
    assert p.question.key == "youngest"
    assert len(p.question.options) == 4 and p.question.free_text
    assert p.plan_state.asked == ["youngest"] and st.asked == []
    prefs, conv = split_state(p.plan_state)
    assert merge_state(conv, prefs).asked == ["youngest"]
    p2 = plan(p.plan_state, NOW, fair(DAY), p.question.options[0].action, lang=lang)
    assert p2.question.key == "has_car"
    assert p2.change_note and p2.plan_state.conditions.youngest.status == "confirmed"
    p3 = plan(p2.plan_state, NOW, fair(DAY), p2.question.options[0].action, lang=lang)
    assert p3.question.key == "interest"
    assert len(p3.question.options) == 4
    p4 = plan(p3.plan_state, NOW, fair(DAY), p3.question.options[0].action, lang=lang)
    assert p4.question is None
    assert p4.change_note


def test_effort_before_interests_and_ignored_questions_do_not_repeat():
    st = state(DAY, has_car=True, youngest="none")
    st.interests["mountain"] = Interest(mean=2, n=1)
    p = plan(st, NOW, fair(DAY))
    assert p.question.key == "effort"
    again = plan(p.plan_state, NOW, fair(DAY))
    assert again.question is None or again.question.kind == "lunch"
    assert plan(state(None), NOW, fair(DAY)).question is None
    today = plan(state(NOW.date() + timedelta(days=1)), NOW, fair(NOW.date() + timedelta(days=1)))
    assert today.status == "need_time" and today.question is None


@pytest.mark.parametrize("text", ["with my kids", "with children", "with my son", "with my daughter"])
def test_english_children_inferred_without_llm_age(text):
    out = apply_args(PlanDayArgs(), state(DAY, party_size=1), text, NOW.date(), DATA)
    assert out.state.conditions.youngest.value == "elementary_low"
    assert out.state.conditions.youngest.status == "inferred"
    assert out.state.conditions.party_size.value == 1
    assert out.state.conditions.party_size.status == "confirmed"
    assert plan(out.state, NOW, fair(DAY)).question.key == "youngest"


@pytest.mark.parametrize(
    "text",
    [
        "my kids aren't coming",
        "I won't be bringing my kids",
        "without the children",
        "without my kids",
        "my children are not coming",
        "my daughter stays home",
        "my kids won't come",
        "my kids can't come",
        "my kids will be left behind",
        "leaving my kids behind",
    ],
)
def test_negated_children_do_not_infer_age(text):
    out = apply_args(PlanDayArgs(), state(DAY, party_size=1), text, NOW.date(), DATA)
    assert out.state.conditions.party_size.value == 1
    assert out.state.conditions.youngest.value == "none"


def test_date_question_calendar_wording():
    p = plan(state(None), NOW, fair(DAY))
    apply_period_chips(p, "来週", None, NOW.date())
    assert "来週のどの日に行きますか？" in plan_answer_text(p)
    assert "下のカレンダー" in plan_answer_text(p)
    assert "下のカレンダー" in t("answer.need_date")


@pytest.mark.asyncio
async def test_cancel_unanswered_owned_turn_and_idempotence():
    repos = MemoryRepos()
    user = await repos.create_user("owner", "Owner", "ja")
    other = await repos.create_user("other", "Other", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    msg = await repos.add_message(conv.id, "user", "note", {"kind": "plan_note"})
    assert not await cancel_turn(repos, user, conv.id, msg.id)
    old = await repos.add_message(conv.id, "user", "old prompt", {})
    msg = await repos.add_message(conv.id, "user", "tomorrow", {})
    assert not await cancel_turn(repos, user, conv.id, old.id)
    another = await repos.create_conversation(user.id, "Another trip")
    foreign = await repos.add_message(another.id, "user", "another prompt", {})
    assert not await cancel_turn(repos, user, conv.id, foreign.id)
    with pytest.raises(ConversationNotFound):
        await cancel_turn(repos, other, conv.id, msg.id)
    assert len(await repos.list_messages(conv.id)) == 3
    assert await cancel_turn(repos, user, conv.id, msg.id)
    assert not await cancel_turn(repos, user, conv.id, msg.id)
    msg = await repos.add_message(conv.id, "user", "tomorrow", {})
    await repos.add_message(conv.id, "assistant", "planned", {})
    assert not await cancel_turn(repos, user, conv.id, msg.id)
    assert len(await repos.list_messages(conv.id)) == 4
    with pytest.raises(ConversationNotFound):
        await cancel_turn(repos, user, 999, msg.id)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_named_excluded_reason_survives_shortening(lang):
    p = plan(state(DAY), NOW, rain(DAY), lang=lang)
    assert p.excluded
    e = p.excluded[0]
    text = plan_answer_text(p, e.title, DATA, lang=lang)
    assert e.title in text and e.reason.text in text


@pytest.mark.parametrize("llm_age", [None, {"value": "none", "evidence": "kids"}])
def test_english_children_with_unknown_llm_age_preserve_known_age(llm_age):
    args = PlanDayArgs.model_validate({"youngest": llm_age})
    result = apply_args(args, state(DAY), "with my kids", NOW.date(), DATA)
    assert result.state.conditions.youngest.value == "elementary_low"
    assert result.state.conditions.youngest.status == "inferred"
    known = apply_args(PlanDayArgs(), state(DAY, youngest="junior_high_plus"), "with my kids", NOW.date(), DATA)
    assert known.state.conditions.youngest.value == "junior_high_plus"


@pytest.mark.asyncio
async def test_undo_does_not_repeat_questions(monkeypatch):
    from app.core.settings import get_settings

    monkeypatch.setattr(get_settings(), "intake_questions", False)
    from app.usecases.records import conversations, plan_action

    repos = MemoryRepos()
    user = await repos.create_user("owner", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")

    async def build(st, action=None, **kw):
        return plan(st, NOW, fair(DAY), action)

    monkeypatch.setattr(plan_action, "build_plan", build)
    first, _ = await plan_action.apply_plan_action(
        repos, user, conv.id, PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), now=NOW
    )
    assert first.question.key == "party"
    second, _ = await plan_action.apply_plan_action(repos, user, conv.id, first.question.options[0].action, now=NOW)
    assert second.question.key == "has_car"
    undone, _ = await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(kind="undo"), now=NOW)
    assert undone.question is None
    expected = first.plan_state.model_copy(deep=True)
    expected.asked = list(dict.fromkeys([*second.plan_state.asked, *first.plan_state.asked]))
    assert undone.plan_state == expected
    again, _ = await plan_action.apply_plan_action(repos, user, conv.id, first.question.options[0].action, now=NOW)
    assert again.question.key == "interest"
    assert "party" in again.plan_state.asked


def test_day_over_has_no_optional_question():
    late = NOW.replace(hour=18)
    p = plan(state(late.date()), late, fair(late.date()))
    assert p.status == "day_over" and p.question is None and not p.plan_state.asked


@pytest.mark.parametrize("kind", ["undo", "restore"])
def test_restored_plan_preserves_asked_without_asking(kind):
    st = plan(state(DAY), NOW, fair(DAY)).plan_state
    assert st.asked == ["party"]
    if kind == "restore":
        from app.schemas.plan import Dismissed

        aid = next(iter(DATA.activities))
        st.dismissed = [Dismissed(id=aid, reason="none")]
        action = PlanAction(kind=kind, activity_id=aid)
    else:
        action = PlanAction(kind=kind)
    before = st.model_copy(deep=True)
    restored = plan(st, NOW, fair(DAY), action)
    assert restored.question is None
    assert restored.plan_state.asked == before.asked
    assert st == before
    if kind == "undo":
        assert restored.plan_state == before


@pytest.mark.asyncio
async def test_intake_undo_only_after_plans_and_does_not_repeat_questions(monkeypatch):
    from app.core.settings import Settings
    from app.usecases.planning.apply.preferences import ActionError
    from app.usecases.records import conversations, plan_action

    async def build(st, action=None, **kw):
        return plan(st, NOW, fair(DAY), action)

    monkeypatch.setattr(plan_action, "build_plan", build)
    repos = MemoryRepos()
    user = await repos.create_user("intake-owner", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    settings = Settings(intake_questions=True, intake_voi=False)  # 元に戻すの流れを見る

    async def act(action):
        result = await plan_action.apply_plan_action(repos, user, conv.id, action, now=NOW, settings=settings)
        return result.payload

    p = await act(PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()))
    assert p.status == "need_time" and p.question is None and not p.can_undo
    with pytest.raises(ActionError):
        await act(PlanAction(kind="undo"))
    p = await act(PlanAction(kind="skip_question", key="start_time"))
    # 日付から入った会話でも、条件の前に体験価値の問いを1回だけ聞く（安全網）。おまかせ → 体験の札もおまかせ
    assert p.status == "need_question" and p.question.key == "values" and not p.slots and not p.can_undo
    p = await act(next(o.action for o in p.question.options if o.value_id is None))
    if p.status == "need_experience":
        assert not p.can_undo
        p = await act(PlanAction(kind="chip", chip_id="omakase"))
    assert p.status == "need_question" and p.question.key == "party" and not p.slots
    while p.status == "need_question":
        assert not p.can_undo
        p = await act(p.question.options[0].action)
    assert p.status == "ok" and p.question is None and not p.can_undo
    first = p.plan_state.model_copy(deep=True)
    p = await act(PlanAction(kind="chip", chip_id="more:water"))
    assert p.status == "ok" and p.question is None and p.can_undo
    undone = await act(PlanAction(kind="undo"))
    assert undone.status == "ok" and undone.question is None and not undone.can_undo
    assert undone.plan_state == first
