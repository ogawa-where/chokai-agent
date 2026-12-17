"""「現在のプラン」の要約は保存済み snapshot の payload から作る（設計書 §4.3、最終レビュー #1・#2）。

prepare_turn → 本物の stream_chat_turn（LLM はフェイク）を通して、LLM が受け取るシステムプロンプトを確かめる。
嗜好だけの利用者（オンボーディング後・2つ目以降の会話）には表示中のプランが無いので、ブロックを足さない。
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timezone

import pytest

from app.catalog.activity_store import get_planning_data
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanPayload
from app.usecases import accounts, conversations, plan_edit_tool, turn_prep, user_preferences
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.dates import md_label
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import attach_dismissed, plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.chat_fakes import ANSWER, SEARCH_STEP, ScriptedChatModel, only, store
from tests.planning_fakes import NOW, fair, state
from tests.test_chat_plan import MSG, PLAN_STEP

DAY = date(2026, 10, 18)
SHOWN_DAY = date(2026, 10, 24)  # 保存した payload の日付（state から組み直すと 10月18日 になる）
SHOWN_TITLE = "保存済みカードだけにある体験"
T0 = datetime(2026, 10, 17, 1, 0, tzinfo=UTC)


@pytest.fixture
def repos():
    return MemoryRepos()


@pytest.fixture
def weather_calls(monkeypatch):
    """気象の取得を数える（構造化ブロックの候補判定用に一度だけ取得することを見る）。"""
    calls: list[int] = []

    async def fake_fetch(*args, **kwargs):
        calls.append(1)
        return fair(DAY)

    monkeypatch.setattr(plan_edit_tool, "fetch_weather_context", fake_fetch)
    return calls


async def _prefs_only_user(repos):
    user, _ = await accounts.register(repos, "はるか", "ja", T0)
    await user_preferences.set_onboarding_interests(repos, user.id, ["water", "onsen"])
    return user


def _shown_payload(interests: dict) -> PlanPayload:
    """参加者が見たカード：日付と体験名を、今の組み直しでは出ないものにした payload（嗜好は引き継ぐ）。"""
    data = get_planning_data()
    st = state(DAY)
    st.interests = interests
    p = attach_dismissed(plan(st, NOW, fair(DAY), data=data), data)
    p.date = SHOWN_DAY
    slot = next(s for s in p.slots if s.activity_id)
    slot.title = SHOWN_TITLE
    return p


async def _system_prompt(prep, llm, store, plan_turn) -> str:
    [e async for e in stream_chat_turn(prep.messages, llm=llm, store=store, plan_state=prep.plan_state,
                                       plan_payload=prep.plan_payload, plan_turn=plan_turn)]
    return llm.seen_messages[0][0].content


@pytest.mark.asyncio
async def test_prefs_only_new_conversation_has_no_current_plan_block(repos, store, weather_calls):
    user = await _prefs_only_user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, "丸池様はなぜ青いの？", T0)
    # 嗜好は state に載せたまま（無いと最初の plan_day が PlanState() から組み、嗜好を空で上書きする）
    assert prep.plan_state is not None and prep.plan_state.interests
    assert "water" in prep.plan_state.interests
    assert prep.plan_payload is None
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    system = await _system_prompt(prep, llm, store, PlanTurn(now=NOW))
    assert "## 現在のプラン" not in system
    assert "表示中のプランの場所" not in system
    assert weather_calls == []  # プランのターンでなければ気象を取りに行かない


@pytest.mark.asyncio
async def test_placeless_question_without_a_snapshot_gets_no_plan_places(repos, store, weather_calls):
    user = await _prefs_only_user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, "トイレはありますか？", T0)
    llm = ScriptedChatModel(script=[{"content": "手元の資料では確認できませんでした。"}])
    system = await _system_prompt(prep, llm, store, PlanTurn(now=NOW))
    assert "## 現在のプラン" not in system and "表示中のプランの場所" not in system
    assert weather_calls == []


@pytest.mark.asyncio
async def test_block_comes_from_the_saved_snapshot_payload(repos, store, weather_calls):
    user = await _prefs_only_user(repos)
    first = await turn_prep.prepare_turn(repos, user, None, "10月18日に", T0)
    shown = _shown_payload(first.plan_state.interests)
    await turn_prep.record_plan(repos, first, shown, trigger="plan")
    prep = await turn_prep.prepare_turn(repos, user, first.conversation.id, "午後のやつの駐車場は？", T0)
    assert prep.plan_payload is not None and prep.plan_payload.date == SHOWN_DAY
    assert "water" in prep.plan_state.interests
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    system = await _system_prompt(prep, llm, store, PlanTurn(now=NOW))
    block = system[system.index("## 表示中のプラン（edit_plan）"): ]
    assert SHOWN_DAY.isoformat() in block and SHOWN_TITLE in block
    assert DAY.isoformat() not in block  # 天気・時刻で組み直した要約ではない
    assert weather_calls == [1]


@pytest.mark.asyncio
async def test_first_plan_of_a_prefs_only_conversation_has_no_change_notes(repos, store):
    user = await _prefs_only_user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, MSG, T0)
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。"}])
    events = [e async for e in stream_chat_turn(prep.messages, llm=llm, store=store, plan_state=prep.plan_state,
                                                plan_payload=prep.plan_payload,
                                                plan_turn=PlanTurn(now=NOW, weather=fair(DAY)))]
    (p,) = only(events, "plan")
    assert p["status"] == "ok"
    assert not p["change_note"] or "にしました" not in p["change_note"]
    # 嗜好を土台に組んだ（split_state で嗜好を空に上書きしない）
    assert "water" in p["plan_state"]["interests"] and "faith_history" in p["plan_state"]["interests"]


@pytest.mark.asyncio
async def test_plan_on_a_displayed_plan_shows_the_change_note(repos, store):
    """表示中のプランがあれば「◯◯にしました」を出す（first は「表示中のプランが無い」）。"""
    user = await _prefs_only_user(repos)
    first = await turn_prep.prepare_turn(repos, user, None, "10月18日に", T0)
    data = get_planning_data()
    await turn_prep.record_plan(repos, first, attach_dismissed(plan(state(DAY), NOW, fair(DAY), data=data), data),
                                    trigger="chat")
    prep = await turn_prep.prepare_turn(repos, user, first.conversation.id, "もっと楽にして", T0)
    step = {"tool_calls": [{"name": "plan_day", "id": "c1", "args": {
        "effort": {"value": "easy", "evidence": "もっと楽に"}}}]}
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = [e async for e in stream_chat_turn(prep.messages, llm=llm, store=store, plan_state=prep.plan_state,
                                                plan_payload=prep.plan_payload,
                                                plan_turn=PlanTurn(now=NOW, weather=fair(DAY)))]
    (p,) = only(events, "plan")
    assert p["change_note"] and "にしました" in p["change_note"]


@pytest.mark.asyncio
async def test_change_line_compares_with_the_saved_payload():
    """変化の1行は保存済み payload（参加者が見たカード）と比べる（§4.3）。組み直した計画とは比べない。"""
    data = get_planning_data()
    st = state(DAY)
    shown = attach_dismissed(plan(st, NOW, fair(DAY), data=data), data)
    slot = next(s for s in shown.slots if s.activity_id)
    slot.title = SHOWN_TITLE  # 画面のカードにだけある体験（組み直すと出ない）
    turn = PlanTurn(plan_state=st, plan_payload=shown, user_text="もう一度組んで", now=NOW, weather=fair(DAY))
    p = await run_plan_day(PlanDayArgs(), turn)
    assert p.change_note and "替えました" in p.change_note  # 組み直しと比べると「変わりませんでした」になる


def test_current_date_uses_jst_and_keeps_fixed_prompt():
    from app.usecases.chat_turn.prompt_blocks import current_date_block
    from app.usecases.prompts.system import SYSTEM_PROMPT, build_system_prompt
    turn = PlanTurn(now=datetime(2026, 11, 7, 15, tzinfo=UTC))
    assert current_date_block(turn) == '今日は2026年11月8日（日）（日本時間）'
    assert build_system_prompt() == SYSTEM_PROMPT
    assert '今日は2026年' not in SYSTEM_PROMPT


def test_system_prompt_says_a_turn_without_edit_plan_does_not_change_the_plan():
    """直しでない発話（「温泉はいらないかな？」）に、LLM が「温泉を外します」と答えない（実機 2026-12-17）。"""
    from app.usecases.prompts.system import SYSTEM_PROMPT
    assert '`edit_plan` なしのターンは、プランを変えていない' in SYSTEM_PROMPT
    assert '「〜いらないかな？」は相談' in SYSTEM_PROMPT
