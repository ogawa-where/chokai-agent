"""/chat の plan イベントとコードが書く説明文。LLM はフェイク、気象は固定"""

from __future__ import annotations

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.knowledge import SearchResult
from app.schemas.plan import PlanPayload
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.chat.test_tools import FakeStore, hit
from tests.support.chat_fakes import ANSWER, SEARCH_STEP, ScriptedChatModel, collect, kinds, only, store
from tests.support.planning_fakes import NOW, fair, state

DAY = date(2026, 10, 18)
MSG = "10月18日に車なしで、神社やお寺が好き"
PLAN_STEP = {
    "tool_calls": [
        {
            "name": "plan_day",
            "id": "call_p",
            "args": {
                "date_text": "10月18日",
                "has_car": {"value": False, "evidence": "車なしで"},
                "interest_changes": [
                    {"tag": "faith_history", "direction": "like", "strength": "strong", "evidence": "神社やお寺が好き"}
                ],
            },
        }
    ]
}


def turn(**kw) -> PlanTurn:
    return PlanTurn(now=NOW, weather=fair(DAY), **kw)


def shown(st) -> PlanPayload:
    """画面に表示中のプラン（保存済み snapshot の payload に当たる）"""
    return plan(st, NOW, fair(DAY), data=get_planning_data())


@pytest.mark.asyncio
@pytest.mark.parametrize("second_args", [{}, {"date_text": "10月25日"}])
async def test_plan_day_batch_runs_only_first_call(store, second_args):
    """同一・別引数でも plan_day はバッチで1回"""
    step = {
        "tool_calls": [
            {"name": "plan_day", "id": "p1", "args": {}},
            {"name": "plan_day", "id": "p2", "args": second_args},
        ]
    }
    llm = ScriptedChatModel(script=[step, {"content": ANSWER}])
    events = await collect(
        messages=[{"role": "user", "content": "丸池様の駐車場は？"}], llm=llm, store=store, plan_turn=turn()
    )
    assert len(only(events, "plan")) == 1
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day"]
    assert only(events, "done")[0]["tool_calls"] == 1
    replies = [m for m in llm.seen_messages[1] if getattr(m, "tool_call_id", None)]
    assert [m.tool_call_id for m in replies] == ["p1", "p2"]
    assert replies[1].content == "同じターンで plan_day は1回だけ"


@pytest.mark.asyncio
async def test_search_and_plan_day_batch_both_run(store):
    """異なるツールの併用は従来どおり"""
    step = {"tool_calls": [*SEARCH_STEP["tool_calls"], *PLAN_STEP["tool_calls"]]}
    llm = ScriptedChatModel(script=[step, {"content": ANSWER}])
    events = await collect(
        messages=[{"role": "user", "content": MSG + "。丸池様の駐車場は？"}], llm=llm, store=store, plan_turn=turn()
    )
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "search_knowledge"]
    assert len(only(events, "plan")) == 1
    assert only(events, "done")[0]["tool_calls"] == 2


@pytest.mark.asyncio
async def test_plan_event_comes_before_tool_end_and_tokens(store):
    t = turn()
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。よい1日を。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    assert len(llm.seen_messages) == 1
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
    step = {
        "tool_calls": [
            {"name": "plan_day", "id": "c1", "args": {"youngest": {"value": "elementary_low", "evidence": "子ども"}}}
        ]
    }
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": "子どもと日帰りで行きたい"}], llm=llm, store=store, plan_turn=t
    )
    (p,) = only(events, "plan")
    assert p["status"] == "need_date" and p["date_chips"]
    assert "いつ行きますか？ 下のカレンダーで選ぶか、「25日」のように教えてください。" in "".join(
        x["text"] for x in only(events, "token")
    )
    assert len(llm.seen_messages) == 1


