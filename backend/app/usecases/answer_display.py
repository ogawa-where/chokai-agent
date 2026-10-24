"""Final display cleanup, deliberately separate from grounding and repair."""
from __future__ import annotations

import re
import unicodedata


def _japanese(char: str) -> bool:
    code = ord(char)
    return (0x3040 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF
            or 0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF or 0x20000 <= code <= 0x323AF
            or char in "々〆〇" or 0xFF66 <= code <= 0xFF9D)


_PARENS = re.compile(r"[^\S\r\n]*(?:\(([^()（）]*)\)|（([^()（）]*)）)")


def clean_english_answer(text: str) -> str:
    """Remove Japanese-only glosses from predominantly Latin answers.

    Count the prose without candidate glosses so repeated Japanese names do not
    determine the language. Require Japanese script inside a gloss: numeric and
    telephone parentheses must survive. Never normalize the returned text.
    """
    def removable(content: str) -> bool:
        return any(_japanese(c) for c in content) and all(
            _japanese(c) or c.isspace() or c.isdecimal()
            or (unicodedata.category(c).startswith("P")
                and (0x3000 <= ord(c) <= 0x303F or 0xFF00 <= ord(c) <= 0xFF65))
            for c in content)

    def replace(match: re.Match) -> str:
        # Only a gloss after English text: 「象潟口（鉾立）から」 is part of a Japanese name and stays.
        before = text[:match.start()].rstrip()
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
