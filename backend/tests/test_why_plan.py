import pytest
from langchain_core.messages import HumanMessage

from app.schemas.plan import PlanPayload
from app.usecases.planning.write.why_plan import why_plan_answer


def shown(en=False):
    return PlanPayload.model_validate(
        dict(
            status="ok",
            plan_state=dict(
                chosen_values=["learn"],
                conditions=dict(party_size=dict(value=3), start_time=dict(value=540), end_time=dict(value=1020)),
            ),
            slots=[
                dict(
                    slot="morning",
                    no=1,
                    span=1,
                    start="09:00",
                    end="10:00",
                    kind="activity",
                    title="Salmon viewing" if en else "サケの遡上・採捕見学",
                    activity_id="salmon",
                    value_tags=dict(learn=2),
                    experience="Watch salmon." if en else "サケを見学します。",
                    reason=dict(
                        code="season", text="At its seasonal peak." if en else "今が見ごろなので（サケの遡上）"
                    ),
                ),
                dict(
                    slot="afternoon",
                    no=2,
                    span=1,
                    start="13:00",
                    end="14:00",
                    kind="activity",
                    title="旧青山本邸の見学",
                    activity_id="house",
                ),
            ],
            decisions=[dict(key="placed", text="昼食は12:00に置きました。")],
        )
    )


@pytest.mark.parametrize(
    "q",
    [
        "なぜこのプラン？",
        "なんでこのプランなんですか？",
        "どうしてこの順番？",
        "このプランの理由は？",
        "why this plan",
        "Why this order?",
    ],
)
def test_detect_and_ground(q):
    answer = why_plan_answer(q, shown())
    assert "知ること" in answer and "3人" in answer and "09:00〜17:00" in answer
    assert "見ごろ" in answer and "昼食は12:00" in answer
    assert "選んだ「知ること」" in answer
    assert len(answer.splitlines()) <= 5
    for invented in ["無料", "解説付き", "近い順", "屋内", "変えたいところ", "最新情報"]:
        assert invented not in answer


@pytest.mark.parametrize(
    "q",
    [
        "天気は？",
        "なんで旧青山本邸は無料なの？",
        "旧青山本邸について教えて",
        "なんで雨なの？",
        "why is Salmon viewing free?",
    ],
)
def test_does_not_take_normal_questions(q):
    assert why_plan_answer(q, shown()) is None


def test_specific_and_missing_facts():
    answer = why_plan_answer("なんで旧青山本邸が入ってるの？", shown())
    assert "旧青山本邸" in answer and "選定理由の記録がありません" in answer
    assert "サケ" not in answer and "知ること" not in answer
    answer = why_plan_answer("なぜサケの遡上・採捕見学を選んだの？", shown())
    assert "サケを見学します" in answer and "旧青山本邸" not in answer


def test_no_values_or_plan_and_order_without_evidence():
    p = shown()
    p.plan_state.chosen_values = []
    p.decisions = []
    answer = why_plan_answer("どうしてこの順番？", p)
    assert "大事にしたい" not in answer and "知ること" not in answer
    assert (
        answer.startswith("時間帯の順に並べています") and "順番にした理由は記録されていません" not in answer
    )  # 並びそのもの（時間帯の順）を答える
    p.status = "need_date"
    assert why_plan_answer("なんでこのプラン？", p) is None


def test_english():
    p = shown(True)
    p.decisions = []
    answer = why_plan_answer("why this plan", p, "en")
    assert "learning" in answer and "3 people" in answer and "seasonal peak" in answer
    assert "No selection reason" in answer
    assert "Watch salmon." in why_plan_answer("Why was Salmon viewing included?", p, "en")


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,q", [("ja", "なんでこのプランなんですか？"), ("en", "why this plan")])
async def test_chat_without_llm_or_snapshot(lang, q):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.tools import PlanTurn

    p = shown(lang == "en")
    turn = PlanTurn(plan_payload=p, lang=lang)
    events = [e async for e in stream_chat_turn([HumanMessage(content=q)], plan_turn=turn, settings=Settings())]
    assert [e["event"] for e in events] == ["token", "done"]
    assert events[0]["data"]["text"] == why_plan_answer(q, p, lang)
    assert events[-1]["data"]["tool_calls"] == 0
    assert turn.latest is None
