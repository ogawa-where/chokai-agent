"""安全に関わる条件・同行者・車の有無の語を、LLM に頼らず発話からコードが拾う"""

from __future__ import annotations

import re

from app.usecases.text import nfkc

# 直後に続く否定（「犬は連れていかない」「車椅子は不要」「一人ではなく」）
NEG_AFTER_JA = re.compile(
    r"^(?:は|も|を|が|と|て|で)?(?:(?:い|行|来|こ)?(?:か(?:ない|ず|ね)|きません|ません)|ず|"
    r"な[いくし]|無[いくし]|じゃな|ではな|不要|必要な|いらな|いりませ|要らな|使わ|使いませ|使って(?:は)?(?:い)?な|しな|しませ|"
    r"留守番|置いて|預け|[^、。]{0,6}(?:待たせ|待って|待機))"  # 「犬は車で待たせる」は連れて入らない
)


COMPANIONS = re.compile(
    r"家族|子|娘|息子|母|父|両親|親|友|妻|夫|嫁|旦那|彼氏|彼女|孫|祖|仲間|同僚|兄|姉|弟|妹|みんな|皆で"
)


_SAFETY_WORDS: tuple[tuple[str, object, re.Pattern], ...] = (
    (
        "pets",
        True,
        re.compile(
            r"(?:愛犬|わんこ|ワンコ|わんちゃん|ワンちゃん)"
            r"|(?:犬|いぬ|イヌ|ペット|猫|ねこ|ネコ)(?:を|も|は|が)?(?:連れ|つれ|づれ|同伴|一緒|と|可|OK|同行)"
            r"|(?:犬|いぬ|イヌ|ペット|猫|ねこ|ネコ)(?=(?:は|を)?(?:留守番|置いて|預け))"
            # 「夏 犬 ふたり 車」「犬がいます」「犬でも大丈夫なところ」：単語だけの犬・ペット（犬山・犬吠埼・番犬・ペットボトルは除く）
            r"|(?<![番野])犬(?![山吠猿小種好])(?!(?:が|は)?(?:好き|嫌い|苦手|怖|アレルギー))|ペット(?!ボトル|ショップ|フード)"
        ),
    ),
    ("wheelchair", True, re.compile(r"車椅子|車いす|車イス|くるまいす|クルマイス")),
    (
        "has_75plus",
        True,
        re.compile(
            r"(?<!\d)(?:7[5-9]|[89]\d|1[01]\d)(?:歳|才)|(?<!\d)[89]0(?:代|歳代)|(?<!\d)[89]\d(?:過ぎ|すぎ)"
            r"|後期高齢|喜寿|傘寿|米寿|卒寿|白寿"
        ),
    ),
    (
        "youngest",
        "preschool",
        re.compile(r"未就学|幼児|赤ちゃん|赤ん坊|乳児|保育園|幼稚園|ベビーカー|(?<![\d.])[0-5](?:歳|才)|生後\d"),
    ),
    ("party_size", 1, re.compile(r"一人で|ひとりで|1人で|独りで|単独|ソロ|一人旅|ひとり旅|1人旅")),
)


# 安全条件は LLM に任せず、空白と語境界を残して照合する（英語版）
_SAFETY_WORDS_EN: tuple[tuple[str, object, re.Pattern], ...] = (
    ("wheelchair", True, re.compile(r"\bwheel\s?chair\b")),
    (
        "has_75plus",
        True,
        re.compile(
            r"\b(?:7[5-9]|[89]\d|1[01]\d)[\s-]*(?:years?[\s-]*old|y/?o)\b"
            r"|\b(?:grand\w*|mother|father|mom|mum|dad)\b[^.;!?]{0,14}?\b(?:7[5-9]|[89]\d)\b(?!\s*(?:%|percent|min|km|m\b|years? ago))"
            r"|\bover 75\b|\bin (?:his|her|their|my) (?:late seventies|seventies|eighties|nineties)\b"
        ),
    ),
    (
        "youngest",
        "preschool",
        re.compile(r"\b(?:toddler|baby|infant|preschool(?:er)?|stroller)\b|(?<![\d.])\b[0-5][\s-]*years?[\s-]*old\b"),
    ),
    ("pets", True, re.compile(r"\b(?:dog|dogs|puppy|cat|cats|kitten|pet|pets)\b")),
    ("party_size", 1, re.compile(r"\b(?:alone|solo|by myself|on my own)\b")),
)


# 料理・施設名（hot dog・pet cafe）や solo の修飾先（solo exhibition）を同行条件と誤認しない
_PET_COMPOUND_BEFORE_EN = re.compile(r"\b(?:hot|corn|chili)\s+$")


