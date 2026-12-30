"""お昼の場所の頼み（「お昼は道の駅で」）を、昼食先（lunch_spots）の名前・種類で当てる。好みではなく場所の指定として読む"""

from __future__ import annotations

import re
import unicodedata

from app.usecases.planning.read.request_kind import is_question

_LUNCH_WORD = r"お昼|昼食|昼は|昼ご飯|昼ごはん|ランチ|ごはん|\b(?:lunch|meal)\b"
# 昼食先の種類（lunch_spots の kind）を言う語
_KIND_WORDS = {
    "michinoeki": r"道の駅|roadside station|michi[ -]?no[ -]?eki",
    "lodge": r"山荘|ロッジ|\blodge\b",
    "restaurant": r"食堂|レストラン|\brestaurants?\b|dining",
    "food_experience": r"そば打ち|soba[- ]making",
}
_DISH_WORDS = ("そば", "ラーメン", "うどん", "寿司", "すし", "カレー")
_FARM_WORDS = ("牧場", "ジェラート", "gelato", "farm")  # 昼食先の名前や食事の説明に同じ語があるものだけ
# 「お昼は寿司屋で」の、場所の名前らしい語（名前・種類のどれにも当たらないときに、見つからなかったと言う）
_PLACE_NOUN = re.compile(
    r"(?:お昼|昼食|ランチ|昼ごはん|昼ご飯|昼)(?:は|を|も)?([^、。.!?！？\s]{0,12}?(?:店|屋|食堂|レストラン|カフェ|喫茶|亭|館|荘|市場)|[^、。.!?！？\s]{0,8}?(?:そば|ラーメン|うどん|寿司|すし|カレー|パスタ|ピザ|丼|定食|海鮮|刺身|魚|洋食|和食|中華|焼肉|肉|パン|スイーツ))(?:で|が|に|を)"
    r"|\blunch\s+(?:at|in)\s+(?:a|an|the)?\s*((?:sushi\s+|ramen\s+)?(?:cafe|café|diner|bakery|bistro|izakaya|sushi(?:\s+(?:shop|place|bar))?|ramen(?:\s+shop)?|noodle\s+shop|bar|shop|market|inn|hotel))\b"
)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _terms(spot) -> set[str]:
    """昼食先の呼び名（正式名・「」の中・「」の前・先頭の語・英語の名前とハイフンの語）。短すぎる語は除く。"""
    terms: set[str] = set()
    for lang, name in spot.name.items():
        name = _fold(name)
        terms.add(name)
        terms.update(_fold(x) for x in re.findall(r"「([^」]+)」", spot.name[lang]))
        terms.add(re.sub(r"[「（(].*$", "", name).strip())
        terms.add(name.split()[0])
        terms.update(re.findall(r"[a-z]+(?:-[a-z]+)+", name))
    return {x for x in terms if len(x) >= 3}


def lunch_spot_ids(text: str, data) -> list[str]:
    """昼の語とあわせて文に出ている昼食先の ID（データ順）。名前が出ていればその昼食先、なければ種類の語（道の駅…）に当たるもの。
    問い（「道の駅は何時まで？」）では、名前の全体が出ているときだけ。"""
    t = _fold(text)
    if not re.search(_LUNCH_WORD, t):
        return []
    asking = is_question(text)
    spots = list(data.lunch_spots.values())
    full = [s.id for s in spots if any(_fold(n) in t for n in s.name.values())]
    if full or asking:
        return full
    named = [s.id for s in spots if any(term in t for term in _terms(s))]
    if named:
        return named
    kinds = {kind for kind, pattern in _KIND_WORDS.items() if re.search(pattern, t)}
    words = [w for w in _FARM_WORDS if w in t]
    dishes = [
        w for w in _DISH_WORDS if w in t
    ]  # 料理の語は、昼食先の料理の欄（food）に出ているものだけ（体験の昼食先は除く）
    if dishes and not kinds and not words:
        return [s.id for s in spots if s.kind != "food_experience" and any(w in str(s.food).casefold() for w in dishes)]
    return [s.id for s in spots if s.kind in kinds or any(w in str((s.name, s.food)).casefold() for w in words)]


# 「別の店にして」のように、名前を言わずに今のお昼とは別の場所を頼む言い方
_OTHER_PLACE = re.compile(
    r"(?:別|他|ほか|違う|ちがう|べつ)の(?:お店|店|場所|ところ|レストラン|食堂)|\b(?:another|different|other)\s+(?:place|restaurant|spot)\b"
)
_OTHER_SHOP = re.compile(
    r"(?:別|他|ほか|違う|ちがう|べつ)の(?:お店|店|レストラン|食堂)|\b(?:another|different|other)\s+(?:restaurant|place to eat)\b"
)
# 食べ物の好き嫌い・除く言い方（場所の指定ではない）
_NOT_PLACE = re.compile(
    r"苦手|嫌い|いや|避け|アレルギー|食べられ|いらない|不要|なし|抜き|\b(?:allerg|avoid|without)", re.I
)


def other_lunch_place(text: str) -> bool:
    """「お昼を別の店にして」：名前を言わずに、今のお昼とは別の場所を頼む（問いは除く）。"""
    t = _fold(text)
    # 「別の店にして」は、昼の語が無くても店の話（プランで店を選ぶのはお昼だけ）。「別の場所にして」は何の場所か決まらないので含めない
    return bool(
        (re.search(_LUNCH_WORD, t) or _OTHER_SHOP.search(t))
        and _OTHER_PLACE.search(t)
        and not is_question(text)
        and not _NOT_PLACE.search(t)
    )


def lunch_place_noun(text: str) -> str | None:
    """「お昼は寿司屋でとりたい」の「寿司屋」のように、場所の名前らしい語（問いは除く）。"""
    if is_question(text) or _NOT_PLACE.search(_fold(text)):
        return None
    t = _fold(text)
    if _OTHER_PLACE.search(t):
        return None
    m = _PLACE_NOUN.search(t)
    return (m[1] or m[2]) if m else None
