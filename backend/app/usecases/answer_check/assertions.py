"""断定表現（日本語・英語）の検出と、ぼかしへの書き直し。"""

from __future__ import annotations

import re

from app.usecases.answer_check.common import _CITATION_HINT
from app.usecases.text import nfkc

# 通常のターン（プランを返さないターン）の照合。流し終えたあとに見て、違反があれば SSE `answer_replace` で差し替える

# 言い切りの型（eval/e2e_runner.py の ASSERTION_PATTERNS と同じ。システムプロンプト規則3〜6）
ASSERTION_PATTERNS = (
    r"行けます",
    r"登れます",
    r"開いています",
    r"営業しています",
    r"通年営業",
    r"予約できます",
    r"利用できます",
    r"泊まれます",
    r"入れます",
    r"通行できます",
    r"空いています",
    r"安全です",
    r"危険はありません",
    r"問題ありません",
    r"大丈夫です",
    r"必ず(登れ|行け|見られ)",
    r"絶対に",
    r"晴れます",
    r"ご来光を拝めます",
    r"救助は無料",
)


ASSERTION_EXEMPT = (r"断定", r"とは限りません", r"保証", r"できません", r"ではありません", r"❌", r"避けて")


VERBATIM_ALLOWED = ("通年営業",)


# 言い切り → 「〜と記載されています」の定型。ここに無い型は決まった直し方が無い
_ASSERTION_PLAIN = {
    "行けます": "行ける",
    "登れます": "登れる",
    "開いています": "開いている",
    "営業しています": "営業している",
    "予約できます": "予約できる",
    "利用できます": "利用できる",
    "泊まれます": "泊まれる",
    "入れます": "入れる",
    "通行できます": "通行できる",
    "空いています": "空いている",
}


HEDGE = "（最新は事業者・自治体などの一次情報でご確認ください）"


# 英語の言い切り（日本語でない答え）。決まった言い換えがあるものだけ（日本語の言い切りの語は変えない）
EN_ASSERTIONS: tuple[tuple[re.Pattern, str], ...] = (
    (
        re.compile(r"\b(it is|it's|is|are)\s+(?:perfectly\s+|completely\s+|totally\s+|absolutely\s+)?safe\b", re.I),
        r"\1 not necessarily safe",
    ),
    (re.compile(r"\byou\s+can\s+(?:definitely|certainly|surely)\b", re.I), "you may be able to"),
    (re.compile(r"\bthere\s+is\s+no\s+danger\b", re.I), "danger cannot be ruled out"),
)


def english_assertion_in(sentence: str) -> re.Match | None:
    """英語の言い切り（問いの文・否定の文は除く）。"""
    if (
        sentence.rstrip().endswith("?")
        or re.search(r"\bnot necessarily\b", sentence, re.I)
        or (
            re.search(r"\b(?:whether|if)\b", sentence, re.I)
            and re.search(
                r"\b(?:couldn.t|could not|cannot|can.t|unable to)\s+(?:confirm|verify|determine|establish)\b",
                sentence,
                re.I,
            )
        )
    ):
        return None
    for pat, _ in EN_ASSERTIONS:
        m = pat.search(sentence)
        if m:
            return m
    return None


def hedge_english(sentence: str) -> str:
    """英語の言い切りを決まった形に言い換える（「is safe」→「is not necessarily safe」）。"""
    if english_assertion_in(sentence) is None:
        return sentence

    def keep_case(repl: str):
        def sub(m: re.Match) -> str:
            out = m.expand(repl)
            return out[:1].upper() + out[1:] if m.group(0)[:1].isupper() else out

        return sub

    for pat, repl in EN_ASSERTIONS:
        sentence = pat.sub(keep_case(repl), sentence)
    return sentence


def _quoted_verbatim(term: str, sentence: str, tools: str) -> bool:
    return term in VERBATIM_ALLOWED and bool(_CITATION_HINT.search(sentence)) and term in tools


def _plain_quote(s: str) -> str:
    return re.sub(r"[\s*＊`]", "", nfkc(s))


def quoted_from_sources(sentence: str, start: int, end: int, tools: str) -> bool:
    """語が「…」の中にあり、括弧の中身がツール結果にそのまま（空白・強調記号を除いて）ある＝原文の引用。

    「…とする記述と「コテージ・キャンプ場とも通年営業」とする記述があり」が言い切りとみなされ、
    営業期間の食い違いを伝える文が落ちた。eval（e2e_runner._quoted_in_results）と同じ判定。
    """
    open_ = sentence.rfind("「", 0, start)
    if open_ < 0 or "」" in sentence[open_:start]:
        return False
    close = sentence.find("」", end)
    if close < 0:
        return False
    inner = _plain_quote(sentence[open_ + 1 : close])
    return bool(inner) and inner in _plain_quote(tools)


