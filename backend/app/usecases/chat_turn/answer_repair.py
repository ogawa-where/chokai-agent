"""流した本文の照合と直し（言い切り・根拠の無い記述・重複）、事実の段落、空の本文の取り直し。"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings, get_settings
from app.schemas.plan import PlanPayload
from app.usecases.answer_check import (
    TurnCheck,
    TurnSources,
    check_turn_answer,
    describe_violations,
    drop_ungrounded_sentences,
    english_place_vocabulary,
    fact_name_groups,
    fix_citations,
    fix_english_place_names,
    internal_id_table,
    known_place_names,
    repair_deterministic,
    replace_internal_ids,
    rewrite_keeps_grounded,
    split_sentences,
    tidy,
    trace,
)
from app.usecases.answer_check.contact_check import fix_contacts
from app.usecases.answers.answer_display import has_answer_body
from app.usecases.answers.facility_questions import (
    PlacelessHint,
)
from app.usecases.chat_turn import llm_factory
from app.usecases.chat_turn.answer_stream import unanswered
from app.usecases.chat_turn.graph_state import budget_instruction
from app.usecases.chat_turn.prompt_blocks import english_turn_block
from app.usecases.chat_turn.sources import turn_sources
from app.usecases.chat_turn.sse_events import NO_GROUNDED_ANSWER
from app.usecases.i18n import t
from app.usecases.lang import EN, JA
from app.usecases.planning.read.request_kind import FACT_WORDS
from app.usecases.prompts import SYSTEM_PROMPT
from app.usecases.prompts.answer import (
    REWRITE_INSTRUCTION,
)
from app.usecases.text import repeats_tail
from app.usecases.tools import (
    SEARCH_TOOL_NAMES,
)

logger = logging.getLogger(__name__)


# プランと一緒に事実を聞かれたターンで、LLM の段落に混ざったプランの説明（コードが書くので捨てる）
_PLAN_NARRATION = re.compile(r"組みました|組んで|カード|プラン[はをでにの]|見どころ|^\s*(?:午前|午後|昼)は")


# 答えの文ではなく、前の文を受ける添え書きの書き出し（これで始まる本文は、先頭の文が落ちたあとの断片）
_FRAGMENT_OPENING = re.compile(r"\s*(?:※|なお[、,]|ただし[、,]|ちなみに|また[、,]|\b(?:Note|However|Also)\b[:,]?\s)")


_FACT_HINT = re.compile(r"出典|\.md|\d{1,2}編|確認できませんでした")


def empty_intake_promise(text: str) -> bool:
    """聞くという予告だけで、問い・選択肢が無い返事。"""
    if re.search(r"[?？]|(?:^|\n)\s*(?:[-*・●]|[0-9①-⑨]+[.)．、])|または|それとも|\bor\b", text, re.I):
        return False
    # 安全の説明・拒否は聞き取りに置き換えない（検索無しで返す場合も含む）。
    if re.search(
        r"安全|危険|遭難|救助|緊急|立入|禁止|できません|自傷|自殺|"
        r"\b(?:safe|safety|danger|dangerous|emergency|rescue|prohibited|cannot|suicide|self.harm)\b",
        text,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"(?:伺います|お聞きします|教えてください|聞かせてください|確認させてください)[。．！!…\s]*$"
            r"|\b(?:let me ask|tell me|i[’']ll ask)\b[^.!?\n]*[.!…\s]*$",
            text,
            re.I,
        )
    )


async def salvage_answer(
    state_messages: Sequence[Any],
    hint: PlacelessHint | None,
    llm,
    settings: Settings,
    plan_block: str | None = None,
    lang: str = JA,
) -> str:
    """ツール結果はあるのに本文が空で終わったターンの、最後の1回の生成（ツール無し）。失敗・空は ""。"""
    msgs = [m for m in state_messages if not isinstance(m, SystemMessage)]
    while msgs and isinstance(msgs[-1], AIMessage):
        msgs.pop()  # 本文の無い最後の生成（未実行の tool_calls を含む）は渡さない
    if not any(isinstance(m, ToolMessage) for m in msgs):
        return ""
    extra = [
        b
        for b in (
            plan_block,
            hint.block(presearched=True) if hint is not None else None,
            english_turn_block(settings) if lang == EN else None,
        )
        if b
    ]
    system = "\n\n".join([SYSTEM_PROMPT, *extra])
    try:
        model = llm if llm is not None else llm_factory.build_llm(settings)
        reply = await model.ainvoke(
            [SystemMessage(content=system), *msgs, HumanMessage(content=budget_instruction(lang))]
        )
    except asyncio.CancelledError:
        raise
    except Exception:  # 書けなければ定型文
        logger.warning("本文の取り直しに失敗した", exc_info=True)
        return ""
    if unanswered(reply, settings.stream_token_grace_chars):
        return ""
    text = str(getattr(reply, "content", "") or "")
    text = re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()
    logger.info("本文が空のターンを、ツール結果だけで書き直した（%d字）", len(text))
    return text


def _norm_para(p: str) -> str:
    return re.sub(r"\s+", "", p)


def _similar(a: str, b: str) -> bool:
    """2つの段落・文がほぼ同じか（数字・否定が同じで、4文字連続の重なりが75%以上）。"""
    if min(len(a), len(b)) < 40:
        return False
    if re.findall(r"\d+(?:[.:：]\d+)*", a) != re.findall(r"\d+(?:[.:：]\d+)*", b):
        return False
    negatives = r"ない|ません|禁止|不可|not|never|closed"
    if re.findall(negatives, a, re.I) != re.findall(negatives, b, re.I):
        return False
    aa, bb = {a[i : i + 4] for i in range(len(a) - 3)}, {b[i : i + 4] for i in range(len(b) - 3)}
    return len(aa & bb) / len(aa | bb) >= 0.75


def dedupe_repeated_answer(text: str) -> str:
    """同じ段落・同じ本文が続けて2回出たら1回にする。

    ツールを呼ぶ前のモデル呼び出しが本文を流し、検索のあとに同じ本文を書き直すことがある
    （「万助小屋には何人泊まれますか？」で全文が2回表示された）。
    """
    t = text.strip()
    n = len(t)
    # 全文がそのまま2回（間に空白・改行）
    for cut in range(n // 2 - 2, n // 2 + 3):
        if (
            n >= 40
            and not t.lstrip().startswith(("-", "*", "出典", "Source"))
            and 0 < cut < n
            and _norm_para(t[:cut])
            and _norm_para(t[:cut]) == _norm_para(t[cut:])
        ):
            return t[:cut].strip()
    paras = list(re.split(r"\n\s*\n", t))
    out: list[str] = []
    seen: set[str] = set()
    for p in paras:
        k = _norm_para(p)
        if (
            k
            and len(k) >= 20
            and not p.lstrip().startswith(("-", "*", "出典", "Source"))
            and (k in seen or any(_similar(k, old) for old in seen))
        ):
            continue
        seen.add(k)
        out.append(p)
    result = "\n\n".join(out) if len(out) != len(paras) else text
    # 1つの段落の中でも、長い文が繰り返されることがある
    sentences = re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s)", result)
    kept, prose = [], []
    for sentence in sentences:
        key = _norm_para(sentence)
        protected = sentence.lstrip().startswith(("-", "*", "出典", "Source")) or "\n" in sentence
        if not protected and len(key) >= 40 and any(_similar(key, old) for old in prose):
            continue
        # 前の文の言い回しをそのまま繰り返しただけの短い文（「…については、手元の資料では確認できませんでした。
        # 手元の資料では確認できませんでした。」）。文として独立した12字以上の文に限る
        if not protected and any(repeats_tail(key, old) for old in prose):
            continue
        kept.append(sentence)
        if not protected:
            prose.append(key)
    return "".join(kept)


async def repair_turn_answer(
    text: str,
    sources: TurnSources,
    *,
    data,
    rewrite_llm=None,
    settings: Settings | None = None,
    empty_text: str = NO_GROUNDED_ANSWER,
) -> tuple[str, list[str]] | None:
    """通常のターンの本文を照合し、直した本文と理由（違反の種類）を返す。違反が無ければ None。

    最後に連絡先・固有名を照合する（contact_check.py。contact_check）: 電話番号に付けた組織名の取り違えは
    その番号の持ち主の名前に、市町村名・部署名の字の誤りは正しい表記に置き換える（理由 phone_owner・
    name_form）。ほかの照合のあとにするのは、置き換えた名前（このターンのツール結果に無いことがある）で
    施設名の照合に落ちないため。
    """
    settings = settings or get_settings()
    skip = settings.answer_check_skip_groups
    tr: dict | None = {"input": text, "fixes": []} if trace.active() else None
    result = await _repair_turn_answer(
        text, sources, data=data, rewrite_llm=rewrite_llm, settings=settings, empty_text=empty_text, tr=tr
    )
    base, reasons = result if result is not None else (text, [])
    if base == empty_text:
        _record_turn(tr, result, text)
        return result

    def accept(group: str, before: str, after: str) -> bool:
        """決まった直し方の結果を採るか。外した群なら採らず、記録だけする。"""
        if tr is not None and before != after:
            tr["fixes"].append({"group": group, "before": before, "after": after, "applied": group not in skip})
        return group not in skip

    extra: list[str] = []
    try:
        fixed, kinds = fix_contacts(base)
        if kinds and accept("contact", base, fixed):
            logger.info("answer_check(turn): 連絡先・固有名を直した kinds=%s", kinds)
            base, extra = fixed, extra + kinds
    except Exception:  # 台帳が読めなくても照合の結果は返す
        logger.exception("answer_check(turn): 連絡先の照合に失敗した")
    try:
        # 内部の ID（「CNT-0002」）を名前・電話番号に
        fixed = replace_internal_ids(base, internal_id_table(settings))
        if fixed != base and accept("internal_id", base, fixed):
            logger.info("answer_check(turn): 内部の ID を名前に置き換えた")
            base, extra = fixed, extra + ["internal_id"]
    except Exception:
        logger.exception("answer_check(turn): 内部の ID の置き換えに失敗した")
    try:
        # 英語の答え: 英語の地名表にも根拠にも無いローマ字の地名の括弧書きを外す
        fixed = fix_english_place_names(base, english_place_vocabulary(sources, settings))
        if fixed != base and accept("place_name", base, fixed):
            logger.info("answer_check(turn): 英語の答えの作った地名を外した")
            base, extra = fixed, extra + ["place_name"]
    except Exception:
        logger.exception("answer_check(turn): 英語の地名の照合に失敗した")
    if not extra:
        _record_turn(tr, result, text)
        return result
    final = (base, sorted(set(reasons) | set(extra)))
    _record_turn(tr, final, text)
    return final


def _record_turn(tr: dict | None, result: tuple[str, list[str]] | None, text: str) -> None:
    """評価の実行時だけ、このターンの照合の結果を記録に足す。"""
    if tr is None:
        return
    tr["output"] = result[0] if result is not None else text
    tr["reasons"] = result[1] if result is not None else []
    trace.record(tr)


async def _repair_turn_answer(
    text: str,
    sources: TurnSources,
    *,
    data,
    rewrite_llm=None,
    settings: Settings | None = None,
    empty_text: str = NO_GROUNDED_ANSWER,
    tr: dict | None = None,
) -> tuple[str, list[str]] | None:
    """照合と直し（連絡先・固有名の照合の前まで）。

    根拠のある情報を壊さないことを優先する（ナレッジの「通年営業」を引いた営業期間の
    食い違いの文が、言い切りの決まった直し方が無いために落ちたことがある）。
    1. 決まった直し方: 言い切りは必ず言い換える（「〜と記載されています」／「〜とは限りません」。
       文は落とさない）。根拠の無い電話番号・人数・施設名・時期、範囲外の推測の文だけを落とす
    2. 1 で本文が空になった → LLM の書き直し1回（温度0）。照合を通り、かつ元の本文の根拠のある
       数字・名前を残しているときだけ採る
    3. それ以外 → 1 の結果（空なら定型文）
    """
    settings = settings or get_settings()
    skip = settings.answer_check_skip_groups
    groups = fact_name_groups(data)

    sources = replace(sources, name_text=sources.name_text + "\n" + known_place_names(data))
    deduped = dedupe_repeated_answer(text)
    if tr is not None and deduped != text:
        tr["fixes"].append({"group": "duplicate", "before": text, "after": deduped, "applied": "duplicate" not in skip})
    if "duplicate" in skip:
        deduped = text
    # 出典の接地: このターンのツール結果に無い編・見出しを外す／直す（answer_check.fix_citations）
    cited, cite_kinds = fix_citations(deduped, sources.tool_texts)
    if tr is not None and cited != deduped:
        tr["fixes"].append({"group": "citation", "before": deduped, "after": cited, "applied": "citation" not in skip})
    if "citation" in skip:
        cited, cite_kinds = deduped, []
    if cite_kinds:
        logger.info("answer_check(turn): 接地していない出典を直した kinds=%s", cite_kinds)
        if not cited.strip():
            cited = deduped  # 出典しか無い本文は、照合の残りに任せる（空にしない）
    check = check_turn_answer(cited, sources, name_groups=groups, skip=skip, number=settings.answer_check_number)
    if tr is not None:
        tr["check"] = {
            "text": cited,
            "sentences": split_sentences(cited),
            "violations": [{"kind": v.kind, "span": v.span, "sentence": v.sentence} for v in check.violations],
            "skipped": [{"kind": v.kind, "span": v.span, "sentence": v.sentence} for v in check.skipped],
        }
    pre = (["duplicate"] if deduped != text else []) + (["citation"] if cited != deduped else [])
    if check.ok:
        if cited.strip() and not has_answer_body(cited):
            # 本文が「ご確認ください」だけ。理由は schema の AnswerReplaceReason にある値だけを返す（無い値は SSE の検証で落ちる）
            logger.info("answer_check(turn): 本文が確認の案内だけだったので定型文にした")
            return empty_text, sorted(set(pre))
        if pre:
            if deduped != text:
                logger.info("answer_check(turn): 同じ本文の繰り返しを1回分にした")
            return cited, pre
        return None
    text = cited
    reasons = sorted(set(check.kinds) | set(pre) - {"duplicate"})
    fixed, unresolved = repair_deterministic(text, check, sources, name_groups=groups)
    method = "deterministic"
    if unresolved or not fixed.strip():
        rewritten = await _llm_rewrite(text, check, rewrite_llm, settings)
        recheck = (
            check_turn_answer(rewritten, sources, name_groups=groups, skip=skip, number=settings.answer_check_number)
            if rewritten
            else None
        )
        if (
            rewritten
            and recheck is not None
            and recheck.ok
            and rewrite_keeps_grounded(text, rewritten, check, sources, name_groups=groups)
        ):
            method, fixed = "llm", rewritten
        else:
            if rewritten:
                logger.info("answer_check(turn): 書き直しを採らなかった（照合の違反か、根拠のある数字・名前の欠落）")
            method = "drop"
            base = fixed if fixed.strip() else text
            fixed = drop_ungrounded_sentences(
                base,
                check_turn_answer(base, sources, name_groups=groups, skip=skip, number=settings.answer_check_number),
            )
    if not has_answer_body(fixed):
        fixed = text if set(check.kinds) <= {"name", "citation"} and has_answer_body(text) else empty_text
    elif fixed != text and _FRAGMENT_OPENING.match(fixed) and not _FRAGMENT_OPENING.match(text):
        # 先頭の答えの文を落として、「※…」「なお、…」の添え書きだけが残った断片は、答えとして出さない
        logger.info("answer_check(turn): 答えの文が落ちて添え書きの断片だけが残ったので定型文にした")
        fixed = empty_text
    logger.info("answer_check(turn): 差し替え method=%s kinds=%s violations=%s", method, reasons, check.dumps())
    return fixed, reasons


async def _llm_rewrite(text: str, check: TurnCheck, llm, settings: Settings) -> str | None:
    """指摘を並べて1回だけ書き直させる（温度0・短い出力枠）。失敗・打ち切りは None。"""
    if llm is None:
        try:
            llm = llm_factory.build_rewrite_llm(settings)
        except Exception:
            logger.exception("書き直し用の LLM を作れなかった")
            return None
    prompt = "## 回答文\n" + text + "\n\n## 指摘\n" + "\n".join(describe_violations(check, text))
    try:
        reply = await asyncio.wait_for(
            llm.ainvoke([SystemMessage(content=REWRITE_INSTRUCTION), HumanMessage(content=prompt)]),
            timeout=settings.answer_rewrite_timeout_s,
        )
    except asyncio.CancelledError:
        raise
    except Exception:  # 書き直せなければ文を落とす
        logger.warning("answer_check(turn): 書き直しに失敗した", exc_info=True)
        return None
    meta = getattr(reply, "response_metadata", None) or {}
    if meta.get("finish_reason") == "length":
        return None
    out = str(getattr(reply, "content", "") or "")
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
    return out or None


def strip_plan_narration(text: str) -> str:
    """事実の段落からプランの説明の文を除く（説明はコードが書く。LLM には書かせない）。"""
    kept = [
        s
        for s in split_sentences(text)
        if not (_PLAN_NARRATION.search(s) and not _FACT_HINT.search(s) and not FACT_WORDS.search(s))
    ]
    return tidy("".join(kept))


def keeps_fact_before_question(payload: PlanPayload, tools_used: Sequence[str], text_before_plan: str) -> bool:
    """plan_day の前に LLM が書いた本文を事実の段落として残すか（次の3条件）。

    1. plan_day の結果が聞き返しだけ（status が need_date か need_time で、枠が無い）。
    2. このターンで最初の plan_day より前に検索系のツール（SEARCH_TOOL_NAMES）が走った。
    3. plan_day の前に LLM が書いた本文が空でない。
    """
    if payload.status not in ("need_date", "need_time", "need_experience") or payload.slots:
        return False
    before = list(tools_used)
    if "plan_day" in before:
        before = before[: before.index("plan_day")]
    if not any(name in SEARCH_TOOL_NAMES for name in before):
        return False
    return bool(text_before_plan.strip())


async def fact_paragraph(
    text: str,
    tool_texts: list[str],
    user_text: str,
    messages: Sequence[Any],
    rewrite_llm,
    settings: Settings,
    lang: str = "ja",
) -> str:
    """プランと一緒に聞かれた事実の段落（LLM が書いたもの）を、通常のターンと同じ照合に通す。"""
    fact = strip_plan_narration(dedupe_repeated_answer(text))
    if not fact.strip():
        return ""
    if not settings.answer_check_enabled:
        return fact
    sources = turn_sources(tool_texts, user_text, messages, settings)
    try:
        replaced = await repair_turn_answer(
            fact,
            sources,
            data=get_planning_data(settings),
            rewrite_llm=rewrite_llm,
            settings=settings,
            empty_text=t("answer.fact_not_grounded", lang),
        )
    except asyncio.CancelledError:
        raise
    except Exception:  # 照合の失敗で会話を止めない
        logger.exception("answer_check(plan fact): 照合に失敗した")
        return fact
    result = replaced[0] if replaced is not None else fact
    if result == t("answer.fact_not_grounded", lang):
        topic = FACT_WORDS.search(user_text)
        if topic:
            result = (f"About {topic[0]}: " if lang == "en" else f"{topic[0]}については、") + result
    return result
