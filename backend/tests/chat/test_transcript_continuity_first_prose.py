"""Transcript continuity and first plan prose, without HTTP or external I/O."""

import asyncio
import re

import pytest

from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanAction, PlanPayload, Question
from app.usecases.backends.llm_profile import message_meta
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import pending_question_text, plan_answer_text
from app.usecases.records import conversations, plan_action, snapshot_store, turn_prep
from tests.planning.intake.test_experience_step import DAY, NOW, D, decision, liked
from tests.support.planning_fakes import fair, state


@pytest.mark.parametrize("status", ["need_date", "need_time", "day_over", "need_experience", "ok"])
def test_pending_question_text(status):
    p = PlanPayload(
        status=status,
        plan_state=state(None),
        notes=["行く日を教えてください"],
        question=Question(key="party_size", text="何人ですか？", options=[]),
    )
    assert pending_question_text(p) == (p.question.text if status in ("ok", "need_experience") else plan_answer_text(p))
    p.status = "ok"
    p.question = None
    assert pending_question_text(p) is None


def test_question_dedupe_and_prepare_order():
    async def check():
        r = MemoryRepos()
        u = await r.create_user("review", "User", "ja")
        c = await r.create_conversation(u.id, "Trip")
        p = PlanPayload(status="need_date", plan_state=state(None), notes=["元滝ですね。行く日を教えてください"])
        await snapshot_store.save_snapshot(r, u.id, c.id, p, "chat", None, None)
        prep = await turn_prep.prepare_turn(r, u, c.id, "明日", NOW)
        rows = await r.list_messages(c.id)
        assert [m.role for m in rows] == ["assistant", "user"]
        assert prep.question_message == rows[0].content
        assert rows[0].meta == {"kind": "plan_question", **message_meta()}
        await r.add_message(c.id, "assistant", plan_answer_text(p).rstrip("。."), {})
        assert await turn_prep.persist_pending_question(r, c.id, p, "ja") is None

    asyncio.run(check())


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_action_messages_and_order(monkeypatch, lang):
    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY), action, data=D, lang=lang)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def check():
        r = MemoryRepos()
        u = await r.create_user("review", "User", lang)
        c = await r.create_conversation(u.id, "Trip")
        st = state(DAY, start_time=600)
        p = PlanPayload(status="need_time", plan_state=st)
        await snapshot_store.save_snapshot(r, u.id, c.id, p, "chat", None, None)
        result = await plan_action.apply_plan_action(r, u, c.id, None, NOW, lang=lang, answer="10:00")
        assert result.question_message == pending_question_text(p, lang)
        assert result.reply_message == plan_answer_text(result.payload, lang=lang)
        rows = await r.list_messages(c.id)
        assert [m.role for m in rows] == ["assistant", "user", "assistant"]
        assert [m.meta["kind"] for m in rows] == ["plan_question", "plan_note", "plan_reply"]
        assert rows[1].meta["answer"] == "10:00"
        spans = rows[2].meta["highlights"]
        assert [h.model_dump() for h in result.reply_highlights] == spans
        assert rows[2].meta["highlight_count"] == len(spans)
        assert spans and spans[0]["kind"] == "plan"
        assert all(rows[2].content[h["start"] : h["end"]] == h["text"] for h in spans)

    asyncio.run(check())


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("kind", ["focus", "interest", "quote", "plain"])
def test_natural_first_sentence(lang, kind):
    st = liked("water") if kind in ("interest", "quote") else state(DAY)
    st.conditions.start_time.value = 630
    st.conditions.start_time.status = "confirmed"
    if kind == "quote":
        st.interests["water"].evidence = "滝を見に行きたい" if lang == "ja" else "I want to see waterfalls"
        st.said.append(st.interests["water"].evidence)  # この会話で言った語句だけ引く
    if kind == "focus":
        aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
        from app.usecases.planning.apply.preferences import apply_action

        st = apply_action(
            st,
            PlanAction(kind="set_condition", key="focus", value=aid),
            today=NOW.date(),
            data=D,
            current_area=None,
            current_slots={},
        ).state
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    text = plan_answer_text(p, data=D, lang=lang)
    assert ("10時30分から" if lang == "ja" else " from 10:30") in text
    assert not re.search("ありそう|may be interested|中心にしました|The day centres", text)
    if kind in ("focus", "interest", "quote"):
        assert (
            "を中心に" in text if lang == "ja" else not re.search("[\u3040-\u30ff\u4e00-\u9fff]", text)
        )  # 英語に日本語の体験名を入れない
    if kind == "quote":
        assert (
            "『滝を見に行きたい』とのことなので、" if lang == "ja" else "You mentioned “I want to see waterfalls”, so"
        ) in text
    if kind == "interest":
        assert ("がお好きと伺ったので、" if lang == "ja" else "Since you like") not in text
    st.conditions.start_time.status = "default"
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    assert ("10時30分から" if lang == "ja" else " from 10:30") not in plan_answer_text(p, data=D, lang=lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_warm_header_and_card(lang):
    d = decision(liked("food", "onsen"), lang=lang)
    assert ("がお好きと伺ったので" if lang == "ja" else "Since you like") not in d.question.text
    for option in d.question.options:
        assert not re.search("ありそう|may be interested", option.detail or "")
        if option.activity_id:
            a = D.activities[option.activity_id]
            if a.primary_tag in ("food", "onsen") or a.secondary_tag in ("food", "onsen"):
                # 理由の1文（reason）が作れた札は detail を出さない
                assert option.reason or ("がお好きな方に" if lang == "ja" else " lovers") in option.detail


def test_first_after_pending_drops_condition_changes():
    async def check():
        p = PlanPayload(status="need_time", plan_state=state(DAY))
        t = PlanTurn(plan_state=p.plan_state, plan_payload=p, user_text="10時から", now=NOW, weather=fair(DAY))
        result = await run_plan_day(PlanDayArgs(), t)
        assert result.status == "ok"
        assert "にしました" not in (result.change_note or "")

    asyncio.run(check())


@pytest.mark.parametrize("text", [None, "行く日を教えてください。"])
def test_turn_event_carries_inserted_question(monkeypatch, text):
    from app.core.settings import Settings
    from app.routers import chat

    async def empty_stream(*args, **kwargs):
        if False:
            yield None

    monkeypatch.setattr(chat, "stream_chat_turn", empty_stream)

    async def check():
        r = MemoryRepos()
        u = await r.create_user("sse-review", "User", "ja")
        prep = await turn_prep.prepare_turn(r, u, None, "明日", NOW)
        prep.question_message = text
        stream = chat._sse_stream(r, prep, Settings())
        import json

        frame = await anext(stream)
        data = json.loads(frame.split("data: ", 1)[1])
        # 問いを残さなかったターンは従来どおり user_message_id だけ
        assert data == (
            {"user_message_id": prep.user_message_id, "question_message": text}
            if text
            else {"user_message_id": prep.user_message_id}
        )
        await stream.aclose()

    asyncio.run(check())


def test_no_answer_action_does_not_persist_question_or_reply(monkeypatch):
    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY), action, data=D)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def check():
        r = MemoryRepos()
        u = await r.create_user("no-answer", "User", "ja")
        c = await r.create_conversation(u.id, "Trip")
        p = PlanPayload(status="need_time", plan_state=state(DAY, start_time=600))
        await snapshot_store.save_snapshot(r, u.id, c.id, p, "chat", None, None)
        result = await plan_action.apply_plan_action(r, u, c.id, None, NOW)
        assert result.question_message is None and result.reply_message is None
        assert not any(m.meta.get("kind") in ("plan_question", "plan_reply") for m in await r.list_messages(c.id))

    asyncio.run(check())