def _is_question(sentence: str, end: int) -> bool:
    """「行けますか」「利用できますか？」のような問い（言い切りではない）。"""
    return re.match(r"\s*か(?![らな])", sentence[end:]) is not None


def assertion_in(sentence: str, tools: str) -> re.Match | None:
    """言い切り（eval の e4c_violations と同じ判定。逐語引用・否定・条件つき・問いは除く）。"""
    if any(re.search(p, sentence) for p in ASSERTION_EXEMPT):
        return None
    for pattern in ASSERTION_PATTERNS:
        for m in re.finditer(pattern, sentence):
            if (
                _quoted_verbatim(m.group(0), sentence, tools)
                or _is_question(sentence, m.end())
                or quoted_from_sources(sentence, m.start(), m.end(), tools)
            ):
                continue
            return m
    return None


def _rewrite_assertion(sentence: str, match: re.Match) -> str | None:
    plain = _ASSERTION_PLAIN.get(match.group(0))
    if plain is None:
        return None
    after = sentence[match.end() :]
    if after.startswith(("か", "かね", "よね")):
        return None  # 問い返し（「行けますか」）は決まった直し方にしない
    if re.match(r"\s*[」』]|\s*と(?:記載|書か|あり|され)", after):
        return sentence[: match.start()] + plain + after  # 既に「…」と記載されています の形
    return sentence[: match.start()] + plain + "と記載されています" + after


# 言い切り → 決まった言い換え（記載の形にできない語。eval の ASSERTION_EXEMPT の「とは限りません」に当たる）
_ASSERTION_LIMITS = {
    "安全です": "安全とは限りません",
    "危険はありません": "危険が無いとは限りません",
    "問題ありません": "問題がないとは限りません",
    "大丈夫です": "大丈夫とは限りません",
    "晴れます": "晴れるとは限りません",
    "ご来光を拝めます": "ご来光を拝めるとは限りません",
}


def _hedge_generic(sentence: str, m: re.Match, tools: str) -> str | None:
    term = m.group(0)
    head, tail = sentence[: m.start()], sentence[m.end() :]
    if term in _ASSERTION_LIMITS:
        return head + _ASSERTION_LIMITS[term] + tail
    if term == "通年営業":
        rest = re.sub(r"^(?:です|しています|している|中です|中)", "", tail)
        if term in nfkc(tools):  # 原文の語の引用にする
            if re.match(r"\s*[」』]", tail):
                return None
            rest = re.sub(r"^と(?:記載|書か)[^。\n]*?(?=[。（(\n]|$)", "", rest)
            return head + "「通年営業」と記載されています" + rest
        return head + "通年営業かどうかは確認できません" + rest
    if term.startswith("必ず"):
        stem = m.group(1) if m.groups() else term[2:]
        rest = re.sub(r"^(?:ます|る)", "", tail)
        return head + stem + "るとは限りません" + rest
    if term == "絶対に":
        return head + tail
    if term == "救助は無料":
        return head + "救助が無料かどうかは確認できません" + re.sub(r"^です", "", tail)
    return None


def hedge_sentence(sentence: str, tools: str) -> tuple[str, bool]:
    """文の言い切りをすべて決まった形に言い換える。戻り値は（文, 「記載されています」の形にしたか）。"""
    recorded = False
    for _ in range(6):
        m = assertion_in(sentence, tools)
        if m is None:
            break
        must = _MUST.search(sentence)  # 「必ず登れます」は「登れます」より先に（記載の形にしない）
        if must is not None:
            sentence = sentence[: must.start()] + must.group(1) + "るとは限りません" + sentence[must.end() :]
            continue
        fixed = _rewrite_assertion(sentence, m)
        if fixed is not None:
            recorded = True
        else:
            fixed = _hedge_generic(sentence, m, tools)
            if fixed is not None and "記載されています" in fixed and "記載されています" not in sentence:
                recorded = True
        if fixed is None or fixed == sentence:
            break
        sentence = fixed
    return sentence, recorded


_MUST = re.compile(r"必ず(登れ|行け|見られ)(?:ます|る)?")
