"""通常のターンの答えの照合（入口）。"""

from __future__ import annotations

from app.usecases.answer_check.assertions import assertion_in, english_assertion_in
from app.usecases.answer_check.citations import citation_violations, retrieved_sources
from app.usecases.answer_check.common import split_sentences
from app.usecases.answer_check.facts import grounding_violations, period_violations, relation_violations
from app.usecases.answer_check.numbers import number_violations
from app.usecases.answer_check.scope import (
    DEMONSTRATIVE,
    oos_speculation,
    other_pref,
    out_of_scope_terms,
    region_violations,
    scoped_phones,
    ungrounded_place,
    volcano_violations,
)
from app.usecases.answer_check.turn_types import TurnCheck, TurnSources, TurnViolation
from app.usecases.text import nfkc


def check_turn_answer(
    text: str, sources: TurnSources, *, name_groups, skip: frozenset[str] = frozenset(), number: bool = False
) -> TurnCheck:
    """通常のターンの本文を文ごとに照合する。skip の種類の違反は violations から外して skipped に移す。

    number が真のときだけ、数字と単位の照合（number 群）を足す。
    """
    res = TurnCheck()
    sents = split_sentences(text)
    tools = sources.tools
    fact_src = tools + "\n" + sources.user_text
    number_src = fact_src + "\n" + sources.history_text + "\n" + sources.plan_text if number else ""
    name_src = fact_src + "\n" + sources.history_text + "\n" + sources.name_text
    oos = out_of_scope_terms(sources.user_text, sources, name_groups)
    scoped = (
        scoped_phones(sources.tool_texts, other_pref(sources.region.prefecture))
        if sources.region is not None
        else frozenset()
    )
    for i, s in enumerate(sents):
        m = assertion_in(s, tools) or english_assertion_in(s)
        if m:
            res.violations.append(TurnViolation("assertion", m.group(0), i))
        if oos:
            ns = nfkc(s)
            about = [t for t in oos if t in ns]
            if (about or DEMONSTRATIVE.search(ns)) and oos_speculation(ns, about, fact_src):
                res.violations.append(TurnViolation("out_of_scope", (about or ["同"])[0], i))
            elif (place := ungrounded_place(ns, fact_src)) is not None:
                # 名前を出さずに所在地を示す（「…湯沢市の観光協会へお問い合わせください」）
                res.violations.append(TurnViolation("out_of_scope", place, i))
        for kind, span in grounding_violations(s, sources=fact_src, name_sources=name_src, name_groups=name_groups):
            res.violations.append(TurnViolation(kind, span, i))
        for span in period_violations(s, fact_src):
            res.violations.append(TurnViolation("period", span, i))
        if number:
            for span in number_violations(s, number_src):
                res.violations.append(TurnViolation("number", span, i))
        if any(v.sentence == i and v.kind == "out_of_scope" for v in res.violations):
            continue  # 範囲外の説明の文は文ごと直す（位置の言い方を別に数えない）
        for span in relation_violations(s, fact_src):
            res.violations.append(TurnViolation("relation", span, i))
        if sources.region is not None:
            for span in region_violations(s, sources.region, scoped):
                res.violations.append(TurnViolation("region", span, i))
        for span in volcano_violations(s, sources.foothill_stop_level):
            res.violations.append(TurnViolation("volcano", span, i))
    # 出典の接地（このターンのツール結果に無い編・見出し）。直し方は fix_citations
    ends: list[int] = []
    pos = 0
    for s in sents:
        pos += len(s)
        ends.append(pos)
    for _kind, start, end in citation_violations(text, retrieved_sources(sources.tool_texts)):
        i = next((k for k, e in enumerate(ends) if start < e), len(sents) - 1)
        res.violations.append(TurnViolation("citation", text[start:end], i))
    if skip:
        res.skipped = [v for v in res.violations if v.kind in skip]
        res.violations = [v for v in res.violations if v.kind not in skip]
    return res
