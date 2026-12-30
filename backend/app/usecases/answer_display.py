"""Final display cleanup, deliberately separate from grounding and repair."""

from __future__ import annotations

import re
import unicodedata
from datetime import date


def _japanese(char: str) -> bool:
    code = ord(char)
    return (
        0x3040 <= code <= 0x30FF
        or 0x31F0 <= code <= 0x31FF
        or 0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x20000 <= code <= 0x323AF
        or char in "々〆〇"
        or 0xFF66 <= code <= 0xFF9D
    )


_PARENS = re.compile(r"[^\S\r\n]*(?:\(([^()（）]*)\)|（([^()（）]*)）)")


def clean_english_answer(text: str) -> str:
    """Remove Japanese-only glosses from predominantly Latin answers.

    Count the prose without candidate glosses so repeated Japanese names do not
    determine the language. Require Japanese script inside a gloss: numeric and
    telephone parentheses must survive. Never normalize the returned text.
    """

    def removable(content: str) -> bool:
        return any(_japanese(c) for c in content) and all(
            _japanese(c)
            or c.isspace()
            or c.isdecimal()
            or (unicodedata.category(c).startswith("P") and (0x3000 <= ord(c) <= 0x303F or 0xFF00 <= ord(c) <= 0xFF65))
            for c in content
        )

    def replace(match: re.Match) -> str:
        # Only a gloss after English text: 「象潟口（鉾立）から」 is part of a Japanese name and stays.
        before = text[: match.start()].rstrip()
        after_latin = bool(before) and not _japanese(before[-1]) and before[-1] not in "（(「『"
        content = match[1] if match[1] is not None else match[2]
        if not after_latin:
            return match[0]
        if removable(content):
            return ""
        # 「(丸池神社の池・社叢, town designation No. 10)」→「(town designation No. 10)」
        m = re.match(r"^(.*?)\s*([,、;；])\s*(.+)$", content)
        head, sep, rest = (m[1], m[2], m[3]) if m else (content, "", "")
        if sep and removable(head) and not any(_japanese(c) for c in rest):
            opener, closer = ("(", ")") if match[1] is not None else ("（", "）")
            lead = match[0][: len(match[0]) - len(match[0].lstrip())]
            return f"{lead}{opener}{rest}{closer}"
        return match[0]

    cleaned = _PARENS.sub(replace, text)
    latin = sum("LATIN" in unicodedata.name(c, "") for c in cleaned if c.isalpha())
    other = sum(c.isalpha() and "LATIN" not in unicodedata.name(c, "") for c in cleaned)
    return cleaned if latin > other else text


def clean_user_wording(text: str) -> str:
    """Translate implementation vocabulary only after factual checks."""
    text = re.sub(
        r"\bthe knowledge(?: base)?\b",
        lambda m: "The park's materials" if m[0][0].isupper() else "the park's materials",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"(park's materials\s+(?:only\s+)?)(describes|states|says|contains|is)\b",
        lambda m: (
            m[1] + {"is": "are", "describes": "describe", "states": "state", "says": "say", "contains": "contain"}[m[2]]
        ),
        text,
    )
    for old, new in (
        ("ナレッジ", "公園の資料"),
        ("安全ゲートの考え方では、", "日帰りで回れる時間を考えると、"),
        ("安全ゲート", "安全のための条件"),
        ("ゲート", "条件"),
        ("推定終了時刻", "終了時刻の目安"),
        ("推定", "目安"),
        ("ツール", "確認の手順"),
        ("plan_day", "日帰りプラン作成"),
    ):
        text = text.replace(old, new)
    text = fix_iso_weekdays(text)
    original = text
    # 全称の言い切りは、確認できないと明示した項目と両立しない
    if re.search(r"確認できません|確認できな|記載はありません", text):
        text = re.sub(r"(?:両方とも|すべて|全て)(?:トイレ|授乳室|設備)の記載があります。[\s]*", "", text)
    if re.search(r"couldn.t confirm|could not confirm|not confirmed", text, re.I):
        text = re.sub(r"(?:Both|All) [^.!?\n]* (?:have|has) [^.!?\n]*[.!][\s]*", "", text)
    return preserve_answer_body(original, text)


_ISO_WEEKDAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})（[月火水木金土日]）")


def fix_iso_weekdays(text: str) -> str:
    """「2027-09-18（金）」のような日付つきの曜日を、日付から計算した曜日に直す。日付として読めないものはそのまま。"""

    def fix(m: re.Match) -> str:
        try:
            day = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return m[0]
        return f"{m[1]}-{m[2]}-{m[3]}（{'月火水木金土日'[day.weekday()]}）"

    return _ISO_WEEKDAY.sub(fix, text)


def preserve_answer_body(original: str, cleaned: str) -> str:
    """削除で注意書きだけ・一文だけになる場合は削除前に戻す。"""
    if not has_answer_body(cleaned) and has_answer_body(original):
        return original
    if original == cleaned:
        return cleaned
    sentences = lambda value: [p.strip() for p in re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)", value) if p.strip()]
    remaining = sentences(cleaned)
    caution_only = remaining and all(
        re.search(r"ご確認ください|窓口|案内表示|please.*(?:check|confirm)|check.*(?:locally|office)", p, re.I)
        for p in remaining
    )
    return original if len(sentences(original)) > len(remaining) and (len(remaining) <= 1 or caution_only) else cleaned


def has_answer_body(text: str) -> bool:
    prose = re.split(r"(?im)^\s*(?:出典|sources?|references?)\s*[:：]", text, maxsplit=1)[0]
    return any(
        p.strip()
        and not re.search(
            r"^(?:実際の有無は、|現地の|詳しくは|詳細は|最新の|Please\b|Check\b).*?(?:ご確認ください|窓口|案内表示|check|confirm|locally|office)",
            p.strip(),
            re.I,
        )
        for p in re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)|\n", prose)
    )
