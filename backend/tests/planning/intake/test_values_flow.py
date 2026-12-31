"""Values-first production intake, free-text learning and experiment records."""

import asyncio
import json
import re
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import VALUE_IDS, PlanAction, PlanPayload, PlanState
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.value_mentions import value_mentions
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.records import conversations, plan_action, snapshot_store
from app.usecases.records import experiment_export as export
from tests.support.planning_fakes import fair, state

D = get_planning_data()
DAY = date(2026, 10, 27)
NOW = datetime(2026, 10, 26, 8, tzinfo=JST)
JA = re.compile(r"[ぁ-ヺ一-龯]")


def chat(text="鳥海山に行きたい", shown=None, lang="ja", args=None, **kwargs):
    turn = PlanTurn(
        user_text=text,
        plan_payload=shown,
        now=NOW,
        weather=fair(DAY),
        intake_questions=True,
        offer_options=True,
        lang=lang,
        **kwargs,
    )
    return asyncio.run(run_plan_day(args or PlanDayArgs(), turn))


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_first_values_question_and_tap_cards(lang):
    p = chat(lang=lang)
    assert p.status == "need_question" and p.question.key == "values"
    assert p.question.kind == "values" and p.question.max_choices == 2 and p.question.free_text
    assert [o.value_id for o in p.question.options[:-1]] == list(VALUE_IDS)
    for v, o in zip(VALUE_IDS, p.question.options):
        assert o.label == D.value_labels[v][lang]
        assert o.answer == (f"「{o.label}」がいいです" if lang == "ja" else f'"{o.label}", please')
        assert o.action.key == "values" and o.action.value == v
    assert p.question.options[-1].action.value == "omakase"
    assert not any(h.kind == "experience" for h in p.plan_state.history)
    before = p.plan_state.model_dump()
    cards = plan(
        p.plan_state,
        NOW,
        fair(DAY),
        PlanAction(kind="set_condition", key="values", value="view,rest"),
        data=D,
        lang=lang,
    )
    assert p.plan_state.model_dump() == before
    assert cards.status == "need_experience" and cards.question.kind == "experience"
    assert cards.question.text.startswith(
        "景色と、のんびりを大事にしますね。"
        if lang == "ja"
        else "I'll keep the scenery and taking it easy at the heart of the day."
    )
    # 確認の1文のあとで価値を繰り返さない
    assert cards.question.text.count("のんびり" if lang == "ja" else "taking it easy") == 1
    reasons = [o.reason for o in cards.question.options if o.activity_id]
    for value in ("view", "rest"):
        assert any(D.value_labels[value]["short_en" if lang == "en" else "short_ja"] in r for r in reasons)
    assert all(o.detail is None for o in cards.question.options if o.activity_id)
    if lang == "en":
        assert not JA.search(cards.question.text)
        assert all(not JA.search(o.answer or "") and not JA.search(o.reason or "") for o in cards.question.options)


def test_omakase_cards_no_interest_ask():
    p = chat()
    cards = plan(p.plan_state, NOW, fair(DAY), p.question.options[-1].action, data=D)
    assert cards.status == "need_experience" and cards.question.kind == "experience"
    assert cards.question.text.startswith("おまかせですね。季節に合う過ごし方から選びます。")
    assert len([o for o in cards.question.options if o.activity_id]) == 3


def test_typed_values_and_first_utterance_ack():
    p = chat("子どもと静かに自然を感じたい", chat())
    assert p.plan_state.chosen_values == ["rest", "view"]
    assert p.status == "need_experience"
    p = chat("のんびり温泉に行きたい")
    assert p.plan_state.chosen_values == ["rest"] and "values" in p.plan_state.asked
    # 利用者の語（温泉）と価値を1文で受ける。
    assert p.status == "need_date" and p.notes[0].startswith("温泉、のんびりを大事にしますね。")