_PET_VENUE_AFTER_EN = re.compile(r"^\s+(?:\w+\s+)?(?:caf[eé]|stand|food|park|show|museum|island|statue)\b")


_SOLO_USE_AFTER_EN = re.compile(r"^\s+(?:artist|exhibition|exhibit|concert|album|show|performance|climb(?:er|ing)?)\b")


CHILD_JA = re.compile(
    r"子ども|子供|子連れ|こども|キッズ|娘|息子|小学生|中学生|高校生|幼児|園児|幼稚園|保育園|赤ちゃん|乳児|未就学"
)


# 「子ども2人」「小学生2人」は子どもの人数で、総人数ではない（「家族で小学生2人」を2人のグループにしない）
CHILD_COUNT_JA = re.compile(
    r"(?:子ども|子供|こども|小学生|中学生|高校生|幼児|園児|赤ちゃん|娘|息子|孫)(?:たち)?(?:は|が|も)?\s*([0-9]+|[一二三四五六七八九十]+)\s*(?:人|名)"
)


CHILD_NEG_JA = re.compile(
    r"抜き|なし|無し|いない|いません|連れて(?:行|い)か|置いて|預け|留守番|大人だけ|大人のみ|は来な|不在|以外"
)


COMPANIONS_EN = re.compile(
    r"\b(?:my|our) (?:mother|father|mom|dad|wife|husband|partner|kids?|children|son|daughter|friends?|family|parents?)\b"
    r"|\bwith (?:my|our|a|two|three)\b"
)


NEG_BEFORE_EN = re.compile(r"\b(?:no|not|without|won't|will not|can't|leave|leaving|isn't|aren't)\b")


NEG_AFTER_EN = re.compile(
    r"\b(?:stay(?:s|ing)?\s+(?:at\s+)?(?:home|behind)|be\s+left|(?:is|are)(?:n't| not)\s+coming|"
    r"won't\s+(?:come|be\s+(?:coming|there))|not\s+coming|can't\s+come|will\s+not\s+come)\b"
)


DAY_TRIP_ONLY = re.compile(
    r"泊|宿泊|連泊|\d+泊\d*日?"
    r"|\bovernight\b|\b(?:[1-9]|one|two|three|four|five)[- ]?nights?\b|\bstay(?:ing)?\s+(?:over|the\s+night|a\s+night|\d+\s+nights?)\b"
    r"|\b(?:[2-9]|two|three|four|five)[- ]?(?:nights?|days?)\s+(?:trip|tour|plan|itinerary)\b"
    r"|\bplan\s+(?:[2-9]|two|three|four|five)\s+days?\b"
)


# 車の有無も LLM が引数を埋めない回があるので、コードで拾う。
# 否定（なし・ない・公共交通）を先に見る。「電車で」「駐車場」「車椅子」の「車」は拾わない
_CAR_NO_JA = re.compile(
    r"(?<!電)(?<!列)(?<!駐)(?<!転)(?:車|くるま|クルマ)(?:が|は|を)?(?:ない|無い|なし|無し|使わない|持ってない|持っていない|出せない)"
    r"|レンタカー(?:は|も)?(?:なし|ない|借りない)|公共交通(?:機関)?(?:で|を使|のみ|だけ)|電車(?:とバス)?で|バスと電車で|バスで(?:行|回|移動)"
)


_CAR_YES_JA = re.compile(
    r"(?<!電)(?<!列)(?<!駐)(?<!転)(?:車|くるま|クルマ)(?:あり|有り|で(?!は|も|なく|ない|きな)|を(?:使|出)|が(?:ある|あります))"
    r"|(?:^|[、,。]|人|にん)(?:車|くるま|クルマ)(?:です|だけ|のみ)?(?=$|[、,。.!！])"
    r"|レンタカー(?!(?:は|も)?(?:なし|ない|借りない))|マイカー|自家用車|運転して"
)


_CAR_NO_EN = re.compile(
    r"\b(?:car[:,]?\s*no\b(?!\s+[a-z])|no car|without a car|car[- ]?free|(?:don'?t|do not|won'?t|will not) have a car|not driving|"
    r"by (?:public transport|train|bus)|public transport)\b"
)


_CAR_YES_EN = re.compile(
    r"\b(?:car[:,]?\s*(?:yes|ok)|(?:yes|yeah)[,.]?\s+(?:we\s+have\s+)?(?:a\s+)?car|by car|(?:we|i) (?:have|got|'ve got) a car|have a car|rental car|rent(?:ing)? a car|driving|"
    r"(?:we|i)(?:'ll| will) drive|(?:our|my) car)\b"
)


