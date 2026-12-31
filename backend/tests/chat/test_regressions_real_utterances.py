"""実発話を通す回帰テスト（LLM・ネットワークは使わない）。"""

from datetime import date, datetime

import pytest
from langchain_core.tools import tool

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import Interest, PlanPayload, PlanState, Slot, WeatherSummary
from app.usecases.answers.consultation_answers import rain_plan_answer
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.chat_turn.agent_graph import build_graph
from app.usecases.chat_turn.graph_state import initial_state
from app.usecases.geo.travel_estimate import known_route_answer
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.plan_readers import recognized_plan_request
from tests.support.chat_fakes import ANSWER, SEARCH_STEP, ScriptedChatModel


async def answer(text, turn=None, **kwargs):
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": text}],
            plan_turn=turn,
            settings=Settings(answer_check_enabled=False),
            **kwargs,
        )
    ]
    return "".join(e["data"]["text"] for e in events if e["event"] == "token"), events


@pytest.mark.asyncio
async def test_about_sources_without_llm():
    text, events = await answer("データはどこから来てるの？")
    assert all(word in text for word in ["自治体", "観光協会", "公開情報", "気象庁", "OpenStreetMap"])
    assert [e["event"] for e in events] == ["token", "done"]


@pytest.mark.asyncio
async def test_preference_empty_and_current_and_previous():
    text, _ = await answer("私の好みは覚えてる？")
    assert text == "この相談で選んだ好みは、次の案に生かします。"
    state = PlanState(values={"view": Interest(mean=2, n=1, status="confirmed")}, learned={"rain_outdoor": False})
    for turn in [PlanTurn(plan_state=state), PlanTurn(previous_plan={"plan_state": state.model_dump(mode="json")})]:
        text, _ = await answer("私の好みは覚えてる？", turn)
        assert "景色" in text and "屋内中心" in text and "覚えています" in text
    state.values["view"].avoid = True
    state.learned = {}
    text, _ = await answer("私の好みは覚えてる？", PlanTurn(plan_state=state))
    assert "景色" not in text


def shown_plan():
    data = get_planning_data()
    acts = [
        next(a for a in data.activities.values() if a.indoor_outdoor == "outdoor" and a.weather >= 2),
        next(a for a in data.activities.values() if a.indoor_outdoor == "indoor" and a.weather <= 1),
    ]
    return PlanPayload(
        status="ok",
        plan_state=PlanState(),
        date=date(2026, 11, 9),
        weather=WeatherSummary(available=True, text="くもり時々雨", pop=80),
        slots=[
            Slot(
                no=1,
                span=1,
                slot="morning",
                start="10:00",
                end="11:00",
                kind="activity",
                activity_id=a.id,
                title=a.name("ja"),
            )
            for a in acts
        ],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("reference", ["これ", "このプラン", "その日"])
async def test_shown_rain_uses_date_forecast_and_experience(reference):
    shown = shown_plan()
    text, events = await answer(f"{reference}って雨でも大丈夫？", PlanTurn(plan_payload=shown))
    assert all(word in text for word in ["11月9日", "80%", "屋外", "屋内", "雨でも楽しめる案に組み直せます"])
    assert not any(e["event"] == "plan" for e in events)
    assert rain_plan_answer("明日の天気は？", shown, get_planning_data()) is None
    shown.weather = WeatherSummary()
    assert "予報はまだ取得できていません" in rain_plan_answer("これ雨でも大丈夫？", shown, get_planning_data())


@pytest.mark.asyncio
async def test_solo_safety_is_search_not_plan():
    turn = PlanTurn(user_text="一人で行っても危なくない？", now=datetime(2026, 11, 8, tzinfo=JST))
    assert not recognized_plan_request(turn)

    class AsyncScriptedModel(ScriptedChatModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            return self._generate(messages, stop=stop, **kwargs)

    llm = AsyncScriptedModel(script=[SEARCH_STEP, {"content": ANSWER}])

    @tool("search_knowledge")
    async def search(queries: list[str]) -> str:
        """Search fixture."""
        return '{"hits": [], "no_hit": true}'

    from app.usecases.tools import plan_day

    graph = build_graph(llm, settings=Settings(), tools=[search, plan_day])
    # 同期ノードをスレッドで動かさず、実際の agent ノードでツール選択を検証する。
    agent = graph.builder.nodes["agent"].runnable.afunc
    result = await agent(
        initial_state([{"role": "user", "content": turn.user_text}]), {"configurable": {"plan_turn": turn}}
    )
    assert result["messages"][0].tool_calls[0]["name"] == "search_knowledge"
    assert not turn.payloads
    assert all(t["function"]["name"] != "plan_day" for t in llm.seen_tools[0])
    assert turn.current_state().conditions.party_size.status != "confirmed"


@pytest.mark.asyncio
async def test_family_asks_children_and_preserves_total():
    text, events = await answer("家族4人で", PlanTurn(now=datetime(2026, 11, 8, tzinfo=JST)))
    payload = next(e["data"] for e in events if e["event"] == "plan")
    assert payload["plan_state"]["conditions"]["party_size"]["value"] == 4
    assert payload["plan_state"]["conditions"]["youngest"]["status"] == "default"
    assert payload["question"]["key"] == "party"
    assert "大人4人" not in text
    options = payload["question"]["options"]
    assert any("子ども" in o["label"] for o in options)
    assert all(o["action"]["key"] != "party_size" for o in options)


@pytest.mark.asyncio
async def test_known_road_route_without_llm():
    text, _ = await answer("酒田駅から丸池様まで車で何分？")
    assert "約20分（道路の距離からの目安）" in text
    data = get_planning_data()
    assert known_route_answer("未知の場所から丸池様まで車で何分？", data) is None
    assert known_route_answer("酒田駅から丸池様まで徒歩で何分？", data) is None


def test_family_parser_does_not_confirm_adults():
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    st = PlanState(intake=True)
    result = apply_args(PlanDayArgs(), st, "家族4人で", date(2026, 11, 8), get_planning_data())
    assert result.state.conditions.party_size.value == 4
    assert result.state.conditions.youngest.status == "default"


def test_memory_current_dislike_overrides_previous_like():
    from app.usecases.answers.consultation_answers import preference_answer

    current = PlanState(values={"view": Interest(mean=-1, n=1, avoid=True, status="confirmed")})
    old = PlanState(values={"view": Interest(mean=2, n=1, status="confirmed")}, chosen_values=["view"])
    turn = PlanTurn(
        user_text="私の好みは覚えてる？", plan_state=current, previous_plan={"plan_state": old.model_dump(mode="json")}
    )
    assert "景色" not in preference_answer(turn, get_planning_data())


def test_indoor_rain_needs_no_rebuild_offer():
    shown = shown_plan()
    shown.slots = shown.slots[1:]
    assert "組み直せます" not in rain_plan_answer("このプラン雨でも大丈夫？", shown, get_planning_data())


def test_route_without_road_table_does_not_guess():
    import dataclasses

    data = dataclasses.replace(get_planning_data(), travel={})
    assert known_route_answer("酒田駅から丸池様まで車で何分？", data) is None
