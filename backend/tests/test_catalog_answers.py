from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.usecases.answers.catalog_answers import available, catalog_answer
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn


def turn(text):
    return PlanTurn(user_text=text, now=datetime(2026, 11, 8, 12, tzinfo=JST))


def test_rain_catalog_is_grounded_seasonal_and_deterministic():
    data = get_planning_data()
    t = turn("雨の日に行けるところは？")
    answer = catalog_answer(t, data)
    assert answer == catalog_answer(t, data)
    rows = [r for r in answer.splitlines() if r.startswith("・")]
    assert 3 <= len(rows) <= 5
    for row in rows:
        a = next(a for a in data.activities.values() if a.title in row)
        assert a.indoor_outdoor == "indoor" and a.weather <= 1
        assert available(a, t.now.date())
    assert catalog_answer(turn("雨の日のプランを組んで"), data) is None
    assert catalog_answer(turn("週末は雨？"), data) is None
    assert catalog_answer(turn("東京で雨の日に行けるところは？"), data) is None


def test_lunch_and_local_food_use_actual_spots():
    data = get_planning_data()
    answer = catalog_answer(turn("お昼はどこで食べる？"), data)
    assert 3 <= sum(r.startswith("・") for r in answer.splitlines()) <= 4
    assert "ねむの丘" in answer
    assert "稲倉山荘" not in answer
    assert "8人分" in answer  # 申込が必要な体験の制約を落とさない
    answer = catalog_answer(turn("ご当地グルメは何？"), data)
    rows = [r for r in answer.splitlines() if r.startswith("・")]
    assert 3 <= len(rows) <= 4
    seasonal = [f for f in data.seasonal_foods if 11 in f["months"]]
    assert all(any(f["name"]["ja"] in row for f in seasonal) for row in rows)
    assert "庄内柿" in answer and "旬カレンダー" in answer
    assert "8人分" not in answer
    answer = catalog_answer(turn("遊佐でお昼はどこ？"), data)
    assert "ねむの丘" not in answer
    from types import SimpleNamespace

    t = turn("お昼はどこで食べる？")
    t.plan_payload = SimpleNamespace(
        plan_state=t.current_state(),
        date=t.now.date(),
        slots=[SimpleNamespace(lunch=SimpleNamespace(spot_id="LUNCH-0005"))],
    )
    answer = catalog_answer(t, data)
    assert "遊楽里" in next(r for r in answer.splitlines() if r.startswith("・"))
    assert "今のプランのお昼" in answer


def test_values_ack_is_not_added_twice(monkeypatch):
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases import chat_turn
    from app.usecases.chat_turn import plan_narration

    st = PlanState(intake=True)
    st.chosen_values = ["rest"]
    payload = PlanPayload(status="ok", plan_state=st)
    ack = "のんびりを大事にしますね。"
    monkeypatch.setattr(plan_narration, "plan_answer_text", lambda *a, **kw: ack + "明日のプランです。")
    import app.usecases.planning.write.intake_cards as intake

    monkeypatch.setattr(intake, "values_ack", lambda *a, **kw: ack)
    result = plan_narration.raw_chat_plan_text(payload, turn("明日、ひとりでのんびりしたい"), None)
    assert result.count(ack) == 1


def test_children_question_gives_choices_not_intake():
    data = get_planning_data()
    answer = catalog_answer(turn("子ども連れでも楽しめる場所はある？"), data)
    assert 3 <= sum(r.startswith("・") for r in answer.splitlines()) <= 4
    assert "どんな時間" not in answer
    assert "1日のプランも組めます" in answer
    assert "酒造" not in answer
    assert catalog_answer(turn("子ども連れのプランを組んで"), data) is None


import pytest


@pytest.mark.asyncio
async def test_catalog_question_bypasses_intake_and_llm():
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn

    for text in ["雨の日に行けるところは？", "子ども連れでも楽しめる場所はある？"]:
        events = [
            e
            async for e in stream_chat_turn(
                messages=[{"role": "user", "content": text}], plan_turn=turn(text), settings=Settings()
            )
        ]
        assert [e["event"] for e in events] == ["token", "done"]
        assert "・" in events[0]["data"]["text"]
