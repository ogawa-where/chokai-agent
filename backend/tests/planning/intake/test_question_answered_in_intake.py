"""情報の質問には答え、保留中の問いを保つ"""

from datetime import datetime

import pytest
from langchain_core.messages import AIMessageChunk

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import origin_question
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.request_kind import wants_plan_first
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day
from tests.support.planning_fakes import fair

NOW = datetime(2026, 11, 6, 8, tzinfo=JST)
SETTINGS = Settings(question_writer=False, answer_check_enabled=False)


def turn_for(text, lang="ja"):
    state = PlanState(intake=True)
    shown = PlanPayload(
        status="need_question", plan_state=state, question=origin_question(state, get_planning_data(), lang)
    )
    return PlanTurn(plan_payload=shown, user_text=text, lang=lang, now=NOW, weather=fair(NOW.date()))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text,answer,prefix",
    [
        ("ja", "5号目のビジターセンターの天気は？", "天気の予報を確認しました。", "続けて、"),
        ("ja", "クマは出る？", "クマの出没情報を確認してください。", "続けて、"),
        ("ja", "自転車でも大丈夫ですか？", "道路の状況を確認してください。", "続けて、"),
        ("en", "What is the weather at the visitor center?", "Here is the weather forecast.", "Next, "),
    ],
)
async def test_question_answers_without_new_plan(lang, text, answer, prefix):
    turn = turn_for(text, lang)
    before = turn.plan_payload.model_dump()

    class Graph:
        async def astream_events(self, *args, **kwargs):
            # 事実の質問のあいだにモデルが plan_day を呼んでも、読み取り専用のままにする
            result = await run_plan_day(PlanDayArgs(), turn, SETTINGS)
            assert result is turn.plan_payload
            yield {
                "event": "on_chat_model_stream",
                "run_id": "answer",
                "data": {"chunk": AIMessageChunk(content=answer)},
            }
            yield {"event": "on_chat_model_end", "run_id": "answer", "data": {}}

    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], graph=Graph(), settings=SETTINGS, plan_turn=turn
        )
    ]
    replacement = [e["data"]["text"] for e in events if e["event"] == "answer_replace"][-1]
    assert answer in replacement
    assert replacement.endswith("\n" + prefix + turn.plan_payload.question.text)
    assert turn.plan_payload.model_dump() == before
    assert not turn.payloads  # plan イベントが無ければ、snapshot も asked/answered イベントも無い
    assert not any(e["event"] == "plan" for e in events)
    turn.user_text = "道の駅おおうち"
    turn.intake_question = False
    assert await answer_pending_intake(turn, SETTINGS) is not None


@pytest.mark.asyncio
async def test_origin_answer_keeps_existing_path():
    turn = turn_for("道の駅おおうち")
    payload = await answer_pending_intake(turn, SETTINGS)
    assert payload is not None
    assert payload.plan_state.origin is not None
    assert not turn.intake_question


@pytest.mark.asyncio
async def test_outside_refusal_has_priority():
    turn = turn_for("東京から出発できますか？")
    payload = await answer_pending_intake(turn, SETTINGS)
    assert payload is not None
    assert payload.question.key == "origin"
    assert not turn.intake_question


@pytest.mark.asyncio
async def test_stop_has_priority():
    turn = turn_for("やめて進めて。自転車でも大丈夫？")
    payload = await answer_pending_intake(turn, SETTINGS)
    assert payload is not None
    assert "agentq_stop_requested" in payload.plan_state.asked
    assert not turn.intake_question


@pytest.mark.asyncio
async def test_question_then_plan_starts_intake():
    text = "じゃあ明日のプランを組んで"
    assert wants_plan_first(text)
    turn = PlanTurn(user_text=text, now=NOW, weather=fair(NOW.date()), intake_questions=True)

    class Graph:
        async def astream_events(self, *args, **kwargs):
            await run_plan_day(PlanDayArgs(date_text="明日"), turn, SETTINGS)
            yield {"event": "on_chat_model_end", "run_id": "plan", "data": {}}

    messages = [
        {"role": "user", "content": "丸池様ってどんなところ？"},
        {"role": "assistant", "content": "湧水の池です。"},
        {"role": "user", "content": text},
    ]
    events = [e async for e in stream_chat_turn(messages, graph=Graph(), settings=SETTINGS, plan_turn=turn)]
    assert turn.latest is not None
    assert turn.latest.plan_state.intake
    assert turn.latest.status in ("need_question", "need_time", "need_date")
