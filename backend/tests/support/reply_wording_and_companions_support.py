"""test_reply_wording_and_companions.py と、それを読む試験が共有する部品。"""

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.chat_fakes import ScriptedChatModel, collect
from tests.support.planning_fakes import fair
from tests.support.shown_plan_support import NOW, base_plan, turn_of
from tests.support.tools_support import FakeStore


async def _settled(lang="ja"):
    """天気の記録を今の天気に合わせた表示中のプラン（天気の更新の注記が出ない）。"""
    shown, weather = base_plan(lang)
    payload = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "", lang))
    payload.question = None
    payload.edit_result = None
    return payload, weather


async def _chat(text, lang="ja", args=None, shown=None, weather=None, prev="プランです。"):
    """plan_day を空の引数で呼ぶ LLM（頼みの読み取りはコードだけ）で 1 ターン流し、（本文, plan イベント）を返す。"""
    if shown is None:
        shown, weather = await _settled(lang)
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang=lang,
    )
    turn.prev_assistant = prev
    llm = ScriptedChatModel(
        script=[{"tool_calls": [{"name": "plan_day", "id": "p", "args": args or {}}]}, {"content": "はい。"}]
    )
    events = await collect(
        messages=[{"role": "assistant", "content": prev}, {"role": "user", "content": text}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=shown.model_copy(deep=True),
        plan_state=shown.plan_state,
    )
    reply = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    plan = next((e["data"] for e in events if e["event"] == "plan"), None)
    return reply, plan


async def _edit(text, lang="ja"):
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = base_plan(lang)
    turn = turn_of(shown, weather, text, lang)
    return shown, run_plan_edit(ops_from_text(text, turn), turn, None, user_text=text)


async def _no_plan_for_pets(st, action=None, **kw):
    from app.usecases.planning.run.engine import plan

    st = st.model_copy(deep=True)
    if action is not None and action.kind == "set_condition" and action.key == "pets":
        st.conditions.pets.value = True
        return PlanPayload(
            status="no_plan",
            plan_state=st,
            change_note="「ペット同伴」で組み直しました",
            notes=["組める体験が見つかりませんでした"],
        )
    return plan(st, NOW, fair(NOW.date()), action, data=get_planning_data(), lang=kw.get("lang", "ja"))
