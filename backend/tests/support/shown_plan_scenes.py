"""本物の会話で出たプランを表示中のプランにして、そこへ発話・操作・経路を通す場面の組み立て。"""

import json
from datetime import date, datetime
from pathlib import Path

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.chat_fakes import ScriptedChatModel, collect
from tests.support.planning_fakes import fair
from tests.support.search_store_fakes import FakeStore

NOW = datetime(2026, 12, 18, 10, tzinfo=JST)
DAY = date(2026, 12, 26)
RAW = json.loads((Path(__file__).parents[1] / "fixtures" / "shown_plan_base.json").read_text())


def base_plan(lang="ja") -> tuple[PlanPayload, object]:
    """丸池様 9:05 → 旧青山本邸 10:10 → 昼=遊楽里 11:30 → あぽん西浜 12:50（日没 16:24）。"""
    shown = PlanPayload.model_validate(RAW)
    shown.question = None
    return shown, fair(DAY, now=NOW)


def turn_of(shown, weather, text, lang="ja"):
    return PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang=lang,
    )


async def chat_plan(text, shown=None, weather=None, lang="ja"):
    """LLM が何も読み取らなかったときの plan_day（実際の通しでも、頼みの読み取りは文からの規則が先に働く）。"""
    if shown is None:
        shown, weather = base_plan(lang)
    return await run_plan_day(PlanDayArgs(), turn_of(shown, weather, text, lang))


async def route_after(shown, weather, text, prev):
    turn = turn_of(shown, weather, text)
    turn.prev_assistant = prev
    ctx = TurnContext(
        messages=[{"role": "assistant", "content": prev}, {"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    events = [e async for e in route_turn(ctx)]
    return (events if ctx.answered else None), turn


async def _world(monkeypatch, actions, lang="ja", seed=None, empty=None):
    """12/26 の遊佐のプランを最初の案として保存してから、操作を順に /plan で適用する（LLM なし）"""
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action
    from app.usecases.records.snapshot_store import save_snapshot

    shown0, weather = base_plan(lang)
    if seed is not None:
        shown0, weather = seed, fair(seed.date, now=NOW)

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=get_planning_data(), lang=kw.get("lang", "ja"))

    async def fetch(settings=None):
        return weather

    monkeypatch.setattr(plan_action, "build_plan", empty or build)
    monkeypatch.setattr("app.clients.jma_client.fetch_weather_context", fetch)
    repos = MemoryRepos()
    user = await repos.create_user("f12", "Owner", lang)
    conv = await repos.create_conversation(user.id, "Trip")
    s = Settings(intake_questions=False)
    await save_snapshot(repos, user.id, conv.id, shown0.model_copy(deep=True), "plan", None, None)
    shown = []
    for action in actions:
        shown.append(await plan_action.apply_plan_action(repos, user, conv.id, action, now=NOW, settings=s, lang=lang))
    return repos, user, conv, s, shown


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
