"""研究者の会話を固定データと天気で通す。"""

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.plan_edit import run_edit
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import plan_answer_text, shown_activity_hint
from tests.planning.edit.test_planning_edit_engine import DAY, NATURE, NOW, D, run, setup
from tests.support.planning_fakes import fair


@pytest.mark.asyncio
async def test_session():
    shown = run(setup())
    weather = fair(DAY, now=NOW)
    replies = []

    async def request(text, previous=""):
        turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=weather, prev_assistant=previous)
        p = await run_plan_day(PlanDayArgs(), turn)
        assert turn.edit is not None
        replies.append(plan_answer_text(p, data=D, first_ok=False))
        return p

    first = await request("体験をもう一つ増やしてください。")
    assert first.question.options[0].label == "延ばす"
    hint = shown_activity_hint(
        "夜でしたら、鳥海温泉保養センター あぽん西浜（6:00〜21:30）で入浴できます。",
        "夜どこか寄れる場所はありませんか？",
        shown,
        D,
        NOW,
    )
    replies.append(hint)
    assert hint == ""  # 場所の質問だけでは行程の付け足しをしない
    hint = shown_activity_hint("あぽん西浜で入浴。", "あぽん西浜を夜に追加して", shown, D, NOW)
    assert "もうプランに入っています" in hint and "夜に移しましょうか？" in hint
    already = await request("そこをプランに組み込んでください。", hint)
    assert "もうプランに入っています" in already.change_note
    nature = await request("入浴の他に自然体験を組み込めないですか？")
    from app.usecases.planning.core.turn_args import EditSpec

    selected = EditSpec.loads(nature.question.options[0].action.value)
    accepted = run_edit(selected, nature.plan_state, nature, NOW, weather, D)
    assert accepted.status == "applied"
    replies.append(accepted.text)
    shown = nature
    typed = await request("延ばして")
    assert typed.slots == accepted.payload.slots
    for p in (typed, accepted.payload):
        stays = [s for s in p.slots if s.kind in ("activity", "lunch")]
        assert [s.start for s in stays] == sorted(s.start for s in stays)
        assert [s.no for s in stays] == list(range(1, len(stays) + 1))
        assert activities(p)["ACT-1001"].after_sunset
        outdoors = [
            s
            for a, s in activities(p).items()
            if {D.activities[a].primary_tag, D.activities[a].secondary_tag} & set(NATURE)
        ]
        assert outdoors and all(s.end <= "16:44" for s in outdoors)
    assert all(w not in text for text in replies for w in ("プランは変わりませんでした", "多めに", "最も近い数"))


@pytest.mark.asyncio
async def test_plan_action_and_events(monkeypatch):
    import app.clients.jma_client as jma
    from app.crud.repos_memory import MemoryRepos
    from app.schemas.plan import PlanAction
    from app.usecases.records import conversations, plan_action, snapshot_store, turn_prep

    async def weather(**kwargs):
        return fair(DAY, now=NOW)

    monkeypatch.setattr(jma, "fetch_weather_context", weather)
    repos = MemoryRepos()
    user = await repos.create_user("EDIT0039", "直しの試験", "ja")
    prep = await turn_prep.prepare_turn(repos, user, None, "プランを作って", NOW)
    shown = run(setup())
    await snapshot_store.save_snapshot(repos, user.id, prep.conversation.id, shown, "chat", None, None)
    from app.usecases.planning.core.turn_args import EditSpec

    offer = run_edit(EditSpec(op="add_one", tags=NATURE), shown.plan_state, shown, NOW, fair(DAY, now=NOW), D)
    await snapshot_store.save_snapshot(repos, user.id, prep.conversation.id, offer.payload, "chat", None, None)
    result = await plan_action.apply_plan_action(
        repos, user, prep.conversation.id, offer.payload.question.options[0].action, NOW, answer="延ばす"
    )
    assert result.reply_message == result.payload.change_note
    rows = await repos.list_messages(prep.conversation.id)
    assert result.reply_highlights
    assert [h.model_dump() for h in result.reply_highlights] == rows[-1].meta["highlights"]
    assert activities(result.payload)["ACT-1001"].after_sunset
    assert result.payload.first_ok is False
    skipped = await plan_action.apply_plan_action(
        repos, user, prep.conversation.id, PlanAction(kind="skip_question", key="edit"), NOW, answer="このままで"
    )
    assert skipped.payload.slots == result.payload.slots
    assert skipped.payload.question is None
    assert skipped.reply_message == "では、このままにします。"
    rows = await repos.list_messages(prep.conversation.id)
    assert [h.model_dump() for h in skipped.reply_highlights] == rows[-1].meta["highlights"]
    events = await repos.list_events(user.id)
    assert [e.data["status"] for e in events if e.kind == "edit_result"] == ["offered", "applied"]
    assert [e.data["intent"] for e in events if e.kind == "edit_requested"] == ["add_one", "extend"]
    assert [e.data["label"] for e in events if e.kind == "option_chosen"] == ["延ばす", "このままで"]


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,answer", [("ja", "はい"), ("en", "yes")])
async def test_accept_night_hint(lang, answer):
    shown = run(setup())
    previous = (
        "あぽん西浜はもうプランに入っています（13:50〜）。夜に移しましょうか？"
        if lang == "ja"
        else "Apon Nishihama is already in your plan (from 13:50). Shall I move it to the evening?"
    )
    turn = PlanTurn(
        plan_payload=shown, user_text=answer, prev_assistant=previous, now=NOW, weather=fair(DAY, now=NOW), lang=lang
    )
    from app.usecases.planning.read.edit_parse import edit_turn_requested

    assert edit_turn_requested(turn)
    result = await run_plan_day(PlanDayArgs(), turn)
    assert turn.edit.status == "applied"
    assert activities(result)["ACT-1001"].after_sunset


@pytest.mark.asyncio
async def test_typed_decline_preserves_rows():
    shown = run(setup())
    from app.usecases.planning.core.turn_args import EditSpec

    offered = run_edit(EditSpec(op="add_one"), shown.plan_state, shown, NOW, fair(DAY, now=NOW), D).payload
    turn = PlanTurn(plan_payload=offered, user_text="このままで", now=NOW, weather=fair(DAY, now=NOW))
    result = await run_plan_day(PlanDayArgs(), turn)
    assert result.slots == shown.slots
    assert result.question is None
    assert result.change_note == "では、このままにします。"


@pytest.mark.parametrize(
    "text", ["トイレってある？", "元滝伏流水にトイレはある？", "Does Mototaki have toilets?", "Can I walk to Mototaki?"]
)
def test_no_activity_hint_for_place_questions(text):
    shown = run(setup())
    assert shown_activity_hint("元滝伏流水 / Mototaki Spring Water", text, shown, D, NOW) == ""
