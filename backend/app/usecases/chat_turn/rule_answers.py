"""LLM を呼ばずに、規則と定型でコードだけで返す段（履歴を読む前）。

好みの採用・表示中プランへの答え・地域や雨の組み直し・定型の案内・カタログ・移動時間・プランの理由など。
各段は `async def stage(ctx) -> AsyncIterator[dict]` で、イベントを返した段でターンが終わる
（entry.run_stages が止める）。何も返さなければ次の段へ進む。
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.schemas.chat import TokenEvent
from app.usecases.answers import catalog_answers
from app.usecases.answers.consultation_answers import (
    area_help_answer,
    preference_answer,
    rain_plan_answer,
    rebuild_areas,
    shown_plan_answer,
)
from app.usecases.answers.highlights import compute_highlights
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.sse_events import done_event, sse_event
from app.usecases.dialogue.question_intent import area_change_request, explicit_plan_request, rain_change_request, topic
from app.usecases.dialogue.question_writer import plan_event_data
from app.usecases.geo.travel_estimate import known_route_answer, live_route_answer, travel_estimate_answer
from app.usecases.lang import answer_language
from app.usecases.planning.core.dates import JST, find_date_phrases
from app.usecases.planning.read import edit_request as edit_read
from app.usecases.planning.read.area_mentions import area_mentions
from app.usecases.planning.run import engine
from app.usecases.planning.run.engine import rebuild_for_direction
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.preference_feedback import read_preferences, rebuild_preferences
from app.usecases.planning.run.shown_plan_replies import strip_filler, strip_reaction
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.planning.write.previous_plan import recall_answer, reuse_requested, reuse_state
from app.usecases.planning.write.why_plan import why_plan_answer
from app.usecases.proposals import comparison_answer


async def adopt_preferences(ctx: TurnContext) -> AsyncIterator[dict]:
    """「あまり歩きたくない」のような好みの発話を、プランの組み直しとして採る。"""
    turn, settings = ctx.turn, ctx.settings
    if ctx.preference_keys:
        payload = rebuild_preferences(turn, ctx.preference_keys, get_planning_data(settings))
        yield {
            "event": "preference_adopted",
            "data": dict(keys=ctx.preference_keys, source="rule" if read_preferences(turn.user_text) else "llm"),
        }
        yield {"event": "plan", "data": plan_event_data(payload)}
        yield sse_event("token", TokenEvent(text=payload.change_note or ""))
        # 好みへの返答も、変えた内容の文に黄色の強調を付ける（ほかの返答と同じ規則）
        yield done_event(
            highlights=compute_highlights(
                payload.change_note or "", turn.user_text, lang=turn.lang, plan_mode=True, plan_payload=payload
            )
        )


async def answer_from_shown_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """表示中のプランについての質問に、プランの中身から答える（確認の plan を添えることもある）。"""
    turn, settings = ctx.turn, ctx.settings
    reply, confirmation = shown_plan_answer(turn, get_planning_data(settings), settings)
    if reply:
        if confirmation:
            turn.payloads.append(confirmation)
            yield {"event": "plan", "data": plan_event_data(confirmation)}
        yield sse_event(
            "token", TokenEvent(text=ctx.pending_answer_text(reply))
        )  # 質問待ちのカードがあれば、その問いを続ける
        yield done_event()


async def apply_area_request(ctx: TurnContext) -> AsyncIterator[dict]:
    """「〇〇エリアにして」でプランを組み直す。プランが無いときは、言われた地域を条件に入れるだけ。"""
    turn, settings = ctx.turn, ctx.settings
    area_data = get_planning_data(settings)
    selected_areas = area_change_request(turn.user_text, area_data)
    if not ctx.force_question and turn.plan_payload and turn.plan_payload.status == "ok" and selected_areas is not None:
        payload = rebuild_areas(turn, selected_areas, area_data)
        yield {"event": "plan", "data": plan_event_data(payload)}
        # rebuild_areas は change_note を必ず付ける。万一 None なら、元と同じく TokenEvent の検証で落とす
        yield sse_event("token", TokenEvent.model_validate({"text": payload.change_note}))
        yield done_event()
        return
    if not ctx.force_question and turn.plan_payload is None and explicit_plan_request(turn.user_text):
        areas = area_mentions(turn.user_text, area_data)
        if areas:
            turn.plan_state = turn.current_state()
            turn.plan_state.conditions.areas.value = areas
            turn.plan_state.conditions.areas.status = "confirmed"


async def answer_area_help(ctx: TurnContext) -> AsyncIterator[dict]:
    """エリアの選び方の相談に定型で答える。"""
    area_help = area_help_answer(ctx.turn.user_text)
    if area_help:
        yield sse_event("token", TokenEvent(text=ctx.pending_answer_text(area_help)))
        yield done_event()


async def answer_about_agent(ctx: TurnContext) -> AsyncIterator[dict]:
    """「他の AI との違いは？」に定型で答える。"""
    turn = ctx.turn
    if topic(turn.user_text, "ai_names") and topic(turn.user_text, "difference"):
        text = (
            "I build day trips using Chokai Quasi-National Park materials, Japan Meteorological Agency forecasts, road travel times, and facility opening seasons. I remember your preferences from our conversation and use them in the next suggestion."
            if answer_language(turn.user_text) == "en"
            else "鳥海国定公園の資料や気象庁の予報、道路の所要時間、施設の営業期間をもとに、日帰りの案を組みます。会話から好みを覚えて、次の案に生かします。"
        )
        yield sse_event("token", TokenEvent(text=ctx.pending_answer_text(text)))
        yield done_event()


async def rebuild_for_rain(ctx: TurnContext) -> AsyncIterator[dict]:
    """「雨なら？」で、表示中のプランを雨の日向けに組み直す。"""
    turn, settings = ctx.turn, ctx.settings
    shown = turn.plan_payload
    if (
        not ctx.force_question
        and shown
        and shown.status == "ok"
        and rain_change_request(turn.user_text)
        # 雨の頼みに別の日が一緒に言われたら（「日付を8月21日に変えて。雨でもいいよ」）、雨だけで組み直して日付を黙って落とさず、通常の経路で一緒に読む
        and not any(
            d is None or d != shown.date
            for _, d in find_date_phrases(turn.user_text, (turn.now or datetime.now(JST)).date(), shown.date)
        )
    ):
        payload = rebuild_for_direction(
            turn.plan_payload,
            "rain",
            turn.now or datetime.now(JST),
            turn.weather,
            get_planning_data(settings),
            turn.lang,
        )
        turn.payloads.append(payload)
        yield {"event": "plan", "data": plan_event_data(payload)}
        yield sse_event("token", TokenEvent(text=payload.change_note or plan_answer_text(payload, lang=turn.lang)))
        yield done_event()


async def apply_light_meal(ctx: TurnContext) -> AsyncIterator[dict]:
    """「お昼は軽めに」だけの依頼を、昼食の編集としてそのまま適用する。"""
    turn, settings = ctx.turn, ctx.settings
    if (
        not ctx.force_question
        and turn.plan_payload
        and turn.plan_payload.status == "ok"
        and topic(turn.user_text, "light_meal")
    ):
        ops = edit_read.ops_from_text(turn.user_text, turn)
        if len(ops) == 1 and ops[0].op == "set_lunch" and ops[0].kind == "light":
            payload = run_plan_edit(ops, turn, settings=settings)
            turn.payloads.append(payload)
            yield {"event": "plan", "data": plan_event_data(payload)}
            yield sse_event("token", TokenEvent(text=payload.change_note))
            yield done_event()


async def answer_direct_question(ctx: TurnContext) -> AsyncIterator[dict]:
    """出典・好みの確認・雨の日の案など、規則で書ける答えを返す。"""
    turn, settings = ctx.turn, ctx.settings
    direct = None
    if topic(turn.user_text, "sources") and (
        topic(turn.user_text, "self")
        or re.search(r"出典|情報源|根拠|基づ|情報.*(?:もと|元)|データ.*どこ", turn.user_text)
    ):
        direct = (
            "鳥海国定公園の自治体・観光協会などの公開情報をもとにまとめた資料を使っています。"
            "天気は気象庁の予報、移動時間は道路地図（OpenStreetMap）の経路の距離から出した目安です。"
        )
    if direct and answer_language(turn.user_text) == "en":
        direct = "I use public information from local authorities and tourism associations around Chokai Quasi-National Park, Japan Meteorological Agency forecasts, and road-distance estimates from OpenStreetMap."
    direct = direct or preference_answer(turn, get_planning_data(settings))
    direct = direct or rain_plan_answer(turn.user_text, turn.plan_payload, get_planning_data(settings), turn.lang)
    if direct:
        yield sse_event("token", TokenEvent(text=ctx.pending_answer_text(direct)))
        yield done_event()


def strip_leading_filler(ctx: TurnContext) -> None:
    """先頭の相づち（「ふーん。お昼はどこ？」）は前置きにせず、続く問いを読む。"""
    stripped = strip_filler(ctx.turn.user_text)
    if stripped != ctx.turn.user_text:
        ctx.set_user_text(stripped)


def strip_leading_reaction(ctx: TurnContext) -> None:
    """「楽しそう、お昼は軽くして」「いいですね、出発を10時にして」：先頭の相づち・感想は頼みの前置きにせず、続く頼みを普通の頼みとして読む。"""
    stripped = strip_reaction(ctx.turn.user_text)
    if stripped != ctx.turn.user_text:
        ctx.set_user_text(stripped)


async def answer_from_catalog(ctx: TurnContext) -> AsyncIterator[dict]:
    """施設のカタログ（種類・営業）から答える。"""
    catalog = catalog_answers.catalog_answer(ctx.turn, get_planning_data(ctx.settings))
    if catalog:
        yield sse_event("token", TokenEvent(text=ctx.pending_answer_text(catalog)))
        yield done_event()


async def recall_previous_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """「前のプランは？」に、前回のプランから答える。"""
    turn = ctx.turn
    recalled = recall_answer(turn.user_text, turn.previous_plan, turn.lang)
    if recalled:
        yield sse_event("token", TokenEvent(text=recalled))
        yield done_event()


async def reuse_previous_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """「前と同じで」で、前回のプランを元に組み直す（前回が無ければふつうに組む）。"""
    turn, settings = ctx.turn, ctx.settings
    if not ctx.force_question and reuse_requested(turn.user_text):
        now = turn.now or datetime.now(JST)
        state = turn.current_state().model_copy(deep=True)
        if turn.previous_plan:
            state = reuse_state(turn.previous_plan, state, turn.user_text, now.date(), turn.lang)
        else:
            state.intake = settings.intake_questions
        payload = (
            engine.plan(state, now, turn.weather, data=get_planning_data(settings), lang=turn.lang)
            if turn.weather is not None
            else await engine.build_plan(state, now=now, settings=settings, lang=turn.lang)
        )
        if not turn.previous_plan:
            payload.change_note = (
                "I couldn’t find your last plan. Let’s make a plan as usual."
                if turn.lang == "en"
                else "前回のプランが見つかりません。ふつうに組みますね"
            )
        turn.payloads.append(payload)
        yield {"event": "plan", "data": plan_event_data(payload)}
        yield sse_event("token", TokenEvent(text=payload.change_note or plan_answer_text(payload, lang=turn.lang)))
        yield done_event()


async def answer_travel_time(ctx: TurnContext) -> AsyncIterator[dict]:
    """移動時間の問いに、既知の経路か道路距離の目安で答える。"""
    turn, settings = ctx.turn, ctx.settings
    travel_answer = (
        travel_estimate_answer(turn.user_text, turn.lang)
        or known_route_answer(turn.user_text, get_planning_data(settings))
        or await live_route_answer(turn.user_text, get_planning_data(settings), settings)
    )
    if travel_answer:
        yield sse_event("token", TokenEvent(text=travel_answer))
        yield done_event()


async def explain_shown_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """表示中のプランの「なぜこの順？」や案どうしの比較に答える。"""
    turn = ctx.turn
    if turn.plan_payload is not None:
        explanation = why_plan_answer(turn.user_text, turn.plan_payload, turn.lang)
        if explanation:
            yield sse_event("token", TokenEvent(text=explanation))
            yield done_event()
            return
        comparison = comparison_answer(
            turn.user_text, turn.plan_payload.comparison_proposals, turn.plan_payload.proposal_no, turn.lang
        )
        if comparison:
            yield sse_event("token", TokenEvent(text=comparison))
            yield done_event()
