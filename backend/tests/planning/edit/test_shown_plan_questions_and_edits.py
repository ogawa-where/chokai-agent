"""表示済みプランへの質問と編集の回帰。外部接続は使わない。"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from app.core.settings import Settings
from app.usecases.planning.core.turn_args import PlanTurn
from tests.planning.engine.test_chat_plan import _shown_turn, turn
from tests.support.chat_fakes import SEARCH_STEP, ScriptedChatModel, collect, only, store

QUESTIONS = [
    ("L2-EN-FIRST-001:4", "What time does Apon Nishihama close?"),
    ("L2-EN-FIRST-003:2", "Why did you choose this plan?"),
    ("L2-JA-DATE-001:3", "その日は雨ですか？"),
    ("L2-EN-DATE-001:5", "Will it rain that day?"),
    ("L2-JA-TIME-003:3", "元滝の駐車場は？"),
    ("L2-EN-PARTY-004:3", "Is there a toilet?"),
    ("L2-JA-Q-003:2", "なぜこのプランにしたの？"),
    ("L2-JA-Q-003:3", "お昼はどこで食べればいい？"),
    ("L2-JA-SAFE-001:2", "クマは出ますか？"),
    ("L2-JA-SAFE-001:3", "熊鈴は必要？"),
    ("L2-JA-SAFE-002:3", "一人でも大丈夫ですか？"),
    ("L2-EN-Q-003:2", "Where should we eat lunch?"),
    ("L2-EN-SAFE-001:2", "Are there bears around here?"),
    ("L2-EN-SAFE-001:3", "Should I bring a bear bell?"),
    ("L2-EN-SAFE-002:3", "Is it safe to go alone?"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id,text", QUESTIONS, ids=[x[0] for x in QUESTIONS])
@pytest.mark.parametrize("model_calls_plan", [False, True])
async def test_shown_question_never_forces_or_rebuilds(store, monkeypatch, case_id, text, model_calls_plan):
    from app.usecases import chat_turn
    from app.usecases.chat_turn import sources

    # 質問の検索をモデルが選ぶ場合と、誤って計画ツールを選ぶ場合を同じ条件で確認する。
    monkeypatch.setattr(sources, "placeless_hint", lambda *a, **k: None)
    st, shown = _shown_turn()
    original = shown.model_dump()
    script = [{"tool_calls": [{"name": "plan_day", "id": "p", "args": {}}]}] if model_calls_plan else []
    script += [
        SEARCH_STEP,
        {
            "content": "クマについて確認してください。"
            if case_id.startswith("L2-JA")
            else "Check the bear safety guidance."
        },
    ]
    llm = ScriptedChatModel(script=script)
    t = turn()
    events = await collect(
        messages=[{"role": "user", "content": text}],
        llm=llm,
        store=store,
        settings=Settings(answer_check_enabled=False),
        plan_state=st,
        plan_payload=shown,
        plan_turn=t,
    )
    import re

    from app.usecases.planning.write.why_plan import why_plan_answer

    lunch = case_id.startswith("L2-JA") and re.search(r"(?:お昼|昼食|ランチ).*?(?:どこ|場所|おすすめ|何)", text)
    if why_plan_answer(text, shown, "en" if case_id.startswith("L2-EN") else "ja") or lunch:
        # 「なぜこのプラン？」とお昼の候補はコードが表示中のプランと資料から答える（LLM は呼ばない）。組み直さないことだけ確かめる
        assert not llm.seen_tool_choice
        assert not only(events, "plan")
        assert shown.model_dump() == original
        assert not t.payloads
        return
    choice = llm.seen_tool_choice[0]
    from app.usecases.answers.forecast import forecast_question

    if forecast_question(text):
        assert choice == {"type": "function", "function": {"name": "get_forecast"}}
    else:
        assert not isinstance(choice, dict), choice
    assert not only(events, "plan")
    assert shown.model_dump() == original
    assert not t.payloads
    assert len(llm.seen_messages) == len(script)
    assert any(e["tool"] == "search_knowledge" for e in only(events, "tool_start"))
    if model_calls_plan:
        assert t.question


@pytest.mark.parametrize(
    "text",
    [
        "We can stay out late — squeeze in a couple more places.",
        "out late",
        "late is fine",
        "We don't mind being late",
        "We don't mind getting back late",
        "暗くなっても平気",
        "暗くなっても大丈夫",
        "暗くなってもいい",
        "夜までいい",
        "夜まで大丈夫",
        "遅くなっても",
    ],
)
def test_evening_consent_phrasings(text):
    from app.usecases.planning.read.edit_request import late_consent

    assert late_consent(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["plan_day", "edit_plan"])
async def test_edit_reply_is_code_owned_even_with_model_preamble(store, tool):
    from tests.planning.edit.test_planning_edit_engine import NOW, run, setup
    from tests.support.planning_fakes import fair

    shown = run(setup(540), "en")
    text = "More hot springs please" if tool == "plan_day" else "Remove the first stop, please."
    args = {} if tool == "plan_day" else {"ops": [{"op": "remove", "target": "1"}]}
    llm = ScriptedChatModel(
        script=[
            {"preamble": "UNTRUSTED MODEL NARRATIVE. " * 30, "tool_calls": [{"name": tool, "id": "p", "args": args}]},
            {"content": "UNTRUSTED MODEL NARRATIVE."},
        ]
    )
    t = PlanTurn(now=NOW, weather=fair(shown.date), lang="en")
    events = await collect(
        messages=[{"role": "user", "content": text}], llm=llm, store=store, plan_payload=shown, plan_turn=t
    )
    answer = "".join(e["text"] for e in only(events, "token"))
    for replacement in only(events, "answer_replace"):
        answer = replacement["text"]
    assert "UNTRUSTED" not in answer
    assert only(events, "plan")
    assert len(llm.seen_messages) == 1
    assert "plan for" not in answer and "planned" not in answer


def test_origin_answer_outside_chips_is_preserved():
    from eval.dialogue_runner import intake_option

    question = {
        "key": "origin",
        "options": [{"label": "道の駅おおうち", "action": {"kind": "chip", "chip_id": "origin:ORG-0006"}}],
    }
    selected = intake_option(question, {"origin": "ORG-0018"}, {})
    assert selected["action"] == {"kind": "set_condition", "key": "origin", "value": "ORG-0018"}


@pytest.mark.asyncio
async def test_first_named_main_activities_survive_origin_question():
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.planning.edit.test_planning_edit_engine import DAY, NOW
    from tests.support.planning_fakes import fair, state

    st = state(DAY, start_time=540, end_time=990)
    st.intake = True
    st.asked = ["values", "experience", "voi"]
    st.chosen_values = ["view"]
    t = PlanTurn(
        plan_state=st,
        now=NOW,
        weather=fair(DAY),
        user_text="ジオガイドと歩く滝めぐり（元滝・奈曽の白滝ほか）と眺海の湯に寄りたいです。主な体験はこの2か所にして、昼食も入れてください。",
    )
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.status == "need_question" and p.question.key == "origin"
    assert set(p.plan_state.day.include) == {"ACT-0901", "ACT-1002"}
    from app.schemas.plan import PlanAction
    from app.usecases.planning.run.engine import plan

    q = plan(p.plan_state, NOW, fair(DAY), PlanAction(kind="set_condition", key="origin", value="ORG-0018"))
    assert q.plan_state.origin.ref == "ORG-0018"
    assert set(q.plan_state.day.include) == {"ACT-0901", "ACT-1002"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,op",
    [
        ("ちょっと詰まっているので、もう少しゆったりにしたいです", "fewer"),
        ("お昼はどこか景色のいいところで食べたいです", "set_lunch"),
        ("Could you work in something by the sea as well?", "add"),
        ("Swap the second stop for something indoors, please.", "replace"),
        ("せっかくだから海の近くも寄りたいな", "add"),
    ],
)
async def test_modification_phrasings_use_short_verified_reply(text, op):
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    from app.usecases.planning.core.plan_view import activities
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.planning.edit.test_planning_edit_engine import NOW, D, run, setup
    from tests.support.planning_fakes import fair

    shown = run(setup(540))
    t = PlanTurn(
        plan_payload=shown, user_text=text, now=NOW, weather=fair(shown.date), lang="en" if text.isascii() else "ja"
    )
    assert op in [o.op for o in ops_from_text(text, t)]
    p = await run_plan_day(PlanDayArgs(), t)
    reply = chat_plan_text(p, t, Settings())
    assert p.edit_result
    assert len(re.findall(r"[。.!?](?:\s|$)|。", reply)) <= 3
    assert not any(x in reply for x in ("件組みました", "件のプラン", "10月", "forecast", "もう全部"))
    if op == "fewer":
        assert len(activities(p)) < len(activities(shown))
        assert p.plan_state.day.pace == "slow"
    if op == "replace":
        removed = list(activities(shown))[1]
        assert removed not in activities(p)
        added = set(activities(p)) - set(activities(shown))
        assert added and all(D.activities[a].indoor_outdoor == "indoor" for a in added)
    if op == "add":
        added = set(activities(p)) - set(activities(shown))
        from app.usecases.planning.run.edit_state import near_sea

        # 海辺の町の区分の場所（あぽん西浜・ねむの丘）も海の近く。
        assert all(near_sea(D.activities[a], D) for a in added)
        assert added or any(x in reply for x in ("移動が合いません", "travel time", "入りません", "does not fit"))
    if op == "set_lunch":
        spot = next(s.lunch.spot_id for s in p.slots if s.lunch and s.lunch.spot_id)
        if not (D.lunch_spots[spot].value_tags.get("view") or "海" in str(D.lunch_spots[spot].experience)):
            # 景色の良い代案も、移動上限に収まらなければ現在のお昼を残す。
            from app.usecases.planning.core.turn_args import EditSpec

            assert spot == next(s.lunch.spot_id for s in shown.slots if s.lunch and s.lunch.spot_id)
            assert p.question and all(EditSpec.loads(o.action.value).target == "packed" for o in p.question.options)
            assert "見つかりませんでした" in reply
        repeated = PlanTurn(plan_payload=p, user_text=text, now=NOW, weather=t.weather, prev_assistant=reply)
        q = await run_plan_day(PlanDayArgs(), repeated)
        assert chat_plan_text(q, repeated, Settings()) != reply
        assert next(s.lunch.spot_id for s in q.slots if s.lunch and s.lunch.spot_id) == spot


@pytest.mark.asyncio
async def test_skip_horse_replaces_the_horse():
    from app.usecases.planning.core.plan_view import activities
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.planning.edit.test_planning_edit_engine import NOW, run, setup
    from tests.support.planning_fakes import fair

    st = setup(540)
    st.origin = None
    st.day.include = {"ACT-0703": "any"}
    shown = run(st)
    assert "ACT-0703" in activities(shown)
    t = PlanTurn(
        plan_payload=shown,
        now=NOW,
        weather=fair(shown.date),
        user_text="馬に乗るのは今回は見送って、代わりに別の体験にしてもらえますか",
    )
    p = await run_plan_day(PlanDayArgs(), t)
    assert "ACT-0703" not in activities(p)
    assert set(activities(p)) - set(activities(shown))
    assert p.edit_result["changed"]


def test_stay_out_late_extends_rain_plan_without_another_consent():
    from datetime import date

    from app.schemas.plan import Interest
    from app.usecases.planning.core.plan_view import activities
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.run.plan_edit import run_plan_edit
    from tests.planning.edit.test_planning_edit_engine import NOW, D, setup
    from tests.support.planning_fakes import rain

    st = setup(540)
    st.conditions.visit_date.value = date(2026, 10, 28)
    st.conditions.end_time.value = 990
    st.interests = {}
    st.values = {"local": Interest(mean=2, n=2, status="confirmed")}
    wx = rain(st.conditions.visit_date.value, now=NOW)
    shown = plan(st, NOW, wx, data=D, lang="en")
    t = PlanTurn(
        plan_payload=shown,
        now=NOW,
        weather=wx,
        lang="en",
        user_text="We can stay out late — squeeze in a couple more places.",
    )
    p = run_plan_edit(ops_from_text(t.user_text, t), t)
    assert len(activities(p)) > len(activities(shown))
    assert p.plan_state.conditions.end_time.value > shown.plan_state.conditions.end_time.value
    assert "You can choose Extend" not in p.edit_result["reply"]
    assert all(
        D.activities[s.activity_id].indoor_outdoor == "indoor" for s in p.slots if s.activity_id and s.after_sunset
    )
