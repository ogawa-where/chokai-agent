"""/chat の plan イベントとコードが書く説明文（21編 §7.1・§7.4・17編 §3.5）。LLM はフェイク、気象は固定。"""
from __future__ import annotations

from datetime import date

import pytest

from app.core.settings import Settings
from app.crud.activity_store import get_planning_data
from app.schemas.plan import PlanPayload
from app.usecases.plan_day import PlanTurn, plan_answer_text
from app.usecases.planning.engine import plan
from tests.planning_fakes import NOW, fair, state
from tests.test_chat_turn import ANSWER, SEARCH_STEP, ScriptedChatModel, collect, kinds, only, store  # noqa: F401

DAY = date(2026, 10, 18)
MSG = "10月18日に車なしで、神社やお寺が好き"
PLAN_STEP = {"tool_calls": [{"name": "plan_day", "id": "call_p", "args": {
    "date_text": "10月18日",
    "has_car": {"value": False, "evidence": "車なしで"},
    "interest_changes": [{"tag": "faith_history", "direction": "like", "strength": "strong",
                          "evidence": "神社やお寺が好き"}],
}}]}


def turn(**kw) -> PlanTurn:
    return PlanTurn(now=NOW, weather=fair(DAY), **kw)


def shown(st) -> PlanPayload:
    """画面に表示中のプラン（保存済み snapshot の payload に当たる。§4.3）。"""
    return plan(st, NOW, fair(DAY), data=get_planning_data())


@pytest.mark.asyncio
async def test_plan_event_comes_before_tool_end_and_tokens(store):
    t = turn()
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。よい1日を。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    k = kinds(events)
    assert k[:3] == ["tool_start", "plan", "tool_end"]
    assert k.index("plan") < k.index("token")
    assert k[-1] == "done"
    (start,) = only(events, "tool_start")
    assert start["tool"] == "plan_day" and start["label"] == "プランを組んでいます"
    (p,) = only(events, "plan")
    assert p["status"] == "ok" and p["date"] == "2026-10-18"
    assert p["plan_state"]["conditions"]["has_car"]["value"] is False
    (end,) = only(events, "tool_end")
    assert end["tool"] == "plan_day" and end["hit_count"] >= 1
    # 本文はコードが payload から書く（LLM の本文は使わない）。tool_end の直後に1回で流す
    tokens = only(events, "token")
    assert len(tokens) == 1 and k.index("token") == k.index("tool_end") + 1
    assert tokens[0]["text"] == plan_answer_text(t.latest, MSG)
    assert "よい1日を" not in tokens[0]["text"]
    # plan_day のあと LLM を呼ばない（最終の生成を省く）
    assert len(llm.seen_messages) == 1


@pytest.mark.asyncio
async def test_plan_only_turn_makes_no_final_llm_call(store):
    """プランだけのターンは、引数の取り出し（plan_day の呼び出し）の1回だけ LLM を呼ぶ。"""
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "呼ばれないはず"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    assert len(llm.seen_messages) == 1
    assert "呼ばれないはず" not in "".join(x["text"] for x in only(events, "token"))
    (done,) = only(events, "done")
    assert done["tool_calls"] == 1 and done["finish_reason"] == "stop"


