"""「無い」と言い切った文の洗い出しと、LLM の書き直しの差し込み・検証。"""

from __future__ import annotations

import re

from app.usecases.answer_check.citations import SOURCE_LINE
from app.usecases.answer_check.common import (
    CITATION_HINT,
    NUM_TOKEN,
    PHONE_NUMBER,
    URL_PATTERN,
    dedupe_sentences,
    phone_norm,
    split_sentences,
)
from app.usecases.lang import JA, text_language
from app.usecases.text import nfkc, repeats_tail

# 「ナレッジに無い」という言い方（検索漏れで「確認できませんでした」と答えた）
_ABSENCE = re.compile(
    r"(?:ナレッジ|(?:手元の)?資料)で(?:は)?確認できな[^。\n]*"
    r"|確認(?:でき|が取れ)(?:ませんでした|ません|なかった|ていません)|確認できず"
    r"|(?:記載|記述|掲載|情報|規定)(?:が|は|も)?(?:ありません|ございません|ない|見当たり)"
    r"|明(?:示|記)されて(?:い|お)りません|明(?:示|記)されていません|見当たりません|見つかりません|見つかりませんでした"
    r"|載っていません"
)


def absence_sentences(text: str) -> list[str]:
    """「手元の資料では確認できませんでした」「記載がありません」のような、無いと述べる文。

    対象外の宣言（「岩木山は対象外」）と、一次情報の確認を促すだけの文は数えない。
    """
    sents = split_sentences(text)
    return [sents[i].strip() for i in absence_indices(text)]


def _balanced(s: str) -> bool:
    return s.count("（") + s.count("(") == s.count("）") + s.count(")")


# 「無い」と述べた文だけの差し替え（裏取りで答え全体を書き直すと、予約電話・遭遇時の動作など
# 問いの一部に答える行が落ちたため）
# 元の答えの、無いと述べた文以外にあれば、差し替えのあとにも残っているべき語（安全・予約に関わる行）
KEY_TERMS = (
    "完全予約制",
    "予約",
    "クマ",
    "遭遇",
    "後ずさり",
    "背中",
    "立入禁止",
    "禁止",
    "保険",
    "キャンセル",
    "ヘルメット",
)


_REPAIR_MARK = re.compile(r"^\s*[\[［【]\s*(\d+)\s*[\]］】]\s*", re.M)


_NO_CHANGE = re.compile(r"^\s*(?:変更なし|なし|該当なし|答えなし|no change|none|keep)\W*$", re.I)


_BULLET = re.compile(r"^(\s*(?:[-・*]|\d+[.)])\s+)")


_KEY_RUN = re.compile(r"[一-龯々〆ヶヵァ-ヺー]{2,}|[A-Za-z]{4,}|\d+(?:[.:：,]\d+)*")


def absence_indices(text: str) -> list[int]:
    """無いと述べた文の split_sentences の添字（absence_sentences と同じ文）。

    括弧の途中で切れた文（「…63名（…に基づく。」の「。」のあと）は、差し替えると括弧が崩れるので数えない。
    """
    out: list[int] = []
    for i, s in enumerate(split_sentences(text)):
        ns = nfkc(s)
        if _ABSENCE.search(ns) and not re.search(r"対象外|範囲外", ns) and _balanced(ns):
            out.append(i)
    return out


def parse_absence_repairs(reply: str, n: int) -> dict[int, str] | None:
    """「[1] 代わりの文」の形の返事を {0始まりの番号: 文} にする。印が1つも無ければ None。

    「変更なし」と書いた番号・範囲外の番号は入れない。
    """
    marks = list(_REPAIR_MARK.finditer(reply or ""))
    if not marks:
        return None
    out: dict[int, str] = {}
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(reply)
        body = reply[m.end() : end].strip()
        idx = int(m.group(1)) - 1
        if 0 <= idx < n and body and not _NO_CHANGE.match(body):
            out[idx] = body
    return out


def splice_absence_repairs(text: str, indices: list[int], repairs: dict[int, str]) -> str:
    """無いと述べた文（indices の順に 0, 1, …）を repairs の文で置き換える。ほかの文はそのまま。"""
    sents = split_sentences(text)
    for k, idx in enumerate(indices):
        if k not in repairs or idx >= len(sents):
            continue
        s = sents[idx]
        body = s.strip()
        lead = s[: len(s) - len(s.lstrip())]
        trail = s[len(s.rstrip()) :]
        new = repairs[k].strip()
        bullet = _BULLET.match(body)
        if bullet:
            lead += bullet.group(1)
            new = _BULLET.sub("", new)
        if bullet or not trail:  # 箇条書きの1行・段落の途中の文は1行にする
            new = re.sub(r"\s*\n\s*", "" if text_lang_ja(new) else " ", new)
        if body.count("**") % 2 != new.count("**") % 2:
            # 強調が次の文で閉じる（「**…確認できませんでした。** 実際の…」）。数をそろえて崩さない
            k = new.rfind("**")
            new = new[:k] + new[k + 2 :] if k >= 0 else "**" + new
        sents[idx] = lead + new + trail
    return "".join(sents)


def text_lang_ja(text: str) -> bool:

    return text_language(text) == JA