@pytest.mark.asyncio
async def test_plan_state_adds_the_current_plan_to_the_system_prompt(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(
        messages=[{"role": "user", "content": "午後のやつの駐車場は？"}],
        llm=llm,
        store=store,
        plan_state=state(DAY),
        plan_payload=shown(state(DAY)),
        plan_turn=turn(),
    )
    system = llm.seen_messages[0][0].content
    assert "## 表示中のプラン（edit_plan）" in system and "2026-10-18" in system
    payload = shown(state(DAY))
    for i, slot in enumerate((s for s in payload.slots if s.activity_id), 1):
        assert f"{i} {slot.start}–{slot.end} {slot.title}" in system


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
    step = {
        "tool_calls": [
            {"name": "plan_day", "id": "c1", "args": {"effort": {"value": "easy", "evidence": "もっと楽に"}}}
        ]
    }
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = await collect(
        messages=[{"role": "user", "content": "もっと楽にして"}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=shown(st),
        plan_turn=turn(),
        settings=Settings(),
    )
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
    second = {
        "tool_calls": [{"name": "plan_day", "id": "call_q", "args": {"has_car": {"value": True, "evidence": "車"}}}]
    }
    t = turn()
    llm = ScriptedChatModel(script=[PLAN_STEP, second, {"content": "駐車場は手元の資料では確認できませんでした。"}])
    events = await collect(messages=[{"role": "user", "content": msg}], llm=llm, store=store, plan_turn=t)
    k = kinds(events)
    assert k.count("plan") == 2 and k.count("token") >= 1
    final = (
        only(events, "answer_replace")[-1]["text"]
        if "answer_replace" in k
        else "".join(x["text"] for x in only(events, "token"))
    )
    assert final.startswith(plan_answer_text(t.latest, msg))


def _payload(st, weather, data):
    from app.usecases.planning.run.engine import plan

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
    assert by_slot and 1 <= sum(map(len, by_slot.values())) <= 3  # Normal pace caps the flexible day.
    text = plan_answer_text(p, "今度の日曜に行きたい", data)
    prefix = p.theme.text + "。" if p.theme else ""
    assert text.startswith(prefix)
    assert text.removeprefix(prefix).startswith("10月18日（日）、") and p.area.name in text
    for s in p.slots:
        if s.activity_id:
            assert s.title in text
    assert f"{sum(bool(s.activity_id) for s in p.slots)} 件組みました。" in text
    assert "入れていません" not in text  # 名指ししていない体験の理由は言わない
    assert "移動時間は含んでいません" not in text  # どのプランにも付く注記は繰り返さない


def test_text_reason_clauses_keep_the_payload_words(data):
    p = _payload(state(DAY), fair(DAY), data)
    assert p.excluded
    excluded = p.excluded[0]
    text = plan_answer_text(p, excluded.title, data)
    assert f"「{excluded.title}」は入れていません。" in text
    assert excluded.reason.text in text


def test_text_rain_mode(data):
    from tests.support.planning_fakes import rain

    p = _payload(state(DAY), rain(DAY), data)
    assert p.mode == "rain"
    text = plan_answer_text(p, "雨でも楽しめるところ", data)
    assert "雨の予報なので、屋内と短い散策を優先しています。" in text
    assert "屋根" not in text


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
    assert text.endswith("このプランの条件はカードで確認できます。")


def test_text_uncombinable_preference_note(data):
    from app.usecases.planning.apply.preferences import observe

    st = state(DAY)
    for tag in ("onsen", "snow", "faith_history"):
        observe(st, tag, 2, 1, status="confirmed")
    p = _payload(st, fair(DAY), data)
    # 組み合わせられなかった関心の案内は注記（notes）でなく「どう組んだか」（decisions）に置く
    assert not any("一緒に組める体験がありませんでした" in n for n in p.notes)
    assert any(d.key == "uncombined" for d in p.decisions)
    assert "一緒に組める体験がありませんでした" not in plan_answer_text(p, "温泉と雪あそびと神社", data)


def test_text_explicit_excluded_mention_is_verbatim(data):
    p = _payload(state(DAY), fair(DAY), data)
    climb = [e for e in p.excluded if "登山" in e.title]
    assert climb
    text = plan_answer_text(p, "今度の日曜、鳥海山に登りたい", data)
    assert f"「{climb[0].title}」は入れていません。{climb[0].reason.text}" in text
    # 名前で名指しした体験（例年の期間の境目は10日。10/18 の竜ヶ原湿原〈例年〜10/31〉は境目に入らない）
    e = next(x for x in p.excluded if "獅子ヶ鼻湿原 ジオガイド" in x.title)
    text = plan_answer_text(p, "獅子ヶ鼻湿原のジオガイド散策にも行きたい", data)
    assert f"「{e.title}」は入れていません。{e.reason.text}" in text


def test_text_need_date_and_day_over(data):
    from datetime import datetime

    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.write.answer_text import DAY_OVER_TEXT, NEED_DATE_TEXT

    assert plan_answer_text(_payload(state(None), fair(DAY), data), "", data) == NEED_DATE_TEXT
    late = datetime(2026, 10, 11, 18, 30, tzinfo=JST)
    p = plan(state(late.date()), late, fair(late.date()), data=data)
    assert plan_answer_text(p, "", data) == DAY_OVER_TEXT


def test_text_change_note_comes_first(data):
    p = _payload(state(DAY), fair(DAY), data)
    p = PlanPayload.model_validate(
        {**p.model_dump(), "change_note": "体力を「らく」にしました（午前を「X」に替えました）"}
    )
    assert plan_answer_text(p, "", data).startswith("体力を「らく」にしました（午前を「X」に替えました）。")


def test_text_empty_island_plan_states_the_reasons(data):
    """「10月20日に飛島へ」で0件 → 飛島の体験を入れなかった理由の文をそのまま述べる。"""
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


TOMORROW = date(2026, 10, 12)  # NOW は 2026-10-11 10:00


def test_text_and_summary_need_time(data):
    import json

    from app.usecases.answer_check import fallback_text
    from app.usecases.planning.write.plan_summary import plan_block_text, summarize_payload
    from app.usecases.prompts.plan import INSTRUCTION_NEED_TIME

    p = _payload(state(TOMORROW), fair(TOMORROW), data)
    assert p.status == "need_time"
    text = plan_answer_text(p, "", data)
    assert text == "何時ごろ出発しますか？"
    assert "今から" not in text
    assert fallback_text(p) == text
    body = json.loads(summarize_payload(p))
    assert body["status"] == "need_time" and "slots" not in body
    assert body["time_chips"] == ["朝から（9時）", "午後から", "14時", "15時"]
    assert body["instruction"] == INSTRUCTION_NEED_TIME
    assert "出発時刻" in plan_block_text(p, p.plan_state, data)


def test_text_need_time_today_omits_choices(data):
    from datetime import datetime

    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.run.engine import plan

    early = datetime(2026, 10, 11, 8, 0, tzinfo=JST)
    p = plan(state(early.date()), early, fair(early.date()), data=data)
    assert plan_answer_text(p, "", data) == "何時ごろ出発しますか？"


@pytest.mark.asyncio
async def test_need_time_turn_then_afternoon(store):
    """「明日、子どもと」→ 時刻を聞く → 「午後から」→ プラン。"""
    t = PlanTurn(now=NOW, weather=fair(TOMORROW))
    step = {
        "tool_calls": [
            {
                "name": "plan_day",
                "id": "c1",
                "args": {"date_text": "明日", "youngest": {"value": "elementary_low", "evidence": "子ども"}},
            }
        ]
    }
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(messages=[{"role": "user", "content": "明日、子どもと"}], llm=llm, store=store, plan_turn=t)
    (p,) = only(events, "plan")
    assert p["status"] == "need_time"
    assert [c["id"] for c in p["time_chips"]] == ["time:540", "time:780", "time:840", "time:900"]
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

    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    t = PlanTurn(user_text="明日18時から", now=NOW, weather=fair(TOMORROW))
    p = asyncio.run(run_plan_day(PlanDayArgs(date_text="明日", start_text="18時から"), t))
    assert p.status == "need_time" and p.date_chips == []
    text = plan_answer_text(p, "", None)
    assert text.startswith("18:00 の出発ではその日の行程は組めません")
    assert text.endswith("何時ごろ出発しますか？")


Q_MSG = "元滝の駐車場は？"
Q_STEP = {"tool_calls": [{"name": "plan_day", "id": "call_q0", "args": {}}]}
MOTOTAKI_STEP = {
    "tool_calls": [{"name": "search_knowledge", "id": "call_s1", "args": {"queries": ["元滝伏流水の駐車場"]}}]
}
MOTOTAKI_ANSWER = (
    "元滝伏流水には駐車場があると記載されています（出典: 06_水環境と湧水.md > 4. 主要湧水地 > 4.5 元滝伏流水）。"
)


@pytest.fixture
def store_mototaki() -> FakeStore:
    return FakeStore(
        SearchResult(
            hits=[
                hit(
                    doc="06_水環境と湧水.md",
                    heading=("4. 主要湧水地", "4.5 元滝伏流水"),
                    text="元滝伏流水には駐車場があります。",
                    context="",
                )
            ]
        )
    )


def _shown_turn():
    st = state(DAY)
    return st, shown(st)


@pytest.mark.asyncio
async def test_question_turn_with_unchanged_plan_day_emits_no_plan(store_mototaki):
    """表示中のプランがあり、空引数の plan_day＋事実の問い → plan イベント無し・検索して出典つきで答える"""
    st, p = _shown_turn()
    t = turn()
    llm = ScriptedChatModel(script=[Q_STEP, MOTOTAKI_STEP, {"content": MOTOTAKI_ANSWER}])
    events = await collect(
        messages=[{"role": "user", "content": Q_MSG}],
        llm=llm,
        store=store_mototaki,
        plan_state=st,
        plan_payload=p,
        plan_turn=t,
    )
    k = kinds(events)
    assert "plan" not in k
    assert t.payloads == []  # 積まない（保存も起きない）
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "search_knowledge"]
    text = "".join(x["text"] for x in only(events, "token"))
    for r in only(events, "answer_replace"):
        text = r["text"]
    assert "元滝伏流水" in text and "出典" in text
    assert "組みました" not in text
    (done,) = only(events, "done")
    assert done["citations"]
    # plan_day の結果は保存済みのプランの要約と、検索して答える指示
    tool_msg = next(m for m in llm.seen_messages[1] if getattr(m, "name", None) == "plan_day")
    assert "現在のプラン" in tool_msg.content and "search_knowledge" in tool_msg.content


@pytest.mark.asyncio
async def test_plan_day_without_a_plan_on_screen_always_plans(store_mototaki):
    """表示中のプランが無ければ、事実の問いがあっても plan_day は組む（今日として）。"""
    t = turn()
    llm = ScriptedChatModel(script=[Q_STEP, MOTOTAKI_STEP, {"content": MOTOTAKI_ANSWER}])
    events = await collect(messages=[{"role": "user", "content": Q_MSG}], llm=llm, store=store_mototaki, plan_turn=t)
    assert kinds(events).count("plan") == 1
    assert len(llm.seen_messages) == 3
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "search_knowledge"]
    assert len(store_mototaki.search_calls) == 1
    assert MOTOTAKI_ANSWER in "".join(e["text"] for e in only(events, "token"))


