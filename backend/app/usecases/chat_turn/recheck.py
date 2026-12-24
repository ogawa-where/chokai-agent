"""「ナレッジに無い」と答えた点の裏取り（fact_audit S005・E02）。コードが検索を1回だけやり直す。"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.answer_check import (
    TurnSources,
    absence_sentences,
    fact_name_groups,
    out_of_scope_terms,
    plain_tool_strings,
)
from app.usecases.chat_turn import llm_factory
from app.usecases.chat_turn.answer_stream import unanswered
from app.usecases.chat_turn.sources import subject_sites
from app.usecases.placeless import (
    PlacelessHint,
    _site_terms,
)
from app.usecases.prompts import SYSTEM_PROMPT
from app.usecases.prompts.answer import (
    RECHECK_INSTRUCTION,
)
from app.usecases.text import nfkc
from app.usecases.tools import (
    ToolContext,
    recheck_lines,
    recheck_search_hits,
    recheck_topic_terms,
)

logger = logging.getLogger(__name__)


# 「ナレッジに無い」と答えた点の裏取り（fact_audit S005・E02）
# ---------------------------------------------------------------------------
# 裏取りの結果（行＋意味検索）の上限と、文字数の予算を超えていても裏取りをする幅
RECHECK_MAX_CHARS = 2400


RECHECK_CHAR_SLACK = 2000


@dataclass
class Recheck:
    """裏取りの1回ぶん（コードが実行した検索と、その結果）。"""

    calls: list[dict] = field(default_factory=list)  # AIMessage の tool_calls の形
    outputs: list[str] = field(default_factory=list)  # 呼び出しごとの結果（JSON 文字列）
    new_items: int = 0  # このターンのツール結果に無かった、話題に合う行・ヒットの数


def recheck_needed(answer_text: str, user_text: str, sources_texts: list[str], state: dict | None,
                   settings: Settings, hint: PlacelessHint | None) -> list[str]:
    """裏取りをするなら「無い」と述べた文を返す（しないなら []）。

    通常のターンで、「確認できませんでした」等の文があり、範囲外の問いでなく、予算が尽きていないとき。
    場所の書かれていない問い（hint）は場所ごとに答えが違うので対象にしない。
    """
    if not settings.absence_recheck_enabled or hint is not None:
        return []
    state = state or {}
    # 呼び出しの予算が尽きたターンはしない。文字数の予算は、書き直しの生成にツール定義（約3kトークン）を
    # 積まないぶんの余裕があるので、超過が RECHECK_CHAR_SLACK 以内なら行う（46問 E02 は 4回・10,050字で
    # 強制回答になり、ガイド料を「確認できませんでした」と答えた）
    if state.get("tool_call_count", 0) >= settings.loop_max_tool_calls:
        return []
    if state.get("context_chars_used", 0) > settings.turn_budget_chars + RECHECK_CHAR_SLACK:
        return []
    absence = absence_sentences(answer_text)
    if not absence:
        return []
    try:
        groups = fact_name_groups(get_planning_data(settings))
        if out_of_scope_terms(user_text, TurnSources(tool_texts=sources_texts, user_text=user_text), groups):
            return []
    except Exception:
        logger.exception("recheck: 範囲外の判定に失敗した")
    return absence


def _search_payload(raw: str) -> dict:
    try:
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (ValueError, TypeError):
        return {}


def _topic_covered(raws: Sequence[str], place_terms: Sequence[str], terms: Sequence[str]) -> bool:
    """最初の検索が、同じ場所（場所が決まるときだけ）・同じ話題の語を含む問いでもう当たっているか（言い回しが違う2回目の検索を省く）。"""
    for raw in raws:
        payload = _search_payload(raw)
        if payload.get("error") or not payload.get("hits"):
            continue
        queries = _nfkc_text(" ".join(str(q) for q in payload.get("queries") or []))
        if place_terms and any(_nfkc_text(p) in queries for p in place_terms) \
                and any(_nfkc_text(t) in queries for t in terms):
            return True
    return False


def _nfkc_text(value: str) -> str:
    return nfkc(value).casefold()


def run_recheck(user_text: str, absence: list[str], tool_texts: list[str], settings: Settings,
                store: Any | None, *, search_outputs: list[str] | None = None) -> Recheck | None:
    """話題の語（言い換えの組）で行を探し（場所があればその場所に触れた節だけ）、問いで意味検索する。

    探す語が決まらなければ None（裏取りしない）。
    """
    data = get_planning_data(settings)
    sites = subject_sites(user_text, data, settings)
    groups = fact_name_groups(data)
    place_terms = sorted({t for site in sites for t in _site_terms(site.name, groups)}, key=len, reverse=True)
    terms, grep_terms = recheck_topic_terms(user_text, absence, place_terms)
    if not terms:
        return None
    already = "\n".join(plain_tool_strings(tool_texts))
    pattern = " / ".join(grep_terms or terms)
    lines = recheck_lines(settings, terms, place_terms, question=user_text, absence=absence, already=already)
    ctx = ToolContext(settings=settings, store=store)
    searched = False
    covered = False
    try:
        searched = any(
            isinstance(payload, dict) and not payload.get("error")
            and user_text in payload.get("queries", []) and "hits" in payload
            for raw in (search_outputs if search_outputs is not None else tool_texts) for payload in [_search_payload(raw)]
        )
        covered = not searched and _topic_covered(
            search_outputs if search_outputs is not None else tool_texts, place_terms, terms)
        searched = searched or covered
        hits = [] if searched else recheck_search_hits(ctx, user_text, terms, place_terms, already=already)
    except Exception:  # 意味検索に失敗しても行の結果で続ける
        logger.exception("recheck: 意味検索に失敗した")
        hits = []
    if covered and not lines:
        return None  # 最初の検索で同じ場所・話題を当てていて、原文にも新しい行が無い（言い直しの検索を重ねない）
    while lines or hits:  # 書き直しの文脈を増やしすぎない（行は語の重なりの少ない方から落とす）
        size = len(json.dumps(lines, ensure_ascii=False)) + len(json.dumps(hits, ensure_ascii=False))
        if size <= RECHECK_MAX_CHARS:
            break
        if hits and (len(hits) > 1 or not lines):
            hits.pop()
        else:
            lines.pop()
    rc = Recheck()
    rc.calls = [
        {"name": "grep_knowledge", "args": {"pattern": pattern}, "id": "recheck_grep", "type": "tool_call"},
        {"name": "search_knowledge", "args": {"queries": [user_text]}, "id": "recheck_search",
         "type": "tool_call"},
    ]
    rc.outputs = [
        json.dumps({"pattern": pattern, "matches": lines, "total_matches": len(lines)}, ensure_ascii=False),
        json.dumps({"queries": [user_text], "hits": hits, "no_hit": not hits}, ensure_ascii=False),
    ]
    if searched:
        rc.calls = rc.calls[:1]
        rc.outputs = rc.outputs[:1]
    rc.new_items = len(lines) + len(hits)
    logger.info("recheck: terms=%s places=%s new_lines=%d new_hits=%d", terms, place_terms[:3],
                len(lines), len(hits))
    return rc


def recheck_instruction(absence: Sequence[str]) -> str:
    numbered = "\n".join(f"[{k}] {a}" for k, a in enumerate(absence, 1))
    return RECHECK_INSTRUCTION.format(numbered=numbered)


async def regenerate_with(state_messages: Sequence[Any], rc: Recheck, llm, settings: Settings,
                          plan_block: str | None = None, lang_block: str | None = None,
                          absence: Sequence[str] = ()) -> str:
    """これまでのツール結果＋裏取りの結果で、「無い」と述べた文の代わりの文を1回だけ書かせる（ツール無し）。

    返事は「[番号] 代わりの文」の行（answer_check.repair_absence が元の本文に差し込む）。失敗・空は ""。
    """
    msgs = [m for m in state_messages if not isinstance(m, SystemMessage)]
    answered = ""
    while msgs and isinstance(msgs[-1], AIMessage) and not getattr(msgs[-1], "tool_calls", None):
        answered = str(msgs.pop().content or "")  # 「無い」と答えた最後の本文（裏取りの呼び出しと1つにする）
    # 元の本文を見せる（代わりの文で、ほかの文にある事実を繰り返さないため。ライブ E06 で運行期間を2回書いた）
    answered = re.sub(r"<think>.*?(?:</think>|$)", "", answered, flags=re.S).strip()
    msgs.append(AIMessage(content=answered, tool_calls=rc.calls))
    for call, out in zip(rc.calls, rc.outputs):
        msgs.append(ToolMessage(content=out, tool_call_id=call["id"], name=call["name"]))
    msgs.append(HumanMessage(content=recheck_instruction(absence)))
    system = "\n\n".join([SYSTEM_PROMPT, *[b for b in (plan_block, lang_block) if b]])
    try:
        model = llm if llm is not None else llm_factory.build_llm(settings)
        reply = await model.ainvoke([SystemMessage(content=system), *msgs])
    except asyncio.CancelledError:
        raise
    except Exception:  # 書き直せなければ元の本文のまま
        logger.warning("recheck: 書き直しに失敗した", exc_info=True)
        return ""
    if unanswered(reply, settings.stream_token_grace_chars):
        return ""
    text = str(getattr(reply, "content", "") or "")
    return re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()
