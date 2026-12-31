"""reproduced mobile utterances, through offline readers and chat SSE."""

import time
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import DateChip, PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.apply.intake_answer import fully_read
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.origin import stated_origin
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day
from tests.support.planning_fakes import fair

DAY = date(2026, 10, 31)
NOW = datetime(2026, 10, 30, 8, tzinfo=JST)
DATA = get_planning_data()
SETTINGS = Settings(question_writer=False)


def card(key="values"):
    if key == "visit_date":
        return PlanPayload(
            status="need_date",
            plan_state=PlanState(intake=True, asked=["voi"]),
            date_chips=[DateChip(id="date:2026-10-31", label="10/31", date=DAY)],
        )
    state = PlanState(intake=True, asked=["voi"])
    if key != "values":
        state.asked += ["values", "experience"]
    return PlanPayload(
        status="need_date" if key == "visit_date" else "need_question",
        plan_state=state,
        date_chips=[DateChip(id="date:2026-10-31", label="10/31", date=DAY)],
        question=Question(
            key=key,
            text="問い？",
            options=[
                QuestionOption(label="おまかせ", skip=True, action=PlanAction(kind="skip_question", key="values"))
            ],
        ),
    )


@pytest.mark.parametrize(
    "text,start,end",
    [
        ("昼過ぎには帰りたい", None, 840),
        ("やっぱり1時までに帰りたい", None, 780),
        ("昼までに帰る", None, 720),
        ("14時までに戻る", None, 840),
        ("ひるから", 720, None),
        ("昼から", 720, None),
        ("10時くらいに着けば", 600, None),
        ("たぶん昼くらいに着く", 720, None),
        ("13時になりそう", 780, None),
        ("back by 2", None, 840),
        ("arrive around noon", 720, None),
        ("actually make it end at 3", None, 900),
        ("return by noon", None, 720),
    ],
)
def test_time_direction(text, start, end):
    assert parse_time_text(text, sun_times(DAY)) == (start, end)


@pytest.mark.parametrize(
    "text,size,youngest,senior",
    [
        ("大人2 子ども2。上が小2で下が4さい", 4, "preschool", False),
        ("2 adults and 2 kids, kids are 8 and 5", 4, "preschool", False),
        ("kids are 8 and 5", None, "preschool", False),
        ("父が78で母が75、私の3人です", 3, "none", True),
        ("my father is 78 and mother is 75, 3 people", 3, "none", True),
        ("ともだち3にん", 4, "none", False),
    ],
)
def test_party(text, size, youngest, senior):
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    c = result.state.conditions
    if size:
        assert c.party_size.value == size and c.party_size.status == "confirmed"
    else:
        assert c.party_size.status == "default"
    assert c.youngest.value == youngest
    if youngest != "none":
        assert c.youngest.status == "confirmed"
    assert c.has_75plus.value == senior


@pytest.mark.parametrize(
    "text,label",
    [
        ("遊佐から", "遊佐"),
        ("from Sakata", "Sakata"),
        ("にかほ市の自宅から", "にかほ市"),
        ("鳥海山荘ってとこ泊まってるからそっから", "鳥海山荘"),
        ("staying at Chokai Sanso", "Chokai Sanso"),
    ],
)
def test_origin_mapping_is_visible(text, label):
    origin = stated_origin(text, DATA, "en" if text.isascii() else "ja")
    assert origin and label.lower() in origin.label.lower()
    assert "（" in origin.label or "(" in origin.label
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    assert not any("日帰りのプランだけ" in hint for hint in result.hints)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "紅葉の写真とりたい",
        "滝も",
        "海",
        "温泉",
        "景色",
        "写真",
        "夕日",
        "山",
        "歩きたい",
        "のんびり",
        "動物",
        "子どもが楽しめる",
        "waterfalls",
        "sea",
        "hot springs",
        "scenery",
        "photos",
        "sunset",
        "mountains",
        "walking",
        "relax",
        "animals",
    ],
)
async def test_interest_advances(text):
    shown = card()
    turn = PlanTurn(
        plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang="en" if text.isascii() else "ja"
    )
    result = await run_plan_day(PlanDayArgs(), turn, SETTINGS)
    assert result.question is None or result.question.key != "values"
    assert result.question or result.status == "ok" or result.date_chips


@pytest.mark.asyncio
async def test_two_other_answers_delegate_values():
    shown = card()
    for text in ["明日", "車です"]:
        turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY))
        shown = await answer_pending_intake(turn, SETTINGS)
        assert shown
    assert not shown.question or shown.question.key != "values"
    assert "過ごし方はおまかせ" in (shown.question.text if shown.question else "".join(shown.notes))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,key",
    [
        ("何時に着くかわかんない", "stay"),
        ("お昼いらない", "values"),
        ("昼は弁当持ってく", "values"),
        ("ok and lunch somewhere kids like", "values"),
        ("actually make it end at 3", "values"),
        ("add a waterfall", "values"),
        ("swap the morning one for something shorter", "values"),
        ("ちがう、戻して", "values"),
        ("じゃあそれで", "values"),
        ("OK", "values"),
        ("start whenever", "visit_date"),
        ("いつでも", "visit_date"),
        ("any day", "visit_date"),
    ],
)
async def test_intake_edits_and_delegation_keep_flow(text, key):
    from app.usecases.chat_turn import stream_chat_turn

    shown = card(key)
    turn = PlanTurn(
        plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang="en" if text.isascii() else "ja"
    )
    events = [e async for e in stream_chat_turn([], plan_turn=turn, llm=object(), settings=SETTINGS)]
    result = turn.latest
    assert result and (result.question or result.date_chips or result.status == "ok")
    answer = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert not any(
        bad in answer
        for bad in ["remains unchanged", "行程はこのまま", "使えない", "unavailable", "I'll add a waterfall"]
    )
    if key == "visit_date":
        assert result.plan_state.conditions.visit_date.value == DAY
    if "end at 3" in text:
        assert result.plan_state.conditions.end_time.value == 900
    if "わかんない" in text:
        assert "未定" in answer


@pytest.mark.parametrize(
    "text",
    [
        "景色を見たい。車なし",
        "車です",
        "ふたり",
        "2人",
        "明日",
        "象潟から",
        "I have a car",
        "2 of us",
        "tomorrow",
        "from Sakata",
    ],
)
def test_readable(text):
    assert fully_read(text, NOW.date(), DATA, "en" if text.isascii() else "ja")


@pytest.mark.parametrize(
    "text",
    [
        "車です。なぜですか",
        "2人だけど三脚使える？",
        "明日、予約もして",
        "from Sakata, tell me about bears",
        "car and book me a hotel",
        "2 people and unicorns",
    ],
)
def test_unknown_or_question_falls_back(text):
    assert not fully_read(text, NOW.date(), DATA, "en" if text.isascii() else "ja")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "景色を見たい。車なし",
        "車です",
        "ふたり",
        "2人",
        "明日",
        "象潟から",
        "I have a car",
        "2 of us",
        "tomorrow",
        "from Sakata",
    ],
)
async def test_fast_chat_never_calls_main_model(text):
    from app.usecases.chat_turn import stream_chat_turn

    turn = PlanTurn(
        plan_payload=card(), user_text=text, now=NOW, weather=fair(DAY), lang="en" if text.isascii() else "ja"
    )
    start = time.perf_counter()
    events = [e async for e in stream_chat_turn([], plan_turn=turn, llm=object(), settings=SETTINGS)]
    assert turn.latest and events[-1]["data"]["tool_calls"] == 0
    assert time.perf_counter() - start < 2