def test_named_interest_suppresses_cards_and_fact_fallback():
    p = chat("温泉に行きたい")
    assert p.question.key == "values" and "experience" in p.plan_state.asked
    p = plan(p.plan_state, NOW, fair(DAY), p.question.options[0].action, data=D)
    assert p.status == "need_date"
    p = chat("明日10時、元滝の駐車場はありますか？")
    assert p.status == "need_question" and p.question.key == "values"


@pytest.mark.parametrize("text", ["もっと静かに過ごしたい", "もっとゆっくりしたい"])
def test_value_refine_replans_and_pace(text):
    st = state(DAY, start_time=600)
    st.intake = True
    st.asked = ["values", "experience", "intake_done"]
    shown = plan(st, NOW, fair(DAY), data=D)
    p = chat(text, shown)
    assert p.status == "ok" and p.plan_state.values["rest"].mean > 0
    assert p.plan_state.values["rest"].n == 1
    if "ゆっくり" in text:
        assert p.plan_state.conditions.effort.value == "easy"
        assert p.plan_state.values["move"].mean < 0


@pytest.mark.parametrize(
    "text,likes,dislikes",
    [
        ("景色を眺めたい", ["view"], []),
        ("景色を眺めたくない", [], ["view"]),
        ("I don't want to relax", [], ["rest"]),
        ("local culture and scenery", ["local", "view"], []),
        ("ゆっくり歩きたい", [], []),
        ("しっかり歩きたい", [], []),
        ("鳥海山", [], []),
    ],
)
def test_keyword_mentions(text, likes, dislikes):
    assert value_mentions(text) == (likes, dislikes)


def test_llm_values_require_real_evidence():
    for evidence, accepted in [("気分転換", True), ("リラックス", False), ("鳥海山", False)]:
        args = PlanDayArgs(values=[dict(value="rest", direction="like", evidence=evidence)])
        out = apply_args(args, PlanState(), "鳥海山で気分転換したい", DAY, D)
        assert ("rest" in out.state.values) is accepted
        if accepted:
            assert out.changed


def test_period_carry_through_values_and_cards():
    p = chat("来月上旬に行きたい")
    assert p.question.key == "values" and p.notes
    cards = chat("おまかせします", p)
    assert cards.status == "need_experience" and cards.notes == p.notes
    next_q = chat("おまかせで", cards)
    assert next_q.status == "need_date" and next_q.date_chips == p.date_chips


def test_trace_values_does_not_search():
    p = chat()
    rows = plan_action.plan_action_trace(p, None, None, True, now=NOW)
    assert "experience" not in [r.key for r in rows]
    assert "next_question" in [r.key for r in rows]


def test_snapshot_events_export_and_csv(tmp_path):
    from app.cli.export_experiment import parse_args, run

    p = chat()

    async def scenario():
        repos = MemoryRepos()
        user = await repos.create_user("032", "032", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        action = PlanAction(kind="set_condition", key="values", value="view,rest")
        cards = plan(p.plan_state, NOW, fair(DAY), action, data=D)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, cards, "plan", action, None, answer_via="tap")
        st = cards.plan_state.model_copy(deep=True)
        st.conditions.visit_date.value = DAY
        st.conditions.start_time.value = 600
        st.asked.append("intake_done")
        st.prompted_time = True
        ok = plan(st, NOW, fair(DAY), data=D)
        # Export consumes the tags captured at plan time, including old payloads without them.
        assert any(slot.activity_id for slot in ok.slots)
        for slot in ok.slots:
            if slot.activity_id:
                slot.value_tags = D.value_tags[slot.activity_id]
        await snapshot_store.save_snapshot(repos, user.id, conv.id, ok, "chat", None, None)
        d = await export.load_participant(repos, user)
        row = export.participant_row(d)
        assert row["values_selected"] == "view;rest" and row["values_selected_via"] == "tap"
        assert row["value_observations"] == 2 and row["value_sources"] == "question:2"
        assert json.loads(row["values_final"])["view"] > 0
        plans = export.value_plan_rows(d)
        assert len(plans) == 1 and plans[0]["chosen_values"] == "view;rest"
        assert json.loads(plans[0]["value_tags"])
        assert await run(parse_args(["--out", str(tmp_path)]), repos) == 0
        assert (tmp_path / "value_plans.csv").read_text(encoding="utf-8-sig").startswith("login_id,conversation_id,")

    asyncio.run(scenario())


