import pytest

from app.usecases.planning.core.out_of_area import PLACES, known_place, outside_origin


@pytest.mark.parametrize(
    "text,label",
    [
        ("秋田駅です。車で行きます", "秋田駅"),
        ("秋田市内", "秋田市"),
        ("Ａｋｉｔａ Station", "秋田駅"),
        ("アキタエキ", "秋田駅"),
        ("出発地を仙台にして", "仙台"),
    ],
)
def test_dictionary(text, label):
    assert known_place(text) == label


def test_bbox_and_local_names():
    assert len(PLACES) == 24
    assert all(not (38.80 <= lat <= 39.55 and 139.70 <= lon <= 140.40) for label, lat, lon, *_ in PLACES)
    assert known_place("秋田県立大学本荘キャンパス") is None
    assert outside_origin("未知試験駅", bare=True) == "未知試験駅"
    assert outside_origin("仙台に行きたい") is None


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_question_and_resolution(lang):
    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import PlanState
    from app.usecases.planning.core.origin import origin_question, resolve_place, stated_origin
    from app.usecases.planning.core.out_of_area import refusal

    data = get_planning_data()
    original = origin_question(PlanState(), data, lang)
    q = origin_question(PlanState(), data, lang, unknown="秋田駅です。車で行きます")
    assert q.text == refusal("秋田駅", lang)
    assert q.options == original.options
    assert resolve_place("秋田駅", data) is None
    assert stated_origin("秋田市内の象潟から出発", data) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,text",
    [("need_question", "秋田駅です。車で行きます"), ("ok", "出発地を秋田駅にして"), ("need_question", "仙台から出発")],
)
async def test_reject_without_changing_plan(status, text):
    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload, PlanState, Question
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from app.usecases.planning.write.answer_text import plan_answer_text

    shown = PlanPayload(
        status=status,
        plan_state=PlanState(),
        question=Question(key="origin" if status == "need_question" else "interest", text="?", options=[]),
    )
    before = shown.model_dump()
    turn = PlanTurn(plan_payload=shown, user_text=text)
    result = await run_plan_day(PlanDayArgs(), turn, Settings(question_writer=False))
    assert result.plan_state.origin is None
    assert shown.model_dump() == before
    assert result.change_note is None
    if status == "ok":
        assert result.slots == shown.slots
        assert result.plan_state == shown.plan_state
        assert "対応していません" in plan_answer_text(result)
    else:
        assert "対応していません" in result.question.text


@pytest.mark.asyncio
async def test_search_api():
    from types import SimpleNamespace

    from app.routers.route import get_places

    user = SimpleNamespace(lang="ja")
    assert await get_places(q="秋田駅", limit=10, user=user) == {"out_of_area": "秋田駅"}
    assert isinstance(await get_places(q="象潟", limit=10, user=user), list)
    assert await get_places(q="未知試験", limit=10, user=user) == []


def test_condition_reply_keeps_refusal():
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases.planning.core.out_of_area import refusal, rejected_plan
    from app.usecases.planning.write.condition_text import condition_reply_text

    shown = PlanPayload(status="ok", plan_state=PlanState())
    result = rejected_plan(shown, "秋田駅")
    assert condition_reply_text(result, shown) == refusal("秋田駅")
    assert result.change_note is None
