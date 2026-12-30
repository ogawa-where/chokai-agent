"""種類の語（神社・海・川…）が体験に当たるかの規則。入れる側（wish_kind）も外す側（edit_parse）も同じ規則で見る
関心のタグより狭い語だけを見る。タグだけで選ぶと、語から離れた体験（神社→旧青山本邸、海→丸池様）が当たるため。"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.schemas.plan import InterestTag
from app.usecases.planning.read.preference_mentions import mask_place_names

# 語（日本語・英語）→ (関心のタグ, 名前・種類に入っているはずの日本語)
KIND_WORDS: dict[str, tuple[InterestTag, str]] = {
    "神社": ("faith_history", "神社"),
    "shrine": ("faith_history", "神社"),
    "寺": ("faith_history", "寺"),
    "temple": ("faith_history", "寺"),
    "海": ("water", "海"),
    "sea": ("water", "海"),
    "coast": ("water", "海"),
    "海水浴場": ("water", "海"),
    "beach": ("water", "海"),
    "川": ("water", "川"),
    "river": ("water", "川"),
    "池": ("water", "池"),
    "lake": ("water", "池"),
}


# 外す側だけが見る語。入れる側は、滝に当たる体験が多いので種類の語にせず、水のタグで選ぶ
REMOVAL_KIND_WORDS: dict[str, tuple[InterestTag, str]] = {
    "滝": ("water", "滝"),
    "waterfall": ("water", "滝"),
}


def kind_entry(word: str, *, removal: bool = False) -> tuple[InterestTag, str] | None:
    key = re.sub(r"^お", "", word.strip().casefold())
    return KIND_WORDS.get(key) or (REMOVAL_KIND_WORDS.get(key) if removal else None)


def said_kind(text: str, *, removal: bool = False) -> str | None:
    """文に出ている種類の語（無ければ None）。英語は単語として、日本語は文字列として探す。removal なら外す側だけの語（滝）も見る。"""
    t = text.casefold()
    for word in KIND_WORDS | REMOVAL_KIND_WORDS if removal else KIND_WORDS:
        if re.search(rf"\b{word}\b", t) if word.isascii() else word in t:
            return word
    return None


def kind_filter(word: str, ids: Iterable[str], data, *, removal: bool = False) -> list[str]:
    """ids のうち、種類の語に当たる体験（種類のタグを持つもので、種類（subcategory）に語が入っているもの。1つも無いときだけ、名前に語が入っているもの）。
    removal（外す側）では、川は名前だけに入っているもの（丸池様・牛渡川の川名）を当てない。"""
    entry = kind_entry(word, removal=removal)
    if entry is None:
        return []
    tag, ja = entry
    hits = []
    for aid in ids:
        act = data.activities[aid]
        if tag not in (act.primary_tag, act.secondary_tag):
            continue
        sub = mask_place_names(str(act.raw.get("subcategory") or ""))
        name = mask_place_names(act.name("ja"))
        if ja in sub or (ja in name and not (removal and ja == "川")):
            hits.append((ja not in sub, aid))
    by_kind = [
        aid for named, aid in sorted(hits) if not named
    ]  # 種類に語が入っているものがあれば、名前にだけ入っているもの（海洋センター）は使わない
    return by_kind or [aid for _, aid in sorted(hits)]
