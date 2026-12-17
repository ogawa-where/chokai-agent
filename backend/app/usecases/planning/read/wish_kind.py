"""「神社を入れて」「海に関するものを入れて」の種類の語に、名前・種類（subcategory）で本当に当たる体験を探す。
関心のタグ（歴史・水辺…）より狭い語だけを見る。タグだけで選ぶと、語から離れた体験（神社→旧青山本邸）が入るため。"""
from __future__ import annotations

import re

from app.schemas.plan import InterestTag
from app.usecases.planning.read.edit_parse import wish_word
from app.usecases.planning.read.preference_mentions import mask_place_names

# 語（日本語・英語）→ (関心のタグ, 名前・種類に入っているはずの日本語)
_KIND_WORDS: dict[str, tuple[InterestTag, str]] = {
    '神社': ('faith_history', '神社'), 'shrine': ('faith_history', '神社'),
    '寺': ('faith_history', '寺'), 'temple': ('faith_history', '寺'),
    '海': ('water', '海'), 'sea': ('water', '海'), 'coast': ('water', '海'),
    '川': ('water', '川'), 'river': ('water', '川'),
    '池': ('water', '池'), 'lake': ('water', '池'),
}
MAX_CHOICES = 5  # これより多い語は、広く言っただけなのでタグで選ぶ


def kind_hits(word: str, data) -> list[str] | None:
    """種類の語に当たる体験の ID（種類のタグを持つもので、種類（subcategory）に語が入っているもの。1つも無いときだけ、名前に語が入っているもの）。
    種類の語でなければ None。当たるものが MAX_CHOICES より多い語は、広く言っただけなので None。"""
    entry = _KIND_WORDS.get(re.sub(r'^お', '', word.strip().casefold()))
    if entry is None:
        return None
    tag, ja = entry
    hits = []
    for aid, act in data.activities.items():
        if tag not in (act.primary_tag, act.secondary_tag):
            continue
        sub = mask_place_names(str(act.raw.get('subcategory') or ''))
        name = mask_place_names(act.name('ja'))
        if ja in sub or ja in name:
            hits.append((ja not in sub, aid))
    by_kind = [aid for named, aid in sorted(hits) if not named]  # 種類に語が入っているものがあれば、名前にだけ入っているもの（海洋センター）は使わない
    ids = by_kind or [aid for _, aid in sorted(hits)]
    return ids if len(ids) <= MAX_CHOICES else None


def kind_wish(clause: str, data) -> tuple[str, list[str]] | None:
    """節の入れたい語が種類の語なら（語, 当たる体験の ID の並び）。種類の語でなければ None。"""
    word = wish_word(clause)
    hits = kind_hits(word, data) if word else None
    return None if hits is None else (word, hits)
