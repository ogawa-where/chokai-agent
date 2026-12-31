"""候補の選択と言い方を検証し、失敗時はコードの問いに戻す。"""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage

from app.schemas.plan import PlanPayload, QuestionCandidate
from app.usecases.backends import llm_pool
from app.usecases.backends.chat_limit import llm_slot
from app.usecases.dialogue.first_question_only import keep_first_question
from app.usecases.i18n import t

_JA = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_FORBIDDEN = re.compile(r"推定|推測|おそらく|多分|たぶん|と思われ|probably|I guess|I assume|presumably", re.I)


@dataclass
class WriterResult:
    id: str | None
    by: Literal["llm", "fallback"]
    text: str
    reason: str | None


def _known(payload, lang, data=None):
    """利用者について分かっていること（言い方に使ってよい語。検証の材料にも足す）。"""
    state = payload.plan_state
    c = state.conditions
    known = {}
    if data is not None and state.chosen_values:
        key = "short_en" if lang == "en" else "short_ja"
        known["values"] = [data.value_labels[v][key] for v in state.chosen_values if v in data.value_labels]
    focus = state.focus or next(iter(state.pinned.values()), None)
    if data is not None and focus in getattr(data, "activities", {}):
        known["chosen_experience"] = data.activities[focus].name(lang)
    if c.party_size.status == "confirmed" or c.youngest.status == "confirmed":
        if c.youngest.value not in (None, "none"):
            known["with"] = "children" if lang == "en" else "子ども連れ"
        elif c.has_75plus.value:
            known["with"] = "someone aged 75 or over" if lang == "en" else "75歳以上の方と一緒"
        elif c.party_size.value == 1:
            known["with"] = "alone" if lang == "en" else "ひとり"
    return known


def writer_prompt(payload, lang, data=None):
    # 例文（コードの文）を見せると写してしまう。例文は渡さず、材料だけを渡す。
    # 「今組む」はモデルに選ばせない（雨の問いまで飛ばす）。止めるのは利用者の「もう組んで」。
    instruction = (
        "You are the day-trip planning agent for Mt. Chokai, talking with this user before making their first plan. "
        "From the candidates, choose the ONE question whose answer matters most for this user right now, "
        "and ask it in your own words, as a friendly local guide would: "
        f"{'in English' if lang == 'en' else 'in natural Japanese (です・ます)'}, one short question, ending with a question mark (Japanese: at most 40 characters; English: at most 90). "
        "Say the reason (from why) and include every string in facts exactly as written. "
        "You may refer to what you know about the user (user) if it fits. "
        "Do not add any other facts, numbers, names or places. Do not list the options (they are shown as buttons). No guessing words. "
        'Reply ONLY JSON {"id":"candidate id","question":"text"}.'
    )
    candidates = [
        dict(
            id=c.id,
            why=c.why,
            ask_about=c.topic,
            effect=c.effect,
            facts=c.facts,
            buttons=[o.label for o in c.options if not o.skip],
        )
        for c in payload.question_candidates
    ]
    return (
        instruction
        + "\n"
        + json.dumps(
            dict(user=_known(payload, lang, data), candidates=candidates), ensure_ascii=False, separators=(",", ":")
        )
    )


def _norm(text, lang):
    text = unicodedata.normalize("NFKC", text)
    return text.casefold() if lang == "en" else text


def _names(data):
    if data is None:
        return []
    result = []
    for group in ("activities", "sites", "areas", "area_names_en"):
        rows = getattr(data, group, {})
        for row in rows.values() if isinstance(rows, dict) else rows:
            if isinstance(row, str):
                if len(row) >= 3:
                    result.append(row)
                continue
            raw = row.model_dump() if hasattr(row, "model_dump") else row if isinstance(row, dict) else vars(row)
            for key, value in raw.items():
                if "name" in key or key.startswith("title"):
                    values = value.values() if isinstance(value, dict) else [value]
                    result.extend(v for v in values if isinstance(v, str) and len(v) >= 3)
    if hasattr(data, "areas"):
        from app.usecases.planning.core.plan_context import area_name

        for area in data.areas:
            for lang in ("ja", "en"):
                name = area_name(data, area, lang)
                if len(name) >= 3:
                    result.append(name)
    return result


def question_shape(text: str, lang: str) -> bool:
    # 小数点は文の区切りに数えない。
    endings = re.findall(r"[。？！?!]|(?<!\d)\.(?:\s|$)|(?<=\d)\.(?!\d)(?:\s|$)", text)
    return (
        bool(text.strip())
        and len(text) <= (220 if lang == "en" else 110)
        and len(endings) <= 2
        and keep_first_question(text, lang) == text
        and text.rstrip().endswith(("?", "？"))
    )


def verify(
    candidate: QuestionCandidate, text: str, lang: str, data, others: list[QuestionCandidate], known: dict | None = None
) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return "empty"
    if not question_shape(text, lang):
        return "shape"
    normalized = _norm(text, lang)
    if any(_norm(f, lang) not in normalized for f in candidate.facts):
        return "missing_fact"
    last = re.split(r"[。.!]\s*", text.strip())[-1]
    if len(last) > (90 if lang == "en" else 40) or last.count("ため") > 1:
        return "length"
    if lang == "en" and _JA.search(text):
        return "language"
    if lang != "en":
        allowed = _norm(
            " ".join(
                [*candidate.facts, *[v for x in (known or {}).values() for v in (x if isinstance(x, list) else [x])]]
            ),
            lang,
        )
        if not _JA.search(text) or any(w not in allowed for w in re.findall(r"[A-Za-z]{3,}", normalized)):
            return "language"
    extra = [v for x in (known or {}).values() for v in (x if isinstance(x, list) else [x])]
    source = _norm(" ".join([candidate.why, *candidate.facts, candidate.text, *extra]), lang)
    numbers = r"\d+(?:\.\d+)?|[〇零一二三四五六七八九十百千]+(?=[年月日])"
    if any(n not in re.findall(numbers, source) for n in re.findall(numbers, normalized)):
        return "number"
    if any(_norm(n, lang) in normalized and _norm(n, lang) not in source for n in _names(data)):
        return "name"
    own = {_norm(f, lang) for f in candidate.facts}
    if any(
        _norm(f, lang) in normalized
        for c in others
        if c.id != candidate.id
        for f in c.facts
        if _norm(f, lang) not in own
    ):
        return "other_fact"
    if re.search(r"希望|価値|軸", text):
        return "wording"
    if candidate.key in ("effort", "walk") and not re.search(r"歩|walking|walk", text, re.I):
        return "topic"
    if _FORBIDDEN.search(text):
        return "guessing"
    if sum(_norm(o.label, lang) in normalized for o in candidate.options if o.label) >= 2:
        return "options"
    return None


