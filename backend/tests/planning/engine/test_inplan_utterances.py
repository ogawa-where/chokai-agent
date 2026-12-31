"""実 LLM 探索で見つかった発話。保存した表示プランで再現し、生成はモック。"""

import json
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.answers.consultation_answers import rain_plan_answer, shown_plan_answer
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.support.chat_fakes import ScriptedChatModel, store
from tests.support.edit_engine_inputs import turn_in_text_language as turn


@pytest.fixture
def shown():
    return PlanPayload.model_validate_json((Path(__file__).parents[2] / "fixtures/inplan_utterances.json").read_text())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,expected",
    [
        ("※ 冬期閉鎖のため、鉾立・大平（5合目）方面の体験は入れていませんについて詳しく教えて", "冬期通行止め"),
        ("入れていない体験は何があるの？", "："),
        ("ちょっと詰め込みすぎかな", "減らしてゆったり"),
        ("疲れそう", "減らしてゆったり"),
        ("温泉いいね", "ゆっくりできますね"),
        ("サケ見たかったんだよね", "10:45"),
        ("最後の場所まで何分？", "同じ場所の続きで、車の移動はありません。出発から帰着までの車の移動は合計約105分"),
        ("移動はどれくらい？", "合計約105分"),
        ("雨だとどうなる？", "雨の影響"),
        ("もし温泉を入れたら何時に帰れる？", "眺海の湯を足すと、帰着は 17:35 ごろです。"),
    ],
)
async def test_shown_utterance(shown, text, expected):
    t = turn(shown, text)
    before = shown.model_dump()
    model = ScriptedChatModel(script=[{"content": "不使用"}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=t, settings=Settings(intent_llm_enabled=False), llm=model
        )
    ]
    answer = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert expected in answer
    assert shown.model_dump() == before
    assert not model.seen_messages
    plans = [e for e in events if e["event"] == "plan"]
    if text in ("疲れそう", "ちょっと詰め込みすぎかな"):
        assert plans[0]["data"]["slots"] == before["slots"]
        assert plans[0]["data"]["question"]["options"][0]["action"]["kind"] == "edit"
    else:
        assert not plans


def test_remove_onsen_explains_lunch(shown):
    t = turn(shown, "温泉は入れなくていいよ")
    p = run_plan_edit(ops_from_text(t.user_text, t), t)
    assert not any(s.activity_id == "ACT-1001" for s in p.slots)
    assert (
        "食事だけ" not in p.change_note
    )  # 遊楽里は温泉と個室休憩つきの日帰りプラン（昼食先データの文）。食事だけと言い切らない
    assert "お昼は鳥海温泉 遊楽里（日帰りプラン）のままです" in p.change_note


def test_fixed_replace(shown):
    t = turn(shown, "丸池様を元滝に替えて")
    p = run_plan_edit(ops_from_text(t.user_text, t), t)
    assert p.slots == shown.slots
    assert p.change_note == "移動時間・営業時間・帰着時刻の条件に収まらないため、差し替えられません。"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["駐車場はある？", "トイレはある？", "歩く距離は？"])
async def test_facility_questions_keep_plan_and_use_source_instructions(shown, text, store):
    model = ScriptedChatModel(script=[{"content": "現地の案内も確認してください。"}])
    t = turn(shown, text)
    before = shown.model_dump()
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}],
            plan_turn=t,
            store=store,
            llm=model,
            settings=Settings(intent_llm_enabled=False, force_first_tool_call=False),
        )
    ]
    assert shown.model_dump() == before
    assert not any(e["event"] == "plan" for e in events)
    assert model.seen_messages
    prompt = model.seen_messages[0][0].content
    assert "対象施設名を照合" in prompt
    assert "内部の資料名・編名・模型行程名は回答本文に書かず" in prompt
    assert any(text in m.content for m in model.seen_messages[0] if getattr(m, "type", "") == "human")


def test_apon_is_not_suspended():
    a = get_planning_data().activities["ACT-1001"]
    assert a.status == "active" and a.valid_until is None
    root = Path(__file__).resolve().parents[4] / "chokai_knowledge"
    assert "6:00〜21:30" in (root / "08_体験アクティビティ総覧.md").read_text()
