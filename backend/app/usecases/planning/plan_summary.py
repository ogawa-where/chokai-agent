"""LLM に返すプランの要約（1,500字以内）と、会話に差し込む今のプランの一節。
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from app.catalog.activity_store import PlanningData, get_planning_data
from app.clients.jma_client import fetch_weather_context
from app.core.settings import Settings, get_settings
from app.schemas.plan import PlanPayload, PlanState
from app.schemas.weather import WeatherContext
from app.usecases.i18n import t as tr
from app.usecases.planning.answer_text import SLOT_JA, _slot_sentences
from app.usecases.planning.date_proposals import day_over_is_today
from app.usecases.planning.dates import JST, md_label
from app.usecases.planning.engine import plan
from app.usecases.planning.why_plan import why_plan_answer
from app.usecases.prompts.plan import (
    INSTRUCTION_DAY_OVER,
    INSTRUCTION_DAY_OVER_LATE,
    INSTRUCTION_NEED_DATE,
    INSTRUCTION_NEED_EXPERIENCE,
    INSTRUCTION_NEED_TIME,
    INSTRUCTION_OK,
    INSTRUCTION_QUESTION,
)
from app.usecases.proposals import comparison_answer
from app.usecases.travel_estimate import travel_estimate_answer

SUMMARY_MAX_CHARS = 1500


PLAN_BLOCK_MAX_CHARS = 600


def _grouped_slots(p: PlanPayload) -> str:
    groups: dict[str, list[str]] = {}
    for s in p.slots:
        title = (s.start + " " if s.start else "") + s.title
        if s.lunch and s.lunch.experience:
            title += "（" + s.lunch.experience + "）"
        groups.setdefault(s.slot, []).append(title)
    return "／".join(f"{SLOT_JA.get(k, k)}: {'・'.join(v)}" for k, v in groups.items())


def summarize_payload(p: PlanPayload, limit: int = SUMMARY_MAX_CHARS, lang: str = "ja",
                      previous: PlanPayload | None = None) -> str:
    """LLM に返す要約。カードの全体は送らない（文脈の予算）。

    本文はコードが書くので、ここに載せるのは「何を組んだか」の骨組みだけ（日付・地域・枠の体験名・
    前提）。入れなかった体験の理由は載せない（LLM が言い換えて誤った：ライブ試験）。
    """
    if previous is not None and previous.status == "ok" and p.status == "ok":
        # Tools return their summary before the router persists the snapshot.
        # Use the same activity-set rule so the LLM sees the upcoming number.
        p.other_proposals = list(previous.other_proposals)
        ids = lambda plan: {s.activity_id for s in plan.slots if s.activity_id}
        if ids(p) == ids(previous):
            p.proposal_no = previous.proposal_no
        else:
            p.proposal_no = max([previous.proposal_no, *[r["proposal_no"] for r in p.other_proposals]]) + 1
            p.other_proposals.append({"proposal_no": previous.proposal_no,
                                      "activities": [s.title for s in previous.slots if s.activity_id]})
    if lang == "en":
        rows = []
        for row in sorted(p.slots, key=lambda x: tuple(map(int, x.start.split(":"))) if x.start else (99, 99)):
            title = row.title
            if re.search(r"[ぁ-ゖァ-ヺ一-龯]", title):
                title = row.experience or row.activity_id or "Lunch and rest"
            detail = row.lunch.experience if row.lunch else None
            rows.append([row.start, row.slot, title, detail])
        out = {"status": p.status, "proposal_no": p.proposal_no, "other_proposals": p.other_proposals, "date": str(p.date) if p.date else None, "rows": rows,
               "instruction": "The system displays the itinerary. Answer only the requested facts."}
        text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        while len(text) > limit and any(len(r[2]) > 12 or len(r[3] or "") > 12 for r in rows):
            longest = max(((r, i) for r in rows for i in (2, 3)), key=lambda x: len(x[0][x[1]] or ""))
            row, index = longest
            row[index] = row[index][:-8]
            text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        return text[:limit]
    if p.status in ("need_experience", "need_question"):
        return json.dumps({"status": p.status, "options": [o.label for o in p.question.options] if p.question else [],
                           "instruction": INSTRUCTION_NEED_EXPERIENCE}, ensure_ascii=False)[:limit]
    if p.status == "need_time":
        out = {"status": p.status, "date": md_label(p.date) if p.date else None,
               "time_chips": [c.label for c in p.time_chips], "instruction": INSTRUCTION_NEED_TIME}
        return json.dumps(out, ensure_ascii=False)[:limit]
    if p.status in ("need_date", "day_over"):
        out = {"status": p.status, "date_chips": [c.label for c in p.date_chips],
               "instruction": INSTRUCTION_NEED_DATE if p.status == "need_date"
               else INSTRUCTION_DAY_OVER if day_over_is_today(p) else INSTRUCTION_DAY_OVER_LATE}
        return json.dumps(out, ensure_ascii=False)[:limit]
    assumptions = [f"{a.label}:{a.value_label}{'(仮)' if a.inferred else ''}"
                   for a in p.assumptions if a.key != "visit_date"]
    out: dict = {
        "status": p.status,
        "date": f"{md_label(p.date)}" if p.date else None,
        "area": p.area.name if p.area else None,
        "assumptions": assumptions,
        "slots": [{"slot": SLOT_JA.get(s.slot, s.slot), "title": s.title, "start": s.start, "kind": s.kind, **({"experience": s.lunch.experience} if s.lunch and s.lunch.experience else {})} for s in p.slots],
        # 画面には出さない（2026-11-03）。聞かれたときに理由を答えられるよう、理由も渡す
        "excluded": [{"title": e.title, "reason": e.reason.text} for e in p.excluded],
        "proposal_no": p.proposal_no,
        "other_proposals": p.other_proposals,
        "instruction": INSTRUCTION_OK,
    }
    text = json.dumps(out, ensure_ascii=False)
    for cut in ("excluded", "assumptions"):
        if len(text) <= limit:
            break
        out.pop(cut, None)
        text = json.dumps(out, ensure_ascii=False)
    return text[:limit]


def question_summary(p: PlanPayload, data: PlanningData | None = None, lang: str = "ja", user_text: str = "") -> str:
    """質問のターンで plan_day が返す結果（§5.3）：保存済みのプランの要約と、検索して答える指示。"""
    answer = travel_estimate_answer(user_text, lang)
    if answer:
        return json.dumps({"status": "unchanged", "answer": answer}, ensure_ascii=False)
    data = data if data is not None else get_planning_data()
    explanation = why_plan_answer(user_text, p, lang)
    if explanation:
        return json.dumps({"status": "unchanged", "answer": explanation}, ensure_ascii=False)
    comparison = comparison_answer(user_text, p.comparison_proposals, p.proposal_no, lang)
    if comparison:
        return json.dumps({"status": "unchanged", "answer": comparison}, ensure_ascii=False)
    out = {"status": "unchanged", "proposal_no": p.proposal_no, "other_proposals": p.other_proposals, "current_plan": plan_block_text(p, p.plan_state, data, lang),
           "instruction": INSTRUCTION_QUESTION}
    return json.dumps(out, ensure_ascii=False)


def plan_block_text(p: PlanPayload, state: PlanState, data: PlanningData, lang: str = "ja") -> str:
    if p.status == "ok":
        # The conversation summary is also used before any tool is called.
        context = json.dumps({"proposal_no": p.proposal_no, "other_proposals": p.other_proposals}, ensure_ascii=False, separators=(",", ":"))
    else:
        context = ""
    if p.status in ("need_experience", "need_question"):
        return tr("experience.block", lang, options=(" / " if lang == "en" else "／").join(
            o.label for o in p.question.options) if p.question else "")
    if lang == "en":
        lines = [f"Current plan: {p.status}; {p.date}", context]
        if p.change_note:
            lines.append(p.change_note)
        lines.extend(_slot_sentences(p, lang))
        return "\n".join(lines)[:PLAN_BLOCK_MAX_CHARS]
    lines = ["## 現在のプラン（利用者の画面に表示中）", context]
    if p.status == "day_over" and day_over_is_today(p):
        lines.append("- 日付: 今日（行程の時間は過ぎた。プランは無い。別の日が要る）")
    elif p.status == "day_over":
        lines.append(f"- 日付: {md_label(p.date)}（その日は出発が遅く組めない。プランは無い。出発を早めるか別の日が要る）")  # pyright: ignore[reportArgumentType]
    elif p.status == "need_time" and p.date is not None:
        lines.append(f"- 日付: {md_label(p.date)}（出発時刻を聞いている。プランはまだ無い）")
    elif p.status != "ok":
        lines.append("- 日付: 未定（プランはまだ無い）")
    else:
        lines.append(f"- 日付: {md_label(p.date)}／地域: {p.area.name if p.area else 'なし'}")  # pyright: ignore[reportArgumentType]
    pre = [f"{a.label}:{a.value_label}{'(仮)' if a.inferred else ''}"
           for a in p.assumptions if a.key not in ("visit_date", "weather")]
    if pre:
        lines.append("- 前提: " + "・".join(pre))
    if p.slots:
        lines.append("- " + _grouped_slots(p))
    dismissed = [data.activities[d.id].name(lang) for d in state.dismissed if d.id in data.activities]
    if dismissed:
        lines.append("- 外した体験: " + "、".join(dismissed[-4:]))
    lines.append("「午後のやつ」等はこの枠を指す。プランを直す依頼は plan_day を変えたい点だけの引数で呼ぶ。")
    text = "\n".join(lines)
    if len(text) > PLAN_BLOCK_MAX_CHARS:
        text = text[: PLAN_BLOCK_MAX_CHARS - 1] + "…"
    return text


async def current_plan_block(state: PlanState, *, now: datetime | None = None,
                             weather: WeatherContext | None = None,
                             settings: Settings | None = None,
                             payload: PlanPayload | None = None, lang: str = "ja") -> str:
    """今のプランの要約。payload（保存済み snapshot の payload）があればそれを要約し、組み直さない
    （§4.3：参加者が見たものと一致させる。天気の再取得で変わらない）。

    payload が無いときだけ state から組み直す（eval の stage2 の抽出評価が使う。/chat は payload を渡す）。
    """
    s = settings or get_settings()
    data = get_planning_data(s)
    if payload is not None:
        return plan_block_text(payload, payload.plan_state, data, lang)
    now = (now or datetime.now(JST)).astimezone(JST)
    if weather is None:
        weather = await fetch_weather_context(settings=s)
    p = plan(state, now, weather, data=data)
    return plan_block_text(p, state, data)