def car_mention(user_text: str) -> tuple[bool, str] | None:
    """発話から車の有無を拾う。(値, 根拠の語句)。無ければ None。否定が勝つ。"""
    t = re.sub(r"\s+", "", nfkc(user_text))
    english = nfkc(user_text).lower().replace("’", "'")
    # 日本語を先に、次に英語。どちらも否定を先に見る
    for pat, value in ((_CAR_NO_JA, False), (_CAR_YES_JA, True)):
        m = pat.search(t)
        if m:
            return value, m.group(0)
    for pat, value in ((_CAR_NO_EN, False), (_CAR_YES_EN, True)):
        m = pat.search(english)
        if m:
            return value, m.group(0)
    return None


def safety_mentions(user_text: str) -> dict[str, tuple[object, str]]:
    """発話から安全に関わる条件を拾う。{key: (value, 根拠の語句)}。

    否定（「犬は連れていかない」「車椅子は不要」）は真偽の項目なら False として返し、
    ほかの項目は拾わない。「一人で」は同行者の語（家族・母…）があれば拾わない。
    """
    t = nfkc(user_text)
    english = t.lower().replace("’", "'")
    t = re.sub(r"\s+", "", t)
    out: dict[str, tuple[object, str]] = {}
    # 日本語の語
    for key, value, pat in _SAFETY_WORDS:
        for m in pat.finditer(t):
            negated = bool(NEG_AFTER_JA.search(t[m.end() : m.end() + 12]))
            if negated:
                if isinstance(value, bool) and key not in out:
                    out[key] = (False, t[m.start() : m.end() + 6])
                continue
            if key == "party_size" and COMPANIONS.search(t):
                break
            if key == "party_size" and any(c.start() <= m.start() < c.end() for c in CHILD_COUNT_JA.finditer(t)):
                continue  # 「小学生1人で」は子どもの人数で、ひとりで行く意味ではない
            out[key] = (value, m.group(0))
            break
    # 英語の語
    for key, value, pat in _SAFETY_WORDS_EN:
        for m in pat.finditer(english):
            if key == "pets" and (
                _PET_COMPOUND_BEFORE_EN.search(english[: m.start()]) or _PET_VENUE_AFTER_EN.search(english[m.end() :])
            ):
                continue
            if key == "party_size" and m.group(0) == "solo" and _SOLO_USE_AFTER_EN.search(english[m.end() :]):
                continue
            before = " ".join(english[: m.start()].split()[-3:])
            after = " ".join(english[m.end() :].split()[:6])
            if NEG_BEFORE_EN.search(before) or (isinstance(value, bool) and NEG_AFTER_EN.search(after)):
                if isinstance(value, bool) and key not in out:
                    out[key] = (False, before + " " + m.group(0) + " " + after)
                continue
            if key == "party_size" and COMPANIONS_EN.search(english):
                break
            out[key] = (value, m.group(0))
            break
    return out


SAFETY_BOOLS = ("pets", "wheelchair", "has_75plus")


# 子どもの年齢・学年の言い方（「小学2年生」「5歳」「中1」）。同行者の自己紹介で、行程への好みではない
_CHILD_AGE = re.compile(
    r"(?<![\d.])\d{1,2}(?:歳|才|さい)|小学(?:生|[1-6一二三四五六]年)|小[1-6一二三四五六](?![\w])|中学(?:生|[1-3一二三]年)|高校(?:生|[1-3一二三]年)|年[少中長]"
    r"|\b(?:\d{1,2}[ -]?(?:years?[ -]?old|y/?o)|(?:first|second|third|fourth|fifth|sixth) grade)\b",
    re.I,
)


def companion_statement(user_text: str) -> bool:
    """同行者の知らせ（「祖母（80歳）も一緒です」「子どもが小学2年生です」「犬を連れていきます」）か。
    条件であって好みではないので、LLM の意図の判定が好みに取り違えても好みとして採らない。"""
    mentions = safety_mentions(user_text)
    if any(key in mentions and mentions[key][0] is True for key in ("has_75plus", "youngest", "pets", "wheelchair")):
        return True
    plain = nfkc(user_text)
    t = re.sub(r"\s+", "", plain)
    return bool(
        (_CHILD_AGE.search(t) or _CHILD_AGE.search(plain))
        and (CHILD_JA.search(t) or COMPANIONS.search(t) or COMPANIONS_EN.search(plain.lower()))
    )
