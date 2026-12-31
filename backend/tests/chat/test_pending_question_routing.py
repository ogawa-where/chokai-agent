"""質問待ち・プラン無しのとき plan_day に回すかの線（plan_day_routing.py）と、問いの繰り返しの抑え。

L3-EN-NAT-003（dialogue-p54-base-long-en）：日付待ちのあと質問・相づち・雑談がすべて plan_day に
回り、「Let's carry on. Please tell me the date you want to go.」が13ターン続いた。
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload, PlanState, Question, QuestionOption
from app.usecases.dialogue.plan_day_routing import pending_answer, pending_plan_allowed, plan_intent, question

TODAY = date(2026, 10, 28)
DATA = get_planning_data()
CASES = [
    json.loads(line) for line in (Path(__file__).parents[3] / "eval/dialogue/cases.jsonl").read_text().splitlines()
]


def card(key, options=()):
    status = {"visit_date": "need_date", "start_time": "need_time", "experience": "need_experience"}.get(
        key, "need_question"
    )
    return PlanPayload(
        status=status, plan_state=PlanState(), question=Question(key=key, text="question", options=list(options))
    )


def lang(text):
    return "en" if text.isascii() else "ja"


# 日付待ちのまま plan_day に回った発話（質問・相づち・雑談・感想・好み）
NAT_003 = [
    "How tall is Mount Chokai?",
    "I see",
    "Are the Kujukushima in Kisakata islands out at sea?",
    "So they're more like islands on land now?",
    "Oh that's interesting",
    "I wonder what the beech forest smells like",
    "Must feel different in spring and autumn",
    "Thanks, I can picture it now",
    "Any recommendations for nature spots in Tokyo?",
    "Okay, let's get back to Chokai",
    "I'd like to avoid crowds when taking photos",
    "Yeah",
    "Photography's my thing too",
    "Moving water seems hard to photograph",
]
DETOURS_JA = [
    "鳥海山の高さは？",
    "鳥海山は何メートル？",
    "なるほど",
    "へえ、そうなんだ",
    "ありがとう",
    "今日は寒いね",
    "九十九島は海に浮かぶ島なの？",
    "ブナ林ってどんな匂いがするんだろう",
    "写真が趣味なんです",
    "明日の天気は？",
]


@pytest.mark.parametrize("text", [*NAT_003, *DETOURS_JA, "It's cold today"])
def test_date_card_detours_take_the_ordinary_path(text):
    shown = card("visit_date")
    snapshot = shown.model_dump()
    assert not pending_plan_allowed(shown, text, lang(text), TODAY, DATA)
    assert shown.model_dump() == snapshot  # 判定は状態を変えない


@pytest.mark.parametrize("key", ["start_time", "origin", "stay", "start_past", "experience", "rain"])
@pytest.mark.parametrize(
    "text",
    [
        "How tall is Mount Chokai?",
        "I see",
        "鳥海山の高さは？",
        "なるほど",
        "It's cold today",
        "I wonder what the beech forest smells like",
    ],
)
def test_other_cards_detours(key, text):
    assert not pending_plan_allowed(card(key), text, lang(text), TODAY, DATA)


def _script_answers():
    """既存の台本で、質問待ち（need_*）の直後に自由文（say）で答えている発話。"""
    out = []
    for case in CASES:
        prev = None
        for turn in case["turns"]:
            status = (turn.get("expect") or {}).get("plan.status")
            # 札をめくる依頼（plan_day を呼ばないと期待する手）は答えではない
            skips_plan = "plan_day" in ((turn.get("expect") or {}).get("tools_none") or [])
            if (
                isinstance(prev, str)
                and prev.startswith("need")
                and turn.get("say")
                and "PEND" not in case["id"]
                and not skips_plan
            ):
                key = {"need_date": "visit_date", "need_time": "start_time", "need_experience": "experience"}.get(
                    prev, "values"
                )
                out.append((case["id"], key, turn["say"]))
            prev = status
    return out


SCRIPT_ANSWERS = _script_answers()


def test_script_answers_found():
    assert len(SCRIPT_ANSWERS) >= 30


@pytest.mark.parametrize("case_id,key,text", SCRIPT_ANSWERS)
def test_script_free_answers_still_reach_plan_day(case_id, key, text):
    text = text.replace("{far_wd_en}", "Friday")
    options = [QuestionOption(label="元滝伏流水", action={"kind": "set_condition", "key": "focus", "value": "A"})]
    text = text.replace("{option.0}", "元滝伏流水")
    assert pending_plan_allowed(card(key, options), text, lang(text), TODAY, DATA), case_id


@pytest.mark.parametrize(
    "key,text",
    [
        ("visit_date", "明後日"),
        ("visit_date", "The day after tomorrow"),
        ("visit_date", "今度の日曜"),
        ("visit_date", "25日"),
        ("visit_date", "How about the day after tomorrow?"),
        ("visit_date", "明後日はどう？"),
        ("visit_date", "next Saturday"),
        ("start_time", "午後から"),
        ("start_time", "from noon"),
        ("start_time", "2 o'clock"),
        ("start_time", "2"),
        ("start_time", "何時からでもいい"),
        ("start_time", "any time is fine"),
        ("stay", "日の入りまで"),
        ("stay", "all day"),
        ("stay", "半日"),
        ("stay", "from 1 pm"),
        ("start_past", "今から"),
        ("start_past", "From now"),
        ("origin", "象潟駅"),
        ("origin", "道の駅鳥海から出発"),
        ("origin", "From Kisakata Station"),
        ("origin", "here:39.386,140.049"),
        ("origin", "酒田"),
        ("origin", "Sakata"),
        ("origin", "秋田市から"),
        ("origin", "現在地"),
        ("values", "人が多い所は苦手です"),
        ("values", "I don't like crowds"),
        ("values", "もっと歴史のある所がいい"),
        ("values", "滝が好き"),
        ("values", "とにかく休みたい"),
        ("values", "神社の由来を知りたい"),
        ("values", "どれでもいい"),
        ("experience", "おまかせで"),
        ("experience", "どれでもいい"),
        ("experience", "森子大物忌神社・滝沢口登拝道のフットパスがいいです"),
        ("experience", "I would like the Moriko Omonoimi Shrine and Takizawa Pilgrimage Footpath."),
        ("rain", "はい"),
        ("rain", "屋内で"),
        ("effort", "らくに"),
    ],
)
def test_free_answers(key, text):
    assert pending_answer(card(key), text, lang(text), TODAY, DATA)


@pytest.mark.parametrize(
    "key,text",
    [
        (
            "visit_date",
            "Can we plan a day trip the day after tomorrow from 9 am, two adults with a car, starting at Kisakata Station?",
        ),
        ("visit_date", "大人2人で車で行きます"),
        ("visit_date", "two adults with a car"),
        ("visit_date", "もう組んで"),
        ("visit_date", "14時からにして"),
        ("start_time", "明後日にしてもらえますか？"),
        ("origin", "大人3人です"),
    ],
)
def test_requests_and_condition_changes_reach_plan_day(key, text):
    assert pending_plan_allowed(card(key), text, lang(text), TODAY, DATA)


@pytest.mark.parametrize(
    "text,want",
    [
        ("鳥海山の高さは？", True),
        ("How tall is Mount Chokai?", True),
        ("I wonder what the beech forest smells like", True),
        ("Is it far?", True),
        ("どこでもいい", False),
        ("何時からでもいい", False),
        ("なんでもいい", False),
        ("I love moss", False),
        ("明後日", False),
        ("Thanks, I can picture it now", False),
    ],
)
def test_question(text, want):
    assert question(text) is want


@pytest.mark.parametrize(
    "text",
    [
        "旅行が好き",
        "写真が趣味",
        "苔が好き",
        "I love traveling and walking around places I don't know",
        "I like photography",
        "I love moss",
        "Photography's my thing too",
        "去年行ってきた",
        "It's cold today",
        "昨日は雨だった",
        "こんにちは",
        "How tall is Mount Chokai?",
    ],
)
def test_no_initial_plan_for_preferences(text):
    assert not plan_intent(text, TODAY)


@pytest.mark.parametrize(
    "text",
    [
        "明日行ける？",
        "Plan a day trip tomorrow",
        "日帰りで滝を見たい",
        "おすすめは？",
        "どこに行こうかな",
        "何をしようか迷ってる",
        "I want to visit Chokai",
        "Tomorrow from 9",
    ],
)
def test_initial_plan_requests(text):
    assert plan_intent(text, TODAY)


def test_existing_initial_plan_scripts():
    """既存の台本で初手に plan_day（プランか聞き返し）を期待する言い回しを落とさない。"""
    checked = 0
    for case in CASES:
        turn = case["turns"][0]
        if turn.get("say") and str(turn.get("expect", {}).get("plan.status")) in (
            "ok",
            "need_date",
            "need_time",
            "need_experience",
            "need_question",
            "no_plan",
            "day_over",
        ):
            assert plan_intent(turn["say"], TODAY), case["id"]
            checked += 1
    assert checked >= 40


def test_repeated_question_only_after_a_different_bubble():
    from app.usecases.dialogue.reply_guards import omit_repeated_pending_question

    shown = card("visit_date")
    shown.question = None
    shown.notes = ["Let's carry on. Please tell me the date you want to go."]
    text = shown.notes[0]
    again = omit_repeated_pending_question(text, shown, text, "en")
    assert "date" not in again and again and "carry on" not in again
    # 直前がふつうの答え（問いでない）なら問いを繰り返す
    assert omit_repeated_pending_question(text, shown, "The mountain is 2,236 m tall.", "en") == text
    # 受け答えに中身があれば、それだけ残す
    shown.notes = ["Waterfalls sounds good. Please tell me the date you want to go."]
    assert omit_repeated_pending_question(shown.notes[0], shown, text, "en") == "Waterfalls sounds good."
    # 「急がなくて大丈夫」も直前と同じなら繰り返さない
    still = omit_repeated_pending_question(
        text, card("visit_date").model_copy(update={"question": None, "notes": [text]}), text, "ja"
    )
    assert still and "date" not in still


@pytest.mark.parametrize(
    "text,want",
    [
        ("今日は寒いね", "feeling"),
        ("寒いですね", "feeling"),
        ("It's cold today", "feeling"),
        ("今日は雨だね", "feeling"),
        ("雨", None),
        ("寒いけど滝は見られる？", None),
        ("今日は寒いので屋内がいい", None),
        ("yeah", "ack"),
    ],
)
def test_weather_small_talk(text, want):
    from app.usecases.dialogue.small_talk_reply import small_talk_kind

    assert small_talk_kind(text, lang(text)) == want


async def _graph_tools(text, shown):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn.agent_graph import build_graph
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.tools import TOOLS
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"content": "A response."}])
    turn = PlanTurn(plan_payload=shown, user_text=text, lang=lang(text))
    graph = build_graph(
        model, settings=Settings(), tools=[t for t in TOOLS if t.name in ("scope_note", "search_knowledge", "plan_day")]
    )
    await graph.ainvoke({"messages": [HumanMessage(content=text)]}, {"configurable": {"plan_turn": turn}})
    return model, turn


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "How tall is Mount Chokai?",
        "I wonder what the beech forest smells like",
        "Are the Kujukushima in Kisakata islands out at sea?",
        "鳥海山の高さは？",
    ],
)
async def test_graph_need_date_detour_keeps_card(text):
    shown = card("visit_date")
    model, turn = await _graph_tools(text, shown)
    names = [t["function"]["name"] for t in model.seen_tools[0]]
    assert "plan_day" not in names and "search_knowledge" in names
    assert model.seen_tool_choice[0] == "required"  # 最初のツールの強制は残す（検索か scope_note）
    assert turn.plan_payload is shown and not turn.payloads


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["明後日", "The day after tomorrow", "Can we plan a day trip the day after tomorrow from 9 am?"]
)
async def test_graph_need_date_answer_forces_plan_day(text):
    model, _ = await _graph_tools(text, card("visit_date"))
    assert model.seen_tool_choice[0] in ({"type": "function", "function": {"name": "plan_day"}}, "required")
    assert "plan_day" in [t["function"]["name"] for t in model.seen_tools[0]]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,offered",
    [
        ("I love traveling and walking around places I don't know", False),
        ("写真が趣味です", False),
        ("明後日、日帰りで滝を見たい", True),
    ],
)
async def test_graph_without_plan_offers_plan_day_only_for_plan_talk(text, offered):
    model, _ = await _graph_tools(text, None)
    names = [t["function"]["name"] for t in model.seen_tools[0]]
    assert ("plan_day" in names) is offered
    assert model.seen_tool_choice[0] is not None