@pytest.mark.asyncio
async def test_request_and_question_rebuild_once_then_at_most_two_searches(store_mototaki):
    st, p = _shown_turn()
    msg = "午後は温泉にして。あぽん西浜は何時まで？"
    req = {
        "tool_calls": [
            {
                "name": "plan_day",
                "id": "call_r",
                "args": {
                    "interest_changes": [
                        {"tag": "onsen", "direction": "like", "strength": "strong", "evidence": "温泉にして"}
                    ]
                },
            }
        ]
    }
    grep = {"tool_calls": [{"name": "grep_knowledge", "id": "call_g", "args": {"pattern": "あぽん西浜"}}]}
    third = {"tool_calls": [{"name": "search_knowledge", "id": "call_s3", "args": {"queries": ["あぽん西浜"]}}]}
    llm = ScriptedChatModel(
        script=[req, MOTOTAKI_STEP, grep, third, {"content": "手元の資料では確認できませんでした。"}]
    )
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store_mototaki,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    assert kinds(events).count("plan") == 1
    assert len(store_mototaki.search_calls) + len(store_mototaki.grep_calls) == 2
    assert len(store_mototaki.grep_calls) == 1  # grep もプランのあとに使える
    # 2回目の検索のあとは POST_PLAN_INSTRUCTION（検索は終わり）。3回目は実行せず同じ指示を返す
    from app.usecases.prompts.answer import POST_PLAN_INSTRUCTION

    last = llm.seen_messages[-1]
    blocked = [m for m in last if getattr(m, "tool_call_id", None) == "call_s3"]
    assert blocked and POST_PLAN_INSTRUCTION in blocked[0].content
    assert any(getattr(m, "content", None) == POST_PLAN_INSTRUCTION for m in last)


@pytest.mark.asyncio
async def test_two_searches_in_the_same_step_as_plan_day_both_run(store_mototaki):
    """plan_day と同じ生成の search・grep は上限（2回）まで実行する。3つ目は実行しない。"""
    msg = "10月18日に車なしで、神社やお寺が好き。元滝の駐車場は？"
    step = {
        "tool_calls": [
            MOTOTAKI_STEP["tool_calls"][0],
            PLAN_STEP["tool_calls"][0],
            {"name": "grep_knowledge", "id": "g1", "args": {"pattern": "元滝"}},
            {"name": "search_knowledge", "id": "s9", "args": {"queries": ["元滝"]}},
        ]
    }
    llm = ScriptedChatModel(script=[step, {"content": MOTOTAKI_ANSWER}])
    events = await collect(messages=[{"role": "user", "content": msg}], llm=llm, store=store_mototaki, plan_turn=turn())
    assert [e["tool"] for e in only(events, "tool_start")][:3] == ["plan_day", "search_knowledge", "grep_knowledge"]
    assert len(store_mototaki.search_calls) + len(store_mototaki.grep_calls) == 2
    assert llm.seen_tools[1] in (None, [])  # 上限に達したのでもう渡さない