def test_values_argument_reaches_tool():
    from app.core.settings import get_settings
    from app.usecases.tools import ToolContext, plan_day, use_tool_context

    async def scenario():
        turn = PlanTurn(
            user_text="ひとやすみしたい", now=NOW, weather=fair(DAY), intake_questions=True, offer_options=True
        )
        ctx = ToolContext(settings=get_settings(), plan_turn=turn)
        with use_tool_context(ctx):
            await plan_day.ainvoke({"values": [{"value": "rest", "direction": "like", "evidence": "ひとやすみ"}]})
        assert turn.latest.plan_state.chosen_values == ["rest"]
        assert not ctx.errors

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "text,likes,dislikes",
    [
        ("のんびりはしたくないです", [], ["rest"]),  # 「は」を挟んだ打ち消し
        ("地元の友だちと4人で行きます", [], []),  # 「地元の」だけでは土地の暮らしにしない（V009）
        ("地元の食や祭りにふれたい", ["local"], []),
    ],
)
def test_value_mentions_negation_and_local(text, likes, dislikes):
    from app.usecases.planning.read.value_mentions import value_mentions

    assert value_mentions(text) == (likes, dislikes)


def test_values_question_keeps_hints_and_omakase_is_not_a_value():
    # 読み取れない日付の語句があれば、先に日付を聞き直す（価値は条件の前に安全網で聞く）
    p = chat("2月30日に行きたい")
    assert p.status == "need_date" and "読み取れ" in " ".join(p.notes)
    assert "values" not in p.plan_state.asked and "experience" in p.plan_state.asked
    # 「おまかせで」を根拠にした LLM の価値は捨てる
    from app.usecases.planning.core.turn_args import ValueArg

    q = chat("おまかせで", args=PlanDayArgs(values=[ValueArg(value="view", direction="like", evidence="おまかせ")]))
    assert "view" not in q.plan_state.chosen_values


def test_pace_wish_shifts_values_even_when_llm_gives_effort():
    from app.usecases.planning.core.turn_args import EffortArg

    first = chat()
    st = first.plan_state
    st.asked += ["values", "experience", "intake_done"]
    shown = PlanPayload(status="ok", plan_state=st)
    p = chat(
        "もっとゆっくりしたい", shown=shown, args=PlanDayArgs(effort=EffortArg(value="easy", evidence="ゆっくりしたい"))
    )
    assert p.plan_state.values["rest"].mean > 0 and p.plan_state.values["move"].mean < 0


@pytest.mark.parametrize(
    "text",
    [
        "来週の土曜、本荘のほうで神社を見たい",
        "今度の土曜、紅葉を見ながら森の中を歩きたい",
        "10月25日、彼女と2人でカヌーに乗りたい",
    ],
)
def test_first_utterance_topics_keep_values_question(text):
    p = chat(text)
    assert not p.plan_state.chosen_values
    assert not p.plan_state.values
    assert p.question.key == "values"


@pytest.mark.parametrize("text", ["紅葉", "神社", "カヌー", "自転車で行く", "歴史のある場所"])
def test_refine_topics_do_not_fill_values(text):
    st = state(DAY, start_time=600)
    st.intake = True
    st.asked = ["values", "experience", "intake_done"]
    shown = plan(st, NOW, fair(DAY), data=D)
    p = chat(text, shown)
    assert p.plan_state.chosen_values == shown.plan_state.chosen_values
    assert p.plan_state.values == shown.plan_state.values