async def choose_and_phrase(
    payload: PlanPayload, llm, lang: str, *, timeout: float, temperature: float, data=None
) -> WriterResult:
    current = next(c for c in payload.question_candidates if c.id == payload.question.candidate_id)

    def fallback(reason):
        return WriterResult(current.id, "fallback", current.text, reason)

    try:
        model = llm.bind(temperature=temperature) if callable(getattr(llm, "bind", None)) else llm
        reply = await asyncio.wait_for(
            model.ainvoke(
                [
                    SystemMessage(content=writer_prompt(payload, lang, data)),
                    HumanMessage(content="Choose and write the question."),
                ]
            ),
            timeout,
        )
        obj = json.loads(reply.content)
        if not isinstance(obj, dict):
            return fallback("json")
        chosen = obj.get("id")
        candidate = next((c for c in payload.question_candidates if c.id == chosen), None)
        if candidate is None:
            return fallback("id")
        text = obj.get("question")
        reason = verify(candidate, text, lang, data, payload.question_candidates, _known(payload, lang, data))
        return fallback(reason) if reason else WriterResult(chosen, "llm", text.strip(), None)
    except asyncio.TimeoutError:
        return fallback("timeout")
    except (ValueError, TypeError):
        return fallback("json")
    except Exception:  # noqa: BLE001 - 質問文の生成に失敗したら定型文へ落とす
        return fallback("error")


async def finalize_question(payload: PlanPayload, *, settings, lang, replan, llm=None):
    if not (
        payload.status == "need_question"
        and payload.question_candidates
        and payload.question
        and payload.question.candidate_id
    ):
        return payload, None
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.write import situational

    candidates = payload.question_candidates
    current = next(c for c in candidates if c.id == payload.question.candidate_id)
    result = WriterResult(current.id, "fallback", current.text, "disabled")
    if settings.question_writer and llm is not None:
        async with llm_slot():
            result = await choose_and_phrase(
                payload,
                llm,
                lang,
                timeout=settings.question_writer_timeout_s,
                temperature=settings.question_writer_temperature,
                data=get_planning_data(settings),
            )
    if result.id is None:
        situational.stop_asking(payload.plan_state)
        payload = await replan(payload.plan_state)
    else:
        lead = payload.question.lead.rstrip()
        # 長すぎる前置きには従来の歯止めを残す。条件の受け止めの本物の前置きは、
        # 問い本文の文数の上限とは別に数える
        if len(lead) > (160 if lang == "en" else 80) and not re.search(r"\d", lead):
            lead = ""
        if result.id != current.id:
            situational.apply_choice(payload, result.id)
            payload.question.lead = lead
        chosen = next(c for c in candidates if c.id == result.id)
        body = result.text if result.by == "llm" else chosen.text
        # 問い本文は別に検証する：前置きは文を足してよい。
        # ここで前置きを落とすと、読み取り済みの時刻・訂正が黙って消えた
        if not question_shape(body, lang):
            body = chosen.text
            result = WriterResult(chosen.id, "fallback", body, "final_shape")
        if not question_shape(body, lang):
            key = (
                chosen.key
                if chosen.key in ("effort", "walk", "rain", "peak", "booking", "bear", "repeat", "has_car", "interest")
                else "default"
            )
            body = t("intake.ask." + key, lang)
        final = lead + (" " if lang == "en" and lead else "") + body
        if not question_shape(final, lang) and lead in (
            "ありがとうございます。",
            "承知しました。",
            "わかりました。",
            "Understood.",
            "Got it.",
            "Thank you.",
        ):
            final = body
        payload.question.text = final
    log = dict(
        candidates=[dict(id=c.id, kind=c.kind, value=c.value) for c in candidates],
        chosen=dict(id=result.id, by=result.by),
        text=payload.question.text if payload.question else "",
        reason=result.reason,
    )
    # 非公開の実行時情報。スキーマや利用者向けの本文には加えない。
    payload.__pydantic_private__ = dict(payload.__pydantic_private__ or {}, _question_writer_log=log)
    return payload, log


async def write_question(payload, settings, lang, replan):
    llm = llm_pool.build_writer_llm(settings) if settings.question_writer and payload.question_candidates else None
    return (await finalize_question(payload, settings=settings, lang=lang, replan=replan, llm=llm))[0]


def plan_event_data(payload):
    """保存を行うルーターだけに記録を渡す。外部への送信前に取り除かれる。"""
    data = payload.model_dump(mode="json")
    log = (payload.__pydantic_private__ or {}).get("_question_writer_log")
    if log:
        data["_question_writer_log"] = log
    edit_log = (payload.__pydantic_private__ or {}).get("_edit_tool_log")
    if edit_log:
        data["_edit_tool_log"] = edit_log
    return data
