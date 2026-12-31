"""保存行程と生成モックによる回帰テスト"""

from pathlib import Path

import pytest

from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.support.chat_fakes import ScriptedChatModel, store
from tests.support.edit_engine_inputs import turn_in_text_language as turn


@pytest.fixture
def shown():
    return PlanPayload.model_validate_json((Path(__file__).parents[2] / "fixtures/inplan_utterances.json").read_text())


async def reply(shown, text, model=None, store=None):
    model = model or ScriptedChatModel(script=[{"content": "不使用"}])
    before = shown.model_dump()
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}],
            plan_turn=turn(shown, text),
            llm=model,
            store=store,
            settings=Settings(
                intent_llm_enabled=False,
                force_first_tool_call=False,
                llm_timeout_s=0.1,
                answer_rewrite_timeout_s=0.1,
                question_writer_timeout_s=0.1,
            ),
        )
    ]
    assert shown.model_dump() == before
    assert not any(e["event"] == "plan" for e in events)
    answer = ""
    for e in events:
        if e["event"] == "token":
            answer += e["data"]["text"]
        elif e["event"] == "answer_replace":
            answer = e["data"]["text"]
    return answer


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["最後の場所まで何分？", "移動はどれくらい？"])
async def test_travel(shown, text):
    answer = await reply(shown, text)
    assert "合計約105分" in answer and "約0分" not in answer
    if "最後" in text:
        assert "遊楽里" in answer and "あぽん西浜" in answer and "車の移動はありません" in answer
    else:
        assert "約50分" in answer and "約5分" in answer


@pytest.mark.asyncio
async def test_hypothetical(shown):
    assert await reply(shown, "もし温泉を入れたら何時に帰れる？") == "眺海の湯を足すと、帰着は 17:35 ごろです。"


def test_explicit_replace(shown):
    t = turn(shown, "丸池様を元滝に替えて")
    result = run_plan_edit(ops_from_text(t.user_text, t), t)
    if result.edit_result["changed"]:
        assert "ACT-0214" not in [s.activity_id for s in result.slots]
        assert any("元滝" in s.title for s in result.slots)
        assert "ACT-0214" not in result.plan_state.pinned.values()
    else:
        assert result.change_note == "移動時間・営業時間・帰着時刻の条件に収まらないため、差し替えられません。"
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.turn_args import EditSpec
    from app.usecases.planning.run.edit_check import prepare

    state = prepare(
        EditSpec(op="replace", target="ACT-0214", with_id="ACT-0106"), shown.plan_state, shown, get_planning_data()
    )
    assert "ACT-0214" not in state.pinned.values()
    assert "ACT-0106" in state.day.include


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["駐車場は？", "トイレは？", "駐車場はある？", "トイレはある？"])
async def test_facilities(shown, store, text):
    model = ScriptedChatModel(script=[{"content": "各施設の設備を確認してください。"}])
    await reply(shown, text, model, store)
    context = "\n".join(str(m.content) for m in model.seen_messages[0])
    for slot in shown.slots:
        assert slot.title + "：営業中（資料の営業時間：" in context
    assert "06:00〜21:30" in context
    assert "各施設について資料に明記された設備だけを短く" in context


def test_explicit_replace_when_feasible(shown):
    shown.slots = shown.slots[:1]
    shown.plan_state.day.lunch_skip = True
    t = turn(shown, "丸池様を元滝に替えて")
    result = run_plan_edit(ops_from_text(t.user_text, t), t)
    assert result.edit_result["changed"]
    assert "ACT-0214" not in [s.activity_id for s in result.slots]
    assert any("元滝" in s.title for s in result.slots)
    assert "ACT-0214" not in result.plan_state.pinned.values()
    assert "ACT-0214" not in (result.plan_state.day.edit_protected or [])