def key_facts(text: str, skip: list[int], sources: str = "") -> set[str]:
    """答えの、無いと述べた文（skip）以外にある電話番号・URL・数値・安全と予約の語。

    sources を渡すと、数値はそこにあるもの（根拠のある数値）だけにする。
    """
    kept = "".join(s for i, s in enumerate(split_sentences(text)) if i not in set(skip))
    norm = phone_norm(kept)
    facts: set[str] = set(PHONE_NUMBER.findall(norm)) | set(URL_PATTERN.findall(norm))
    src = phone_norm(sources).replace(",", "") if sources else ""
    for tok in NUM_TOKEN.findall(norm.replace(",", "")):
        if len(tok) >= 2 and (not sources or tok in src):
            facts.add(tok)
    facts |= {t for t in KEY_TERMS if t in kept}
    return facts


def missing_key_facts(original: str, skip: list[int], candidate: str, sources: str = "") -> list[str]:
    """元の答えにあった大事な事実（key_facts）のうち、candidate に無いもの。"""
    cand = phone_norm(candidate).replace(",", "")
    return sorted(f for f in key_facts(original, skip, sources) if f.replace(",", "") not in cand)


def _has_new_fact(sentence: str, original: str, sources: str) -> bool:
    orig, src = nfkc(original), nfkc(sources)
    return any(t in src and t not in orig for t in _KEY_RUN.findall(nfkc(sentence)))


def new_fact_sentences(original: str, candidate: str, new_sources: str) -> str:
    """candidate の文のうち、裏取りで新しく返った行（new_sources）の語を含み、元の答えに無い文。"""
    orig = nfkc(original)
    src = nfkc(new_sources)
    out: list[str] = []
    for s in split_sentences(candidate):
        ns = nfkc(s).strip()
        if not ns or ns in orig or (_ABSENCE.search(ns) and not CITATION_HINT.search(ns)):
            continue
        if SOURCE_LINE.match(ns) or re.match(r"^\s*[-・*]\s*`?\d{2}_[^\s]*\.md", ns):
            continue  # 出典の一覧の行
        if _has_new_fact(ns, orig, src):
            out.append(s.strip())
    return "\n".join(out)


def append_paragraph(text: str, para: str) -> str:
    """末尾の「出典:」の一覧があればその前に、無ければ末尾に段落を足す。"""
    para = para.strip()
    if not para:
        return text
    lines = text.rstrip().split("\n")
    at = len(lines)
    for k in range(len(lines) - 1, -1, -1):
        ln = lines[k]
        if SOURCE_LINE.match(ln):
            at = k
            break
        if ln.strip() and not re.match(r"^\s*[-・*]\s*", ln):
            break
    head = "\n".join(lines[:at]).rstrip()
    tail = "\n".join(lines[at:]).strip()
    return head + "\n\n" + para + ("\n\n" + tail if tail else "")


def repair_absence(original: str, reply: str, new_sources: str, tool_sources: str = "") -> str | None:
    """裏取りの返事（reply）で、無いと述べた文だけを直した本文。直すものが無ければ None。

    1. 「[n] 代わりの文」の形 → その文だけ置き換える（ほかの文はそのまま）
    2. 印の無い返事: 無いと述べた文が1つで返事が短ければ、その文の置き換えとみなす。
       それ以外（答え全体を書き直した返事など）は、裏取りで新しく返った語を含む文だけを段落として足す
    3. 直した本文が、元の答えの電話番号・URL・根拠のある数値・予約や安全の語（無いと述べた文のものを除く）
       を落としていれば、元の本文＋新しい事実の段落にする
    """
    idx = absence_indices(original)
    if not idx or not (reply or "").strip():
        return None
    sents = split_sentences(original)
    repairs = parse_absence_repairs(reply, len(idx))
    if repairs is None:
        body = reply.strip()
        absent_len = sum(len(sents[i]) for i in idx)
        if len(idx) == 1 and len(body) <= max(300, 3 * absent_len) and "\n\n" not in body:
            repairs = {0: body}
        else:
            para = new_fact_sentences(original, body, new_sources)
            return append_paragraph(original, para) if para else None
    # ほかの文と同じ文は繰り返さない。代わりの文の中で同じ文が2回出たら（LLM の繰り返し。
    # 祓川ヒュッテで「予約開始日・予約方法の記載が…」が2回）1回にする
    rest = re.sub(r"\s+", "", nfkc("".join(s for i, s in enumerate(sents) if i not in set(idx))))
    seen: set[str] = set()

    def keep(x: str) -> bool:
        key = re.sub(r"\s+", "", nfkc(x))
        # 先に入れた代わりの文の言い回しをそのまま繰り返しただけの文（「…については、手元の資料では確認できませんでした。
        # 手元の資料では確認できませんでした。」。裏取りの返事が短い印の無い文で、これが重なって本文に入った）も落とす
        if not key or key in rest or key in seen or any(repeats_tail(key, old) for old in seen):
            return False
        seen.add(key)
        return True

    repairs = {k: "".join(x for x in split_sentences(v) if keep(x)).strip() for k, v in sorted(repairs.items())}
    repairs = {k: v for k, v in repairs.items() if v}
    if not repairs:
        return None
    fixed = splice_absence_repairs(original, idx, repairs)
    if missing_key_facts(original, idx, fixed, tool_sources):
        para = "\n".join(repairs[k] for k in sorted(repairs))
        return dedupe_sentences(append_paragraph(original, para))
    return dedupe_sentences(fixed)
