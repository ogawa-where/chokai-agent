"""「神社を入れて」「海に関するものを入れて」の種類の語に、名前・種類（subcategory）で本当に当たる体験を探す。
関心のタグ（歴史・水辺…）より狭い語だけを見る。タグだけで選ぶと、語から離れた体験（神社→旧青山本邸）が入るため。"""
from __future__ import annotations

from app.usecases.planning.read.edit_parse import wish_word
from app.usecases.planning.read.kind_words import kind_entry, kind_filter

MAX_CHOICES = 5  # これより多い語は、広く言っただけなのでタグで選ぶ


def kind_hits(word: str, data) -> list[str] | None:
    """種類の語に当たる体験の ID（規則は kind_words.kind_filter）。種類の語でなければ None。
    当たるものが MAX_CHOICES より多い語は、広く言っただけなので None。"""
    if kind_entry(word) is None:
        return None
    ids = kind_filter(word, data.activities, data)
    return ids if len(ids) <= MAX_CHOICES else None


def kind_wish(clause: str, data) -> tuple[str, list[str]] | None:
    """節の入れたい語が種類の語なら（語, 当たる体験の ID の並び）。種類の語でなければ None。"""
    word = wish_word(clause)
    hits = kind_hits(word, data) if word else None
    return None if hits is None else (word, hits)
