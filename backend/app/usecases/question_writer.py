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

_JA = re.compile(r'[\u3040-\u30ff\u3400-\u9fff]')
_FORBIDDEN = re.compile(r'推定|推測|おそらく|多分|たぶん|と思われ|probably|I guess|I assume|presumably', re.I)

@dataclass
class WriterResult:
    id: str | None
    by: Literal['llm', 'fallback']
    text: str
    reason: str | None


def writer_prompt(payload, lang):
    instruction = ('You are the day-trip planning agent for Mt. Chokai. Before the first plan choose ONE offered question that matters most for this user. '
        'Choose none only if all candidates are preference. Write naturally in the user language, at most 2 sentences, ending in ?. '
        'Include the reason from why and every facts string verbatim. Add no facts, numbers, names or places. No guessing words or option menus. '
        'Example is style reference: do not copy it. Reply ONLY JSON {"id":"candidate id|none","question":"text"}.')
    candidates = [dict(id=c.id, kind=c.kind, why=c.why, effect=c.effect, facts=c.facts,
                       options=[o.label for o in c.options], example=c.text) for c in payload.question_candidates]
    state = payload.plan_state
    known = dict(date=str(state.conditions.visit_date.value), who=dict(size=state.conditions.party_size.value, youngest=state.conditions.youngest.value),
                 values=state.chosen_values, focus=state.focus, language=lang)
    return instruction + '\n' + json.dumps(dict(user=known, candidates=candidates), ensure_ascii=False, separators=(',', ':'))


def _norm(text, lang):
    text = unicodedata.normalize('NFKC', text)
    return text.casefold() if lang == 'en' else text


def _names(data):
    if data is None:
        return []
    result = []
    for group in ('activities', 'sites', 'areas', 'area_names_en'):
        rows = getattr(data, group, {})
        for row in rows.values() if isinstance(rows, dict) else rows:
            if isinstance(row, str):
                if len(row) >= 3:
                    result.append(row)
                continue
            raw = row.model_dump() if hasattr(row, 'model_dump') else row if isinstance(row, dict) else vars(row)
            for key, value in raw.items():
                if 'name' in key or key.startswith('title'):
                    values = value.values() if isinstance(value, dict) else [value]
                    result.extend(v for v in values if isinstance(v, str) and len(v) >= 3)
    if hasattr(data, 'areas'):
        from app.usecases.planning.preferences import area_name
        for area in data.areas:
            for lang in ('ja', 'en'):
                name = area_name(data, area, lang)
                if len(name) >= 3:
                    result.append(name)
    return result


def verify(candidate: QuestionCandidate, text: str, lang: str, data, others: list[QuestionCandidate]) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return 'empty'
    if len(text) > (220 if lang == 'en' else 110) or len(re.findall(r'[。？！.?!]', text)) > 2 or not text.rstrip().endswith(('?', '？')):
        return 'shape'
    normalized = _norm(text, lang)
    if any(_norm(f, lang) not in normalized for f in candidate.facts):
        return 'missing_fact'
    if lang == 'en' and _JA.search(text):
        return 'language'
    if lang != 'en':
        allowed = _norm(' '.join(candidate.facts), lang)
        if not _JA.search(text) or any(w not in allowed for w in re.findall(r'[A-Za-z]{3,}', normalized)):
            return 'language'
    source = _norm(' '.join([candidate.why, *candidate.facts, candidate.text]), lang)
    numbers = r'\d+(?:\.\d+)?|[〇零一二三四五六七八九十百千]+(?=[年月日])'
    if any(n not in re.findall(numbers, source) for n in re.findall(numbers, normalized)):
        return 'number'
    if any(_norm(n, lang) in normalized and _norm(n, lang) not in source for n in _names(data)):
        return 'name'
    own = {_norm(f, lang) for f in candidate.facts}
    if any(_norm(f, lang) in normalized for c in others if c.id != candidate.id for f in c.facts if _norm(f, lang) not in own):
        return 'other_fact'
    if _FORBIDDEN.search(text):
        return 'guessing'
    if sum(_norm(o.label, lang) in normalized for o in candidate.options if o.label) >= 2:
        return 'options'
    return None


async def choose_and_phrase(payload: PlanPayload, llm, lang: str, *, timeout: float, temperature: float, data=None) -> WriterResult:
    current = next(c for c in payload.question_candidates if c.id == payload.question.candidate_id)
    def fallback(reason):
        return WriterResult(current.id, 'fallback', current.text, reason)
    try:
        model = llm.bind(temperature=temperature) if callable(getattr(llm, 'bind', None)) else llm
        reply = await asyncio.wait_for(model.ainvoke([SystemMessage(content=writer_prompt(payload, lang)), HumanMessage(content='Choose and write the question.')]), timeout)
        obj = json.loads(reply.content)
        if not isinstance(obj, dict):
            return fallback('json')
        chosen = obj.get('id')
        if chosen == 'none' and all(c.kind == 'preference' for c in payload.question_candidates):
            return WriterResult(None, 'llm', '', None)
        candidate = next((c for c in payload.question_candidates if c.id == chosen), None)
        if candidate is None:
            return fallback('id')
        text = obj.get('question')
        reason = verify(candidate, text, lang, data, payload.question_candidates)
        return fallback(reason) if reason else WriterResult(chosen, 'llm', text.strip(), None)
    except asyncio.TimeoutError:
        return fallback('timeout')
    except (ValueError, TypeError):
        return fallback('json')
    except Exception:
        return fallback('error')


async def finalize_question(payload: PlanPayload, *, settings, lang, replan, llm=None):
    if not (payload.status == 'need_question' and payload.question_candidates and payload.question and payload.question.candidate_id):
        return payload, None
    from app.usecases.planning import situational
    from app.crud.activity_store import get_planning_data
    candidates = payload.question_candidates
    current = next(c for c in candidates if c.id == payload.question.candidate_id)
    result = WriterResult(current.id, 'fallback', current.text, 'disabled')
    if settings.question_writer and llm is not None:
        result = await choose_and_phrase(payload, llm, lang, timeout=settings.question_writer_timeout_s,
                                         temperature=settings.question_writer_temperature, data=get_planning_data(settings))
    if result.id is None:
        situational.stop_asking(payload.plan_state)
        payload = await replan(payload.plan_state)
    else:
        if result.id != current.id:
            situational.apply_choice(payload, result.id)
        if result.by == 'llm':
            lead = payload.question.lead.rstrip()
            payload.question.text = (lead + (' ' if lang == 'en' and lead else '') + result.text)
    log = dict(candidates=[dict(id=c.id, kind=c.kind, value=c.value) for c in candidates],
               chosen=dict(id=result.id, by=result.by), text=payload.question.text if payload.question else '', reason=result.reason)
    # 非公開の実行時情報。スキーマや利用者向けの本文には加えない。
    payload.__pydantic_private__ = dict(payload.__pydantic_private__ or {}, _question_writer_log=log)
    return payload, log


async def write_question(payload, settings, lang, replan):
    from app.usecases.chat_turn import build_writer_llm
    llm = build_writer_llm(settings) if settings.question_writer and payload.question_candidates else None
    return (await finalize_question(payload, settings=settings, lang=lang, replan=replan, llm=llm))[0]


def plan_event_data(payload):
    """保存を行うルーターだけに記録を渡す。外部への送信前に取り除かれる。"""
    data = payload.model_dump(mode='json')
    log = (payload.__pydantic_private__ or {}).get('_question_writer_log')
    if log:
        data['_question_writer_log'] = log
    return data