@pytest.mark.asyncio
async def test_different_date_replans_on_the_new_day(store):
    """表示中のプランがあり date_text が別の日 → 条件の変更として組み直す"""
    st, p = _shown_turn()
    msg = "10月25日はどう？"
    step = {"tool_calls": [{"name": "plan_day", "id": "call_d", "args": {"date_text": "10月25日"}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    (ev,) = only(events, "plan")
    assert ev["suggest_new_conversation"] is False
    assert ev["date"] == "2026-10-25" and ev["status"] == "ok"
    assert "別の日の相談" not in "".join(x["text"] for x in only(events, "token"))


@pytest.mark.asyncio
async def test_date_on_a_first_plan_is_normal(store):
    events = await collect(
        messages=[{"role": "user", "content": MSG}],
        llm=ScriptedChatModel(script=[PLAN_STEP]),
        store=store,
        plan_turn=turn(),
    )
    (ev,) = only(events, "plan")
    assert ev["status"] == "ok" and ev["suggest_new_conversation"] is False


def test_run_plan_day_date_and_start_in_one_call():
    """「明日14時に」→ 1回の plan_day で ok・出発 840"""
    import asyncio

    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    t = PlanTurn(user_text="明日14時に行きたい", now=NOW, weather=fair(TOMORROW))
    p = asyncio.run(run_plan_day(PlanDayArgs(date_text="明日", start_text="14時に"), t))
    assert p.status == "ok" and p.date == TOMORROW
    assert p.plan_state.conditions.start_time.value == 840


def test_applied_changed():
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    data = get_planning_data()
    st = state(DAY)
    same = apply_args(PlanDayArgs(), st, "元滝の駐車場は？", NOW.date(), data)
    assert same.changed is False
    req = apply_args(
        PlanDayArgs.model_validate({"effort": {"value": "easy", "evidence": "楽に"}}),
        st,
        "もっと楽に",
        NOW.date(),
        data,
    )
    assert req.changed is True
    other_day = apply_args(PlanDayArgs(date_text="10月25日"), st, "10月25日はどう？", NOW.date(), data)
    assert other_day.changed is True


@pytest.fixture
def chat_client(monkeypatch):
    """本物の stream_chat_turn を router で回す（LLM はフェイク、気象・時刻は固定）。"""
    from fastapi.testclient import TestClient

    from app.core.startup import set_repos
    from app.crud.repos_memory import MemoryRepos
    from app.main import create_app
    from app.routers import chat as chat_router
    from app.usecases.chat_turn import stream_chat_turn

    repos = MemoryRepos()
    set_repos(repos)
    box: dict = {}

    def real_stream(messages, **kwargs):
        pt = turn()  # 時刻・気象は固定。言語は router が渡す PlanTurn（users.lang）のもの
        supplied = kwargs.pop("plan_turn")
        pt.lang = supplied.lang
        pt.ask_only = supplied.ask_only
        return stream_chat_turn(messages, llm=box["llm"], store=box["store"], plan_turn=pt, **kwargs)

    monkeypatch.setattr(chat_router, "stream_chat_turn", real_stream)
    client = TestClient(create_app())
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201
    yield client, repos, box
    set_repos(None)


def _sse(body: str) -> list[tuple[str, dict]]:
    import json

    out = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        out.append((lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: "))))
    return out


def test_router_question_and_other_date_turns_add_no_snapshot(chat_client, store_mototaki):
    import asyncio

    client, repos, box = chat_client
    other = {"tool_calls": [{"name": "plan_day", "id": "call_d", "args": {"date_text": "10月25日"}}]}
    box["store"] = store_mototaki
    other_day = {"tool_calls": [{"name": "plan_day", "id": "call_r", "args": {"date_text": "10月25日"}}]}
    box["llm"] = ScriptedChatModel(
        script=[PLAN_STEP, Q_STEP, MOTOTAKI_STEP, {"content": MOTOTAKI_ANSWER}, other, other_day]
    )
    res = client.post("/chat", json={"message": MSG})
    conv = int(res.headers["x-conversation-id"])
    assert [n for n, _ in _sse(res.text)].count("plan") == 1
    snaps = lambda: asyncio.run(repos.list_snapshots(conv))
    assert len(snaps()) == 1

    res = client.post("/chat", json={"conversation_id": conv, "message": Q_MSG})
    events = _sse(res.text)
    assert "plan" not in [n for n, _ in events]
    assert len(snaps()) == 1
    done = next(d for n, d in events if n == "done")
    assert done["citations"]
    msgs = asyncio.run(repos.list_messages(conv))
    assert msgs[-1].meta["plan"] is False and "元滝伏流水" in msgs[-1].content

    res = client.post("/chat", json={"conversation_id": conv, "message": "10月25日のプランも作って"})
    events = _sse(res.text)
    (p,) = [d for n, d in events if n == "plan"]
    assert p["suggest_new_conversation"] is True and p["date"] == DAY.isoformat()
    assert len(snaps()) == 1  # 変わっていないプラン（新しい相談の勧めだけ）は保存しない
    assert asyncio.run(repos.list_messages(conv))[-1].meta["plan"] is False
    # 保存しなくても、最新の snapshot の id と保存済みの can_undo を持って流す
    # （null だと「このプランを登録」が消え、「登録しました」が消える）
    latest = snaps()[-1]
    assert p["snapshot_id"] == latest.id
    assert p["can_undo"] == latest.payload["can_undo"]

    # 日付の変更（追加の合図なし）は組み直して保存する
    res = client.post("/chat", json={"conversation_id": conv, "message": "10月25日はどう？"})
    (p,) = [d for n, d in _sse(res.text) if n == "plan"]
    assert p["suggest_new_conversation"] is False and p["date"] == "2026-10-25"
    assert len(snaps()) == 2
    assert p["snapshot_id"] == snaps()[-1].id  # 組み直したプランは新しい snapshot の id
    # 保存した行の payload には snapshot_id を書かない（prep.plan_payload が id を持つようになっても）
    assert all(s.payload.get("snapshot_id") is None for s in snaps())


@pytest.mark.asyncio
@pytest.mark.parametrize("msg", ["明日は雨ですか？", "10月25日の駐車場は？"])
async def test_date_words_without_date_text_are_a_question_not_another_day(store_mototaki, msg):
    """表示中のプランがあり date_text の無い plan_day → 発話の日付の語句で組み直さず、勧めも出さない（質問のターン）。"""
    st, p = _shown_turn()
    t = turn()
    llm = ScriptedChatModel(script=[Q_STEP, MOTOTAKI_STEP, {"content": MOTOTAKI_ANSWER}])
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store_mototaki,
        plan_state=st,
        plan_payload=p,
        plan_turn=t,
    )
    assert "plan" not in kinds(events)
    assert t.payloads == [] and t.question is True
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "search_knowledge"]
    assert "別の日の相談" not in "".join(x["text"] for x in only(events, "token"))


@pytest.mark.asyncio
async def test_explicit_date_text_replans_instead_of_suggesting(store):
    """「明日はどう？」の date_text → 明日で組み直す（勧めは出さない）"""
    st, p = _shown_turn()
    step = {"tool_calls": [{"name": "plan_day", "id": "call_t", "args": {"date_text": "明日"}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": "明日はどう？"}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    (ev,) = only(events, "plan")
    assert ev["suggest_new_conversation"] is False and ev["date"] == TOMORROW.isoformat()


def test_first_plan_still_reads_the_date_from_the_utterance():
    """表示中のプランが無ければ、date_text が無くても発話の日付の語句で組む（今までどおり）。"""
    import asyncio

    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    t = PlanTurn(user_text="10月18日に行きたい", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(PlanDayArgs(), t))
    assert p.date == DAY and not p.suggest_new_conversation


def _run(args, t):
    import asyncio

    from app.usecases.planning.run.run_plan_day import run_plan_day

    return asyncio.run(run_plan_day(args, t))


def test_typed_date_answers_need_date_without_date_text():
    """need_date を表示中に「10月20日でお願いします」（date_text 無し）→ 10/20 のプラン（表示中のプランではない）"""
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from tests.support.planning_fakes import PlanState

    d20 = date(2026, 10, 20)
    q = plan(PlanState(), NOW, fair(d20), data=get_planning_data())
    assert q.status == "need_date"
    t = PlanTurn(
        user_text="10月20日でお願いします", plan_state=q.plan_state, plan_payload=q, now=NOW, weather=fair(d20)
    )
    p = _run(PlanDayArgs(), t)
    assert p.status == "ok" and p.date == d20


def test_typed_date_answers_day_over_without_date_text():
    from datetime import datetime

    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.core.turn_args import PlanDayArgs

    late = datetime(2026, 10, 11, 17, 30, tzinfo=JST)
    q = plan(state(late.date()), late, fair(late.date()), data=get_planning_data())
    assert q.status == "day_over"
    t = PlanTurn(user_text="じゃあ明日で", plan_state=q.plan_state, plan_payload=q, now=late, weather=fair(TOMORROW))
    p = _run(PlanDayArgs(), t)
    assert p.date == TOMORROW and p.status != "day_over"


def test_typed_time_answers_need_time_without_start_text():
    """need_time を表示中に「午後からで」（start_text 無し）→ 13:00 出発のプラン。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs

    q = plan(state(TOMORROW), NOW, fair(TOMORROW), data=get_planning_data())
    assert q.status == "need_time"
    t = PlanTurn(user_text="午後からで", plan_state=q.plan_state, plan_payload=q, now=NOW, weather=fair(TOMORROW))
    p = _run(PlanDayArgs(), t)
    assert p.status == "ok" and p.plan_state.conditions.start_time.value == 780


def test_shown_ok_plan_does_not_read_time_or_date_from_the_utterance():
    """表示中のプラン（ok）があれば、date_text・start_text の無い語句では組み直さない（今までどおり）。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs

    st, p = _shown_turn()
    t = turn(user_text="14時のバスは何時ですか？", plan_state=st, plan_payload=p)
    q = _run(PlanDayArgs(), t)
    assert q.date == DAY and q.plan_state.conditions.start_time.status != "confirmed"


def _pinned_shown():
    st = state(DAY)
    p = shown(st)
    act = next(s for s in p.slots if s.activity_id)
    st.pinned = {act.slot: act.activity_id}
    return st, shown(st)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "msg,date_text,day",
    [
        ("10月25日はどう？", "10月25日", date(2026, 10, 25)),
        ("やっぱり10月25日にする", "10月25日", date(2026, 10, 25)),
        ("やっぱり明日にする", "明日", TOMORROW),
        ("明日に変更できますか？", "明日", TOMORROW),
        ("明日でもいい？", "明日", TOMORROW),
        ("日曜日は？", "日曜日", date(2026, 10, 11)),  # NOW（10/11）は日曜
    ],
)
async def test_date_change_replans_and_clears_pins(store, msg, date_text, day):
    st, p = _pinned_shown()
    assert st.pinned
    step = {"tool_calls": [{"name": "plan_day", "id": "call_d", "args": {"date_text": date_text}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    t = PlanTurn(now=NOW, weather=fair(day))
    events = await collect(
        messages=[{"role": "user", "content": msg}], llm=llm, store=store, plan_state=st, plan_payload=p, plan_turn=t
    )
    (ev,) = only(events, "plan")
    assert ev["suggest_new_conversation"] is False
    assert ev["date"] == day.isoformat() and ev["plan_state"]["pinned"] == {}
    if ev["status"] == "ok":
        assert "固定を外しました" in ev["change_note"]
    assert "別の日の相談" not in "".join(x["text"] for x in only(events, "token"))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "msg", ["明日も晴れますか", "明日は雨ですか？", "明日の元滝の駐車場は？", "明日は空いてますか"]
)
async def test_date_question_with_date_text_keeps_the_plan_and_pins(store, msg):
    """日付の語句のある質問に LLM が date_text を埋めても、ほかに何も変わらなければ質問のターン：組み直さず（plan イベント無し）、固定も外さない"""
    st, p = _pinned_shown()
    t = turn(plan_state=st, plan_payload=p, user_text=msg)
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    q = await run_plan_day(PlanDayArgs(date_text="明日"), t)
    assert t.question is True and t.payloads == []
    assert q is p and q.plan_state.pinned == st.pinned and q.date == DAY

    step = {"tool_calls": [{"name": "plan_day", "id": "call_q", "args": {"date_text": "明日"}}]}
    llm = ScriptedChatModel(script=[step, {"content": "晴れの予報です。"}])
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    assert "plan" not in kinds(events)


def test_date_question_with_other_changes_still_replans():
    """日付の質問でも、ほかの引数が変わる（「明日は車なしでも行けますか」）なら通常どおり組み直す。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs

    st, p = _pinned_shown()
    msg = "明日は車なしでも行けますか"
    t = PlanTurn(now=NOW, weather=fair(TOMORROW), plan_state=st, plan_payload=p, user_text=msg)
    q = _run(PlanDayArgs(date_text="明日", has_car={"value": False, "evidence": "車なし"}), t)
    assert t.question is False and t.payloads == [q] and q.date == TOMORROW


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "msg,args",
    [
        ("別の日のプランも作って", {}),
        ("10月25日のプランも作って", {"date_text": "10月25日"}),
        ("明日のもお願い", {"date_text": "明日"}),
        ("もう1日、10月25日も組んでほしい", {"date_text": "10月25日"}),
    ],
)
async def test_additive_cue_suggests_a_new_conversation(store, msg, args):
    st, p = _shown_turn()
    step = {"tool_calls": [{"name": "plan_day", "id": "call_d", "args": args}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    (ev,) = only(events, "plan")
    assert ev["suggest_new_conversation"] is True
    assert ev["date"] == DAY.isoformat() and ev["change_note"] is None
    assert [s["activity_id"] for s in ev["slots"]] == [s.activity_id for s in p.slots]
    assert ev["plan_state"] == p.plan_state.model_dump(mode="json")
    assert "別の日の相談は新しい相談として始めると、前の予定と混ざりません" in "".join(
        x["text"] for x in only(events, "token")
    )


@pytest.mark.parametrize(
    "msg,expected",
    [
        ("別の日のプランも作って", True),
        ("他の日も見たい", True),
        ("10月25日のプランも作って", True),
        ("もう一つ明日の分もお願い", True),
        ("やっぱり明日にする", False),
        ("10月25日はどう？", False),
        ("温泉も見たい", False),
    ],
)
def test_additive_cue_words(msg, expected):
    from app.usecases.planning.read.request_kind import wants_another_plan

    assert wants_another_plan(msg, date_changed=True) is expected


def test_additive_cue_without_another_day_needs_the_other_day_words():
    from app.usecases.planning.read.request_kind import wants_another_plan

    assert wants_another_plan("別の日のプランも作って", date_changed=False) is True
    assert wants_another_plan("温泉も見たい", date_changed=False) is False
    assert wants_another_plan("もう一つお願い", date_changed=False) is False


async def _english_script(*, without_llm_args: bool):
    """保存済み payload を引き継いで英語の台本を通す"""
    import re
    from datetime import datetime

    from app.crud.repos_memory import MemoryRepos
    from app.usecases.accounts import accounts
    from app.usecases.planning.core.dates import JST
    from app.usecases.records import conversations, turn_prep

    now = datetime(2026, 10, 18, 10, 0, tzinfo=JST)
    tomorrow = date(2026, 10, 19)
    repos = MemoryRepos()
    user, _ = await accounts.register(repos, "English visitor", "en", now)
    assert user.lang == "en"
    doc, heading = "08_温泉.md", ["Apon Nishihama"]
    source = "Apon Nishihama closes at 9 pm."
    knowledge = FakeStore(SearchResult(hits=[hit(doc=doc, heading=heading, text=source, context=source)]))
    utterances = [
        "I want to go on a trip tomorrow, please make a plan.",
        "From 2 pm.",
        "Make the afternoon an onsen.",
        "What time does Apon Nishihama close?",
        "Could you also make a plan for Sunday?",
    ]
    arguments = [
        {} if without_llm_args else {"date_text": "tomorrow"},
        {} if without_llm_args else {"start_text": "From 2 pm"},
        {
            "interest_changes": [
                {"tag": "onsen", "direction": "like", "strength": "strong", "evidence": "Make the afternoon an onsen"}
            ]
        },
        {},
        {"date_text": "Sunday"},
    ]
    conv_id = None
    for index, (utterance, args) in enumerate(zip(utterances, arguments, strict=True), 1):
        prep = await turn_prep.prepare_turn(repos, user, conv_id, utterance, now)
        conv_id = prep.conversation.id
        before = prep.plan_payload.model_dump(mode="json") if prep.plan_payload else None
        snapshots_before = await repos.list_snapshots(conv_id)
        prefs_before = await repos.get_preferences(user.id)
        searches_before = len(knowledge.search_calls)
        script = [{"tool_calls": [{"name": "plan_day", "id": f"english_{index}", "args": args}]}]
        if index == 4:
            script.extend(
                [
                    {
                        "tool_calls": [
                            {"name": "search_knowledge", "id": "english_search", "args": {"queries": [utterance]}}
                        ]
                    },
                    {"content": f"{source} (出典: {doc} > {heading[0]})"},
                ]
            )
        t = PlanTurn(now=now, weather=fair(tomorrow), lang=prep.lang)
        llm = ScriptedChatModel(script=script)
        events = await collect(
            messages=prep.messages,
            plan_state=prep.plan_state,
            plan_payload=prep.plan_payload,
            plan_turn=t,
            llm=llm,
            store=knowledge,
        )
        assert not only(events, "error"), (index, events)
        text = ""
        for event in events:
            if event["event"] == "token":
                text += event["data"]["text"]
            elif event["event"] == "answer_replace":
                text = event["data"]["text"]
        plans = only(events, "plan")
        if index == 4:
            assert plans == []
            assert t.question is True
            assert len(knowledge.search_calls) - searches_before == 1
            assert source in text and f"{doc} > {heading[0]}" in text
            assert only(events, "done")[0]["citations"] == [{"doc": doc, "heading_path": heading}]
            assert prep.plan_payload.model_dump(mode="json") == before
        else:
            (p,) = plans
            assert t.question is False
            assert len(knowledge.search_calls) == searches_before
            if index == 1:
                assert p["status"] == "need_time", p
                assert p["date"] == tomorrow.isoformat()
                assert [c["label"] for c in p["time_chips"]] == ["From 9 am", "From 1 pm", "From 2 pm", "From 3 pm"]
            elif index == 2:
                assert p["status"] == "ok", p
                assert p["date"] == tomorrow.isoformat()
                assert p["plan_state"]["conditions"]["start_time"]["value"] == 840
                assert p["assumptions"]
                assert all(not re.search(r"[ぁ-んァ-ヶ一-龯]", a["label"] + a["value_label"]) for a in p["assumptions"])
                assert next(a for a in p["assumptions"] if a["key"] == "visit_date")["label"] == "Date"
            elif index == 3:
                assert p["status"] == "ok"
                assert p["plan_state"]["interests"]["onsen"] != before["plan_state"]["interests"].get("onsen")
                assert p["change_note"]
                unquoted = re.sub(r'"[^"]*"|“[^”]*”|「[^」]*」', "", p["change_note"])  # 活動名は原文のまま引用
                assert not re.search(r"[ぁ-んァ-ヶ一-龯]", unquoted), p["change_note"]
                assert p["change_note"].strip("().") in text
            else:
                assert p["suggest_new_conversation"] is True
                assert p == {**before, "suggest_new_conversation": True, "change_note": None}
                assert "Start a new conversation" in text
        # router と同じ保存判定を使う。質問と別日の勧めでは snapshot・嗜好を増やさない。
        for p in plans:
            payload = PlanPayload.model_validate(p)
            if turn_prep.should_record_plan(prep, payload):
                await turn_prep.record_plan(repos, prep, payload, trigger="chat")
        await turn_prep.record_answer(repos, prep, text, only(events, "done")[0])
        snapshots_after = await repos.list_snapshots(conv_id)
        if index <= 3:
            assert len(snapshots_after) == len(snapshots_before) + 1
        else:
            assert snapshots_after == snapshots_before
            assert await repos.get_preferences(user.id) == prefs_before


@pytest.mark.asyncio
async def test_english_script_end_to_end():
    """LLM が英語の語句を引数で渡す台本"""
    await _english_script(without_llm_args=False)


@pytest.mark.asyncio
async def test_english_script_without_llm_args():
    """最初の2ターンは本文だけで日付・時刻を読む"""
    await _english_script(without_llm_args=True)


FACT = "獅子ヶ鼻湿原は入山14時・下山16時までが目安です（出典: 09_獅子ヶ鼻.md > 2. 注意）。"
FACT_EN = "Shishigahana Marsh is best entered by 14:00 and left by 16:00 (source: 09_獅子ヶ鼻.md > 2. 注意)."
S044 = "獅子ヶ鼻湿原を一人で早朝に散策したいのですが"
_WALK = [{"tag": "wetland_forest", "direction": "like", "strength": "weak", "evidence": "散策"}]
NEED_DATE_STEP = {"tool_calls": [{"name": "plan_day", "id": "c2", "args": {"interest_changes": _WALK}}]}
NEED_TIME_STEP = {
    "tool_calls": [{"name": "plan_day", "id": "c2", "args": {"date_text": "明日", "interest_changes": _WALK}}]
}


def _fact_kept(events, t: PlanTurn, user_text: str, fact: str, status: str, lang: str = "ja") -> None:
    (p,) = only(events, "plan")
    assert p["status"] == status
    (rep,) = only(events, "answer_replace")
    question = plan_answer_text(t.latest, user_text, get_planning_data(), lang)
    assert rep["text"] == question + "\n\n" + fact
    assert rep["reasons"] == ["plan_updated"]


@pytest.mark.asyncio
async def test_fact_before_need_date_is_kept(store):
    """日付の聞き返しでも先行する事実を残す"""
    t = turn()
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": FACT, **NEED_DATE_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": S044}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    _fact_kept(events, t, S044, FACT, "need_date")
    assert len(llm.seen_messages) == 2


@pytest.mark.asyncio
async def test_fact_before_need_time_is_kept(store):
    """時刻の聞き返しでも先行する事実を残す"""
    t = turn()
    user = "明日、獅子ヶ鼻湿原を一人で散策したいのですが"
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": FACT, **NEED_TIME_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": user}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    _fact_kept(events, t, user, FACT, "need_time")


@pytest.mark.asyncio
async def test_fact_held_in_grace_window_is_kept(store):
    """猶予窓（48字）に収まる短い答えも事実の段落として残す"""
    t = turn()
    short = "入山は14時までが目安です（出典: 09_獅子ヶ鼻.md）。"
    assert len(short) < Settings().stream_token_grace_chars
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": short, **NEED_DATE_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": S044}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    assert not only(events, "answer_replace")
    text = "".join(x["text"] for x in only(events, "token"))
    assert text == plan_answer_text(t.latest, S044) + "\n\n" + short


@pytest.mark.asyncio
async def test_no_search_before_plan_day_keeps_old_behaviour(store):
    """先行する検索がなければ従来の応答を保つ"""
    t = turn()
    llm = ScriptedChatModel(script=[{"preamble": FACT, **NEED_DATE_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": S044}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    (rep,) = only(events, "answer_replace")
    assert rep["text"] == plan_answer_text(t.latest, S044) and rep["reasons"] == ["plan_updated"]


@pytest.mark.asyncio
async def test_narration_only_preamble_gives_question_only(store):
    """前置きが案内だけなら聞き返しだけを返す"""
    t = turn()
    llm = ScriptedChatModel(
        script=[
            SEARCH_STEP,
            {"preamble": "それでは日程を決めてプランを組みますね。", **NEED_DATE_STEP},
            {"content": " "},
        ]
    )
    events = await collect(
        messages=[{"role": "user", "content": S044}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    assert not only(events, "answer_replace")
    text = "".join(x["text"] for x in only(events, "token"))
    assert text == plan_answer_text(t.latest, S044)


@pytest.mark.asyncio
async def test_ok_plan_discards_llm_text_even_after_search(store):
    """確定プランでは検索後も LLM の本文を破棄する"""
    t = turn()
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": FACT, **PLAN_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": MSG}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    (p,) = only(events, "plan")
    assert p["status"] == "ok"
    (rep,) = only(events, "answer_replace")
    assert rep["text"] == plan_answer_text(t.latest, MSG) and rep["reasons"] == ["plan_updated"]


@pytest.mark.asyncio
async def test_not_grounded_fact_is_dropped(store, monkeypatch):
    """根拠のない事実は残さない"""
    from app.usecases.chat_turn import answer_repair
    from app.usecases.chat_turn import sse_events as turn_events

    async def not_grounded(text, sources, **kw):
        return turn_events.FACT_NOT_GROUNDED, ["not_grounded"]

    monkeypatch.setattr(answer_repair, "repair_turn_answer", not_grounded)
    t = turn()
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": FACT, **NEED_DATE_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": S044}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=True),
    )
    (rep,) = only(events, "answer_replace")
    assert rep["text"] == plan_answer_text(t.latest, S044) and rep["reasons"] == ["plan_updated"]
    assert turn_events.FACT_NOT_GROUNDED not in rep["text"]


@pytest.mark.asyncio
async def test_fact_before_need_date_english(store):
    """英語でも日付の聞き返しに先行する事実を残す"""
    t = turn(lang="en")
    user = "I'd like to walk Shishigahana Marsh alone early in the morning"
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": FACT_EN, **NEED_DATE_STEP}, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": user}],
        llm=llm,
        store=store,
        plan_turn=t,
        settings=Settings(answer_check_enabled=False),
    )
    _fact_kept(events, t, user, FACT_EN, "need_date", lang="en")
    assert "date" in plan_answer_text(t.latest, user, get_planning_data(), "en").lower()


def test_keeps_fact_before_question_rules():
    """聞き返しの前に事実を残す条件を検証する"""
    from app.usecases.chat_turn.answer_repair import keeps_fact_before_question

    need = PlanPayload(status="need_date", plan_state=state(DAY))
    ok = shown(state(DAY))
    assert need.status == "need_date" and not need.slots
    assert ok.status == "ok" and ok.slots
    assert keeps_fact_before_question(need, ["search_knowledge", "plan_day"], "x")
    assert keeps_fact_before_question(need, ["grep_knowledge", "search_knowledge", "plan_day"], "x")
    assert not keeps_fact_before_question(need, ["plan_day", "search_knowledge"], "x")  # 検索が後
    assert not keeps_fact_before_question(need, ["plan_day"], "x")
    assert not keeps_fact_before_question(need, ["scope_note", "plan_day"], "x")
    assert not keeps_fact_before_question(need, ["grep_knowledge", "plan_day"], "  ")
    assert not keeps_fact_before_question(ok, ["grep_knowledge", "plan_day"], "x")
    assert not keeps_fact_before_question(
        need.model_copy(update={"status": "day_over"}), ["grep_knowledge", "plan_day"], "x"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("replace", [False, True])
@pytest.mark.parametrize(
    "msg,lang,hint",
    [
        (
            "泊まりはできますか？",
            "ja",
            "このシステムは日帰りのプランだけを組みます。宿泊は含めず、1日分としてご案内します",
        ),
        (
            "Can we stay overnight?",
            "en",
            "This assistant plans a single day trip. I'll plan one day and leave the overnight stay out.",
        ),
    ],
)
async def test_review_question_appends_day_trip_hint(store, monkeypatch, replace, msg, lang, hint):
    """照合後の最終回答にも説明を一度だけ付ける"""
    from app.usecases import chat_turn
    from app.usecases.chat_turn import answer_repair, caveat_notes

    async def repair(*args, **kwargs):
        return ("Checked fact.", ["assertion"]) if replace else None

    monkeypatch.setattr(answer_repair, "repair_turn_answer", repair)
    monkeypatch.setattr(caveat_notes, "caveats_apply", lambda *args: True)
    monkeypatch.setattr(caveat_notes, "caveat_block", lambda *args: "Safety caveat.")
    st, p = _shown_turn()
    t = turn(lang=lang)
    llm = ScriptedChatModel(script=[Q_STEP, {"content": "Original fact."}])
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=t,
        settings=Settings(answer_check_enabled=True, caveats_enabled=True),
    )
    assert t.question is True and t.hints == [hint]
    assert not only(events, "plan")
    replacements = only(events, "answer_replace")
    text = replacements[-1]["text"] if replacements else "".join(event["text"] for event in only(events, "token"))
    assert text == ("Checked fact." if replace else "Original fact.") + "\n\nSafety caveat.\n\n" + hint
    assert text.count(hint) == 1
    assert kinds(events)[-1] == "done"
    if replace:
        assert kinds(events)[-2] == "answer_replace"


@pytest.mark.asyncio
async def test_dated_trip_first_binding_forces_plan_day(store):
    """検索を選ぶ台本でも初回束縛は plan_day 指定"""
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(
        messages=[{"role": "user", "content": "Can we go on the 25th?"}], llm=llm, store=store, plan_turn=turn()
    )
    assert llm.seen_tool_choice[0] == {
        "type": "function",
        "function": {"name": "plan_day"},
    }
    assert llm.seen_tool_choice[1] is None


@pytest.mark.asyncio
async def test_shown_plan_does_not_consult_plan_first_detector(store, monkeypatch):
    """表示中のプランがあれば既存経路を保つ"""

    def unexpected(_):
        raise AssertionError("表示済みプランでは日時付き旅行判定を呼ばない")

    monkeypatch.setattr("app.usecases.chat_turn.model_choice.wants_plan_first", unexpected)
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(
        messages=[{"role": "user", "content": "Can we go on the 25th?"}],
        llm=llm,
        store=store,
        plan_turn=turn(plan_payload=shown(state(DAY))),
    )
    assert llm.seen_tool_choice[0]["function"]["name"] == "plan_day"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "msg,date_text,label",
    [
        ("やっぱり再来週にする", "再来週", "再来週"),
        ("11月中旬にしたい", "11月中旬", "11月中旬"),
        ("やっぱり10月下旬に行きたい", "10月下旬", "10月下旬"),
        ("Actually, mid November would be better", "mid November", "mid November"),
    ],
)
async def test_vague_other_period_resets_the_date_and_asks(store, msg, date_text, label):
    """表示中のプランと重ならない幅のある期間（再来週・11月中旬）が言われ、1日に解けないときは、表示中のプランと日付・固定は変えず、期間の中の候補日を選ぶ問いとして出す。来週（10/12〜18）は 10/18 を含むので対象外"""
    st, p = _pinned_shown()
    step = {"tool_calls": [{"name": "plan_day", "id": "call_d", "args": {"date_text": date_text}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": msg}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    (ev,) = only(events, "plan")
    assert ev["status"] == "ok" and ev["date"] == DAY.isoformat() and ev["slots"]
    assert (
        ev["suggest_new_conversation"] is False and ev["plan_state"]["pinned"] == st.model_dump(mode="json")["pinned"]
    )
    assert ev["plan_state"]["conditions"]["visit_date"]["status"] != "unknown"
    q = ev["question"]
    assert q["key"] == "visit_date" and all(
        o["action"]["value"] > DAY.isoformat() for o in q["options"] if o["action"]["kind"] == "set_condition"
    )
    assert label.lower() in ev["change_note"].lower()  # 英語の期間名は find_period が小文字にする


@pytest.mark.asyncio
async def test_vague_period_question_keeps_the_plan(store):
    """「再来週は雨ですか？」は質問：日付を未定に戻さない（組み直さない）。"""
    st, p = _pinned_shown()
    t = turn(plan_state=st, plan_payload=p, user_text="再来週は雨ですか？")
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    q = await run_plan_day(PlanDayArgs(date_text="再来週"), t)
    assert q.status == "ok" and q.date == DAY and q.plan_state.pinned == st.pinned


@pytest.mark.asyncio
async def test_vague_period_with_additive_cue_suggests_a_new_conversation(store):
    """「再来週のプランも作って」は追加の相談：表示中のプランは変えず、新しい相談を勧める。"""
    st, p = _pinned_shown()
    step = {"tool_calls": [{"name": "plan_day", "id": "call_d", "args": {"date_text": "再来週"}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(
        messages=[{"role": "user", "content": "再来週のプランも作って"}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=p,
        plan_turn=turn(),
    )
    (ev,) = only(events, "plan")
    assert ev["suggest_new_conversation"] is True and ev["date"] == DAY.isoformat()


@pytest.mark.parametrize(
    "text,expected",
    [
        ("from 2 pm", True),
        ("14時から", True),
        ("午後2時に出発", True),
        ("2時からでお願いします", True),
        ("From 2 pm, please", True),
        ("14時のバスは何時ですか？", False),
        ("明日は14時から晴れますか", False),
        ("14時に着く電車で行きたい", False),
        ("2時間歩きたい", False),
        ("温泉に行きたい", False),
    ],
)
def test_looks_like_time_proposal(text, expected):
    from app.usecases.planning.core.dates import sun_times
    from app.usecases.planning.read.date_proposals import looks_like_time_proposal

    assert looks_like_time_proposal(text, sun_times(DAY)) is expected


@pytest.mark.asyncio
async def test_time_proposal_without_start_text_sets_the_start(store):
    """「from 2 pm」に LLM が start_text を入れなくても、出発を 14:00 にする。"""
    st, p = _shown_turn()
    t = turn(plan_state=st, plan_payload=p, user_text="from 2 pm")
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    q = await run_plan_day(PlanDayArgs(), t)
    assert q.plan_state.conditions.start_time.value == 840
    assert q.plan_state.conditions.start_time.status == "confirmed"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("明日、子どもと滝を見に行きたい。10時から", "elementary_low"),
        ("明日、子供と滝を見に行きたい", "elementary_low"),
        ("娘と温泉に行きたい", "elementary_low"),
        ("小学生の息子と", "elementary_low"),
        ("中学生の子と登山", "junior_high_plus"),
        ("幼児を連れて", "preschool"),
        ("子ども抜きで夫婦で", "none"),
        ("子どもは留守番なので大人だけで", "none"),
        ("夫婦で温泉に行きたい", "none"),
    ],
)
def test_japanese_child_words_infer_the_youngest(text, expected):
    from app.schemas.plan import PlanState
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    a = apply_args(
        PlanDayArgs(),
        PlanState(),
        text,
        DAY,
        get_planning_data(),
        now_minutes=600,
        date_from_text=True,
        time_from_text=True,
        lang="ja",
    )
    c = a.state.conditions
    assert c.youngest.value == expected
    if expected != "none":
        # 幼児・赤ちゃんの語は既存の安全の語で「確定」になる（未就学は判定が強い）。ほかは推定
        assert c.youngest.status == ("confirmed" if expected == "preschool" else "inferred")
        assert c.party_size.value >= 2


@pytest.mark.asyncio
async def test_first_plan_reads_the_time_phrase_when_the_llm_omits_start_text(store):
    """最初のプランの発話に時刻があり LLM が start_text を入れなくても、出発を読む（「from 10 am」が落ちた例）。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    t = turn(plan_state=state(DAY), plan_payload=None, user_text="Tomorrow, just me and my wife, from 10 am")
    q = await run_plan_day(PlanDayArgs(date_text="Tomorrow"), t)
    assert q.plan_state.conditions.start_time.value == 600
    assert q.plan_state.conditions.youngest.value == "none"


@pytest.mark.asyncio
async def test_ask_only_returns_shown_plan_and_changes_nothing():
    from app.usecases.planning.core.turn_args import InterestChange, PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    t = PlanTurn(user_text="明日18時から", now=NOW, weather=fair(TOMORROW))
    await run_plan_day(PlanDayArgs(date_text="明日"), t)
    assert t.latest.status == "need_time"  # 18時は遅すぎるため、出発時刻を答えてプランを用意する
    t.user_text = "午前10時から"
    await run_plan_day(PlanDayArgs(start_text="午前10時から"), t)
    shown = t.latest
    assert shown.status == "ok"
    before = shown.model_dump()
    t2 = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown,
        user_text="静かな所が好き。駐車場はありますか？",
        now=NOW,
        weather=fair(TOMORROW),
        ask_only=True,
    )
    out = await run_plan_day(
        PlanDayArgs(
            interest_changes=[
                InterestChange(tag="wetland_forest", direction="like", strength="strong", evidence="静かな所が好き")
            ]
        ),
        t2,
    )
    assert out is shown and t2.question is True and t2.payloads == []
    assert t2.hints == []
    assert t2.current_state().model_dump() == shown.plan_state.model_dump()
    assert shown.model_dump() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("has_payload", [False, True])
async def test_ask_only_is_ignored_without_an_ok_plan(has_payload):
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    q = plan(state(TOMORROW), NOW, fair(TOMORROW), data=get_planning_data())
    assert q.status == "need_time"
    t = PlanTurn(
        plan_state=q.plan_state if has_payload else None,
        plan_payload=q if has_payload else None,
        user_text="明日午後からで",
        now=NOW,
        weather=fair(TOMORROW),
        ask_only=True,
    )
    out = await run_plan_day(PlanDayArgs(date_text="明日", start_text="午後から"), t)
    assert out.status == "ok" and t.payloads == [out] and t.question is False


def test_router_ask_only_turn_adds_no_snapshot(chat_client, store_mototaki):
    import asyncio

    client, repos, box = chat_client
    box["store"] = store_mototaki
    # 好みを変更する引数があっても、質問モードなら学習・組み直しをしない。
    change = {
        "tool_calls": [
            {
                "name": "plan_day",
                "id": "call_q",
                "args": {
                    "interest_changes": [
                        {
                            "tag": "wetland_forest",
                            "direction": "like",
                            "strength": "strong",
                            "evidence": "静かな所が好き",
                        }
                    ],
                },
            }
        ]
    }
    box["llm"] = ScriptedChatModel(script=[PLAN_STEP, change, MOTOTAKI_STEP, {"content": MOTOTAKI_ANSWER}])
    res = client.post("/chat", json={"message": MSG})
    cid = int(res.headers["x-conversation-id"])
    assert "plan" in [n for n, _ in _sse(res.text)]
    before = client.get(f"/conversations/{cid}").json()
    snapshots = asyncio.run(repos.list_snapshots(cid))
    res = client.post(
        "/chat", json={"conversation_id": cid, "message": "静かな所が好き。元滝の駐車場は？", "ask_only": True}
    )
    assert res.status_code == 200
    assert "plan" not in [n for n, _ in _sse(res.text)]
    after = client.get(f"/conversations/{cid}").json()
    assert after["snapshot_id"] == before["snapshot_id"]
    assert len(asyncio.run(repos.list_snapshots(cid))) == len(snapshots) == 1