@pytest.mark.asyncio
async def test_llm_text_after_plan_day_is_never_shown(store):
    """（実例）LLM が入れなかった理由を言い換えて誤った・確かめていない性質を足した → LLM の本文は使わない。"""
    t = turn()
    bad = "湯ノ台口からの日帰り登山は例年の営業期間が10月末〜11月上旬までです。いずれも屋内や屋根のある施設です。"
    second = {"tool_calls": [{"name": "scope_note", "args": {"reason": "x"}, "id": "c2"}]}
    llm = ScriptedChatModel(script=[PLAN_STEP, second, {"content": bad}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    text = "".join(x["text"] for x in only(events, "token"))
    assert text == plan_answer_text(t.latest, MSG)
    assert "11月上旬" not in text and "屋根" not in text


@pytest.mark.asyncio
async def test_need_date_turn(store):
    t = turn()
    step = {"tool_calls": [{"name": "plan_day", "id": "c1", "args": {
        "youngest": {"value": "elementary_low", "evidence": "子ども"}}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(messages=[{"role": "user", "content": "子どもと日帰りで行きたい"}],
                           llm=llm, store=store, plan_turn=t)
    (p,) = only(events, "plan")
    assert p["status"] == "need_date" and p["date_chips"]
    assert "行く日を教えてください" in "".join(x["text"] for x in only(events, "token"))
    assert len(llm.seen_messages) == 1


@pytest.mark.asyncio
async def test_plan_state_adds_the_current_plan_to_the_system_prompt(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(messages=[{"role": "user", "content": "午後のやつの駐車場は？"}], llm=llm, store=store,
                  plan_state=state(DAY), plan_payload=shown(state(DAY)), plan_turn=turn())
    system = llm.seen_messages[0][0].content
    assert "## 現在のプラン" in system and "10月18日（日）" in system
    assert "午後:" in system


@pytest.mark.asyncio
async def test_non_plan_turn_streams_as_before(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}], llm=llm, store=store)
    assert "plan" not in kinds(events)
    assert len(only(events, "token")) >= 2  # ためずに逐次流している
    assert "## 現在のプラン" not in llm.seen_messages[0][0].content


@pytest.mark.asyncio
async def test_follow_up_uses_the_incoming_state(store):
    st = state(DAY, has_car=False)
    step = {"tool_calls": [{"name": "plan_day", "id": "c1", "args": {
        "effort": {"value": "easy", "evidence": "もっと楽に"}}}]}
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = await collect(messages=[{"role": "user", "content": "もっと楽にして"}], llm=llm, store=store,
                           plan_state=st, plan_payload=shown(st), plan_turn=turn(), settings=Settings())
    (p,) = only(events, "plan")
    c = p["plan_state"]["conditions"]
    assert c["effort"]["value"] == "easy" and c["has_car"]["value"] is False
    assert p["date"] == "2026-10-18" and p["change_note"]


@pytest.mark.asyncio
async def test_preamble_before_plan_day_is_not_shown(store):
    """plan_day を呼んだ生成の前置き（本文）は流さない。本文はコードの説明文だけ。"""
    t = turn()
    pre = "遊佐で組みました。カードの注意をご確認ください。" * 3
    step = {"preamble": pre, **PLAN_STEP}
    llm = ScriptedChatModel(script=[step])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    # 猶予窓（48字）より長い前置きは流れてしまう → 説明文だけに差し替える
    (rep,) = only(events, "answer_replace")
    assert rep["text"] == plan_answer_text(t.latest, MSG) and rep["reasons"] == ["plan_updated"]
    assert kinds(events)[-2:] == ["answer_replace", "done"]


@pytest.mark.asyncio
async def test_first_call_offers_all_tools(store):
    llm = ScriptedChatModel(script=[PLAN_STEP])
    await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    first = {t["function"]["name"] for t in llm.seen_tools[0]}
    assert "scope_note" in first and "plan_day" in first
    assert len(llm.seen_tools) == 1


@pytest.mark.asyncio
async def test_scope_note_batched_with_plan_day_is_skipped(store):
    step = {"tool_calls": [*PLAN_STEP["tool_calls"], {"name": "scope_note", "args": {"reason": "x"}, "id": "c9"}]}
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day"]


@pytest.mark.asyncio
async def test_failed_plan_day_lets_the_llm_apologize(store, monkeypatch):
    """plan_day が失敗した（プランが無い）ときは今までどおり LLM が短く伝える。"""
    import app.usecases.tools as tools_mod

    async def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(tools_mod, "run_plan_day", boom)
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "プランを組めませんでした。もう一度お試しください。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    assert "plan" not in kinds(events)
    assert "".join(x["text"] for x in only(events, "token")).startswith("プランを組めませんでした")


@pytest.mark.asyncio
async def test_second_plan_day_in_the_same_turn_replaces_the_text(store):
    """同じターンで plan_day が2回走ったら（事実の検索のあとに組み直した）、最新のプランの説明に差し替える。"""
    msg = "10月18日に車なしで、神社やお寺が好き。駐車場はありますか？"
    second = {"tool_calls": [{"name": "plan_day", "id": "call_q", "args": {
        "has_car": {"value": True, "evidence": "車"}}}]}
    t = turn()
    llm = ScriptedChatModel(script=[PLAN_STEP, second, {"content": "駐車場はナレッジでは確認できませんでした。"}])
    events = await collect(messages=[{"role": "user", "content": msg}], llm=llm, store=store, plan_turn=t)
    k = kinds(events)
    assert k.count("plan") == 2 and k.count("token") >= 1
    final = only(events, "answer_replace")[-1]["text"] if "answer_replace" in k else \
        "".join(x["text"] for x in only(events, "token"))
    assert final.startswith(plan_answer_text(t.latest, msg))


# --- コードが書く説明文（payload → 文） ------------------------------------------


def _payload(st, weather, data):
    from app.usecases.planning.engine import plan

    return plan(st, NOW, weather, data=data)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


def test_text_ok_with_two_items_in_a_slot(data):
    p = _payload(state(DAY), fair(DAY), data)
    by_slot = {}
    for s in p.slots:
        if s.activity_id:
            by_slot.setdefault(s.slot, []).append(s)
    assert any(len(v) == 2 for v in by_slot.values())  # 前提: 2件の枠がある
    text = plan_answer_text(p, "今度の日曜に行きたい", data)
    assert text.startswith("10月18日（日）は、") and p.area.name in text
    for s in p.slots:
        if s.activity_id:
            assert f"「{s.title}」" in text
    assert text.endswith("注意はカードをご確認ください。")
    assert "入れていません" not in text  # 名指ししていない体験の理由は言わない
    assert "移動時間は含んでいません" not in text  # どのプランにも付く注記は繰り返さない


def test_text_reason_clauses_keep_the_payload_words(data):
    p = _payload(state(DAY), fair(DAY), data)
    text = plan_answer_text(p, "", data)
    for s in p.slots:
        if s.activity_id and s.reason and s.reason.code == "season":
            head, _, season = s.reason.text.partition("なので（")
            assert f"{head}（{season.rstrip('）')}）なので選びました" in text


def test_text_rain_mode(data):
    from tests.planning_fakes import rain

    p = _payload(state(DAY), rain(DAY), data)
    assert p.mode == "rain"
    text = plan_answer_text(p, "雨でも楽しめるところ", data)
    assert "雨の日版のプランを組みました" in text and "雨でも楽しめるので選びました" in text
    assert "屋根" not in text and "屋内" not in text


def test_text_empty_plan_with_pets_states_the_named_place_reason(data):
    st = state(DAY, pets=True)
    st.excluded_areas = [a for a in data.areas if a != "kisakata_nakajimadai"]
    p = _payload(st, fair(DAY), data)
    assert not any(s.activity_id for s in p.slots)
    msg = "今度の日曜、犬を連れて獅子ヶ鼻湿原に行きたい"
    text = plan_answer_text(p, msg, data)
    assert "見つかりませんでした" in text
    pet = next(e for e in p.excluded if e.reason.rule_id == "GATE-MOBILITY-3")
    assert f"「{pet.title}」" in text and pet.reason.text in text  # 理由はそのまま
    assert text.endswith("条件を変えるチップはカードをご確認ください。")


def test_text_uncombinable_preference_note(data):
    from app.usecases.planning.preferences import observe

    st = state(DAY)
    for tag in ("onsen", "snow", "faith_history"):
        observe(st, tag, 2, 1, status="confirmed")
    p = _payload(st, fair(DAY), data)
    note = next(n for n in p.notes if "一緒に組める体験がありませんでした" in n)
    assert note + "。" in plan_answer_text(p, "温泉と雪あそびと神社", data)


def test_text_explicit_excluded_mention_is_verbatim(data):
    p = _payload(state(DAY), fair(DAY), data)
    climb = [e for e in p.excluded if "登山" in e.title]
    assert climb
    text = plan_answer_text(p, "今度の日曜、鳥海山に登りたい", data)
    assert f"「{climb[0].title}」は入れていません。{climb[0].reason.text}" in text
    # 名前で名指しした体験（例年の期間の境目は10日：§19。10/18 の竜ヶ原湿原〈例年〜10/31〉は境目に入らない）
    e = next(x for x in p.excluded if "獅子ヶ鼻湿原 ジオガイド" in x.title)
    text = plan_answer_text(p, "獅子ヶ鼻湿原のジオガイド散策にも行きたい", data)
    assert f"「{e.title}」は入れていません。{e.reason.text}" in text


def test_text_need_date_and_day_over(data):
    from datetime import datetime

    from app.usecases.plan_day import DAY_OVER_TEXT, NEED_DATE_TEXT
    from app.usecases.planning.dates import JST
    from app.usecases.planning.engine import plan

    assert plan_answer_text(_payload(state(None), fair(DAY), data), "", data) == NEED_DATE_TEXT
    late = datetime(2026, 10, 11, 18, 30, tzinfo=JST)
    p = plan(state(late.date()), late, fair(late.date()), data=data)
    assert plan_answer_text(p, "", data) == DAY_OVER_TEXT


def test_text_change_note_comes_first(data):
    p = _payload(state(DAY), fair(DAY), data)
    p = PlanPayload.model_validate({**p.model_dump(), "change_note": "体力を「らく」にしました（午前を「X」に替えました）"})
    assert plan_answer_text(p, "", data).startswith("体力を「らく」にしました（午前を「X」に替えました）。10月18日")


def test_text_empty_island_plan_states_the_reasons(data):
    """（ライブ）「10月20日に飛島へ」で0件 → 飛島の体験を入れなかった理由の文をそのまま述べる。"""
    from datetime import date as Date

    day = Date(2026, 10, 20)
    st = state(day)
    st.excluded_areas = [a for a in data.areas if a != "tobishima"]
    p = _payload(st, fair(day), data)
    if any(s.activity_id for s in p.slots):
        pytest.skip("データの変更で飛島に組めるようになった")
    text = plan_answer_text(p, "10月20日に飛島へ日帰りで行きたい", data)
    named = [e for e in p.excluded if e.reason.text in text]
    assert named and all(f"「{e.title}" in text or f"「{e.title}」" in text or e.title in text for e in named)


# --- 出発時刻の聞き返し（need_time。設計書 2026-10-17 §5.2） ----------------------

TOMORROW = date(2026, 10, 12)  # NOW は 2026-10-11 10:00


def test_text_and_summary_need_time(data):
    import json

    from app.usecases.answer_check import fallback_text
    from app.usecases.plan_day import INSTRUCTION_NEED_TIME, plan_block_text, summarize_payload

    p = _payload(state(TOMORROW), fair(TOMORROW), data)
    assert p.status == "need_time"
    text = plan_answer_text(p, "", data)
    assert text == "何時ごろ出発しますか？（午後から／14時／15時）"
    assert "今から" not in text
    assert fallback_text(p) == text
    body = json.loads(summarize_payload(p))
    assert body["status"] == "need_time" and "slots" not in body
    assert body["time_chips"] == ["午後から", "14時", "15時"]
    assert body["instruction"] == INSTRUCTION_NEED_TIME
    assert "出発時刻" in plan_block_text(p, p.plan_state, data)


def test_text_need_time_today_lists_now(data):
    from datetime import datetime

    from app.usecases.planning.dates import JST
    from app.usecases.planning.engine import plan

    early = datetime(2026, 10, 11, 8, 0, tzinfo=JST)
    p = plan(state(early.date()), early, fair(early.date()), data=data)
    assert plan_answer_text(p, "", data) == "何時ごろ出発しますか？（今から／午後から／14時／15時）"


@pytest.mark.asyncio
async def test_need_time_turn_then_afternoon(store):
    """「明日、子どもと」→ 時刻を聞く → 「午後から」→ プラン。"""
    t = PlanTurn(now=NOW, weather=fair(TOMORROW))
    step = {"tool_calls": [{"name": "plan_day", "id": "c1", "args": {
        "date_text": "明日", "youngest": {"value": "elementary_low", "evidence": "子ども"}}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(messages=[{"role": "user", "content": "明日、子どもと"}],
                           llm=llm, store=store, plan_turn=t)
    (p,) = only(events, "plan")
    assert p["status"] == "need_time" and [c["id"] for c in p["time_chips"]] == ["time:780", "time:840", "time:900"]
    assert "何時ごろ出発しますか？" in "".join(x["text"] for x in only(events, "token"))
    assert p["plan_state"]["prompted_time"] is True

    t2 = PlanTurn(plan_state=t.latest.plan_state, plan_payload=t.latest, now=NOW, weather=fair(TOMORROW))
    step2 = {"tool_calls": [{"name": "plan_day", "id": "c2", "args": {"start_text": "午後から"}}]}
    llm2 = ScriptedChatModel(script=[step2, {"content": " "}])
    events2 = await collect(messages=[{"role": "user", "content": "午後から"}], llm=llm2, store=store, plan_turn=t2)
    (p2,) = only(events2, "plan")
    assert p2["status"] == "ok" and p2["date"] == TOMORROW.isoformat()
    assert p2["plan_state"]["conditions"]["start_time"]["value"] == 780


def test_need_time_keeps_the_too_late_start_note_first():
    import asyncio

    from app.usecases.plan_day import PlanDayArgs, run_plan_day

    t = PlanTurn(user_text="明日18時から", now=NOW, weather=fair(TOMORROW))
    p = asyncio.run(run_plan_day(PlanDayArgs(date_text="明日", start_text="18時から"), t))
    assert p.status == "need_time" and p.date_chips == []
    text = plan_answer_text(p, "", None)
    assert text.startswith("18:00 の出発ではその日の行程は組めません")
    assert text.endswith("何時ごろ出発しますか？（午後から／14時／15時）")
