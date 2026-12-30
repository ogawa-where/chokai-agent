"""続柄の語と人数の足し算で総人数と子どもの人数を決める（「娘2人と夫婦」→4人、"my wife and two kids" → 4人）

決められるときだけ答える。意味が一つに決まらない（「母と娘」「孫2人」「人数の無い子どもたち」）ときは None を返し、人数は聞き直す。
話し手は、「私・me・I」か「夫婦・couple」で数えるか、「妻・夫・wife・husband・友達」の相手として1人足す。
子どもがいる言い方（子ども・娘・息子・小学生…）だけを扱う。
"""

from __future__ import annotations

import re

from app.usecases.text import nfkc

_NUM = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "a": 1,
    "an": 1,
}


def _num(word: str) -> int:
    word = word.lower()
    return int(word) if word.isdigit() else _NUM.get(word, 0)


_N_JA = r"(?:\d+|[一二三四五六七八九十])"
_KID_JA = r"子ども|子供|こども|小学生|中学生|高校生|幼児|園児|赤ちゃん|娘|息子"
_KID_COUNT_JA = re.compile(
    rf"({_KID_JA})(?:たち)?(?:は|が|も)?({_N_JA})(?:人|名)|(子ども|子供|こども)(?:は|が|も)?(\d+)(?![\d歳才年さ])"
)
_KID_ONE_JA = re.compile(r"(?:娘|息子)(?!さん)")
_ADULT_JA = re.compile(rf"大人({_N_JA})(?:人|名)|大人(\d+)(?![\d歳才年])")
_FRIEND_JA = re.compile(rf"(?:友人|友達|友だち|ともだち)({_N_JA})(?:人|名)")
_SELF_JA = re.compile(r"私|僕|ぼく|わたし|自分|俺")
_PARENTS_JA = re.compile(r"両親|祖父母|祖父|祖母|父|母")
_UNSURE_JA = re.compile(
    r"孫|兄弟|姉妹|きょうだい|兄|姉|弟|妹|嫁|婿|旦那|主人|彼氏|彼女|同僚|仲間|友人|友達|友だち|ともだち|親|姪|甥|義|叔|伯|おじ|おば|じい|ばあ|じじ|ばば|ジイ|バア|ママ|パパ|カップル|知人|先輩|後輩|上司|先生|グループ|家族|一家|世代|全員|みんな|皆|ほか|他|など|近所|隣|知り合い|お友|同級生|親戚|いとこ|従兄|従姉|組"
)
# 続柄が誰の・誰が来ないか決められない言い方（「息子夫婦」「妻の母」「妻は来ない」「子ども2人は留守番」）
_AMBIGUOUS_JA = re.compile(
    r"(?:息子|娘|子ども|子供|孫|兄|姉|弟|妹|友人|友達)夫婦"
    r"|(?:[妻夫私僕]|子ども|子供|娘|息子|孫)の(?:両親|母|父|祖父母|祖父|祖母|友達|友人|友だち|ともだち|兄|姉|弟|妹)"
    r"|(?:妻|夫|夫婦|子ども|子供|こども|娘|息子|両親|母|父|友達|友人|私|小学生|中学生|高校生)[^。]{0,8}"
    r"(?:来ない|来ません|来られ|来れ|行かない|行きません|行けない|行けなく|留守番|いない|いません|不在|置いて|預け|抜き|以外|不参加|欠席|休み|都合)"
    r"|不参加|欠席|留守番|(?:妻|夫|子ども|子供|娘|息子|両親|母|父|友達|友人)(?:なし|無し)"
)
# 言い直し・選び直し（「夫婦と子ども2人、いや3人」「2人か3人」）。人数は決めない
_RESTATED_JA = re.compile(
    # 人数の語が続くときだけ（「山じゃなくて海」は人数の話ではない）
    r"(?:いや|やっぱ(?:り)?|やはり|間違え?|訂正|違う|じゃなくて|ではなく)[^。]{0,6}(?:\d|[一二三四五六七八九十]|大人|子ども|子供|夫婦|人)"
    r"|\d[〜~\-、]\d+(?:人|名)|人か[\d一二三四五六七八九十]|人から[\d一二三四五六七八九十]"
)
# おおよその言い方（「2人くらい」「多分」）。足し算は決めない（人数そのものは別の読み取りが使う）
_APPROX_JA = re.compile(r"くらい|ぐらい|ほど|程度|前後|以上|以下|かも|多分|たぶん|未定|まだ決")
_LEFTOVER_JA = re.compile(r"(?:\d+|[一二三四五六七八九十]+)(?:人|名|にん)|ふたり|ひとり|一人|二人")

_KID_EN = r"kids?|children|child|sons?|daughters?"
_KID_COUNT_EN = re.compile(
    rf"\b(\d+|one|two|three|four|five|six)\s+(?:little\s+|young\s+)?(?:{_KID_EN})\b(?![-'])", re.I
)
_KID_SINGLE_EN = re.compile(r"\b(?:my|our)\s+(?:little\s+|young\s+)?(?:son|daughter|child|kid)\b(?![-'])", re.I)
_ADULT_EN = re.compile(r"\b(\d+|one|two|three|four|five|six)\s+adults?\b", re.I)
_FRIEND_EN = re.compile(r"\b(\d+|one|two|three|four|five|six)\s+friends?\b", re.I)
_COUPLE_EN = re.compile(r"\b(?:my wife and i|my husband and i|my partner and i|a couple(?! of))\b", re.I)
_SPOUSE_EN = re.compile(r"\bmy\s+(?:wife|husband|partner|spouse|girlfriend|boyfriend|fianc[ée]e?)\b", re.I)
_PARENTS_EN = re.compile(r"\b(?:parents|mother|father|mom|dad)\b", re.I)
_UNSURE_EN = re.compile(
    r"\b(?:brother|sister|siblings?|cousins?|grand\w+|colleagues?|friends?|relatives?|in-laws?|neighbou?rs?|classmates?|roommates?|co-?workers?|niece|nephew|aunt|uncle|family|families|everyone|others?|more|another|extra|people|persons?|guests?|members?|group|team|couples?|seniors?|elderly|teens?|teenagers?|babies|baby|toddlers?|infants?)\b",
    re.I,
)
# 続柄の持ち主・来ない人が決められない言い方（"my wife's parents"、"my wife isn't coming"、"kids stay home"）
_NUM_EN = r"(?:\d+|one|two|three|four|five|six)"
_PARTY_EN = r"(?:wife|husband|partner|kids?|children|son|daughter|parents?|mom|dad|mother|father|friends?|me|i|we)"
# 言い直し・選び直し（"actually three kids"、"2 or 3 kids"）。人数は決めない
_RESTATED_EN = re.compile(
    rf"\b(?:actually|no,? wait|wait|sorry|i mean|correction|scratch that|instead)\b[^.;]{{0,25}}\b(?:{_NUM_EN}|adults?|kids?|children|people|persons?)\b"
    rf"|\b{_NUM_EN}\s+or\s+{_NUM_EN}\b|\b{_NUM_EN}\s*(?:to|-)\s*{_NUM_EN}\s+(?:adults?|kids?|children|people|persons?)\b|\bor\s+(?:{_NUM_EN}|another|an?)\s+(?:adults?|kids?|children|people|persons?)\b",
    re.I,
)
# おおよその言い方（"about 2 kids"、"maybe"）。足し算は決めない
_APPROX_EN = re.compile(
    rf"\b(?:maybe|perhaps|probably|possibly|not sure|might|tbd|at least|at most|up to|something like)\b"
    rf"|\b(?:about|around|approximately|roughly)\s+{_NUM_EN}\b",
    re.I,
)
_AMBIGUOUS_EN = re.compile(
    rf"\b(?:wife|husband|partner|friend|kid|son|daughter|parent)(?:'s|s')\b|\bkids'|\bchildren's"
    rf"|\b{_PARTY_EN}\b[^.;]{{0,25}}\b(?:not|never|stays?|staying|left|leaving|home|behind|without)\b"
    rf"|\b(?:not|no|never|without|except|excluding|leaving|leave|isn't|aren't|won't|can't|don't|doesn't)\b[^.;]{{0,25}}\b{_PARTY_EN}\b"
    rf"|n't\b[^.;]{{0,25}}\b(?:coming|come|joining|join|going|go)\b",
    re.I,
)
_LEFTOVER_EN = re.compile(
    r"\b(?:\d+|one|two|three|four|five|six)\s+(?:more|others?|people|persons?|of us|in total|total|guests?|members?|seniors?)\b|\b(?:total|in total|party of|group of|family of)\b",
    re.I,
)


def party_restated(text: str) -> bool:
    """人数を言い直している・選びきれていない発話（「大人2人子ども2人、いや大人3人」「2 or 3 kids」）。最初に見つけた数を人数にしない。"""
    plain = nfkc(text)
    return bool(_RESTATED_JA.search(re.sub(r"\s+", "", plain)) or _RESTATED_EN.search(plain))


_MARK_JA = re.compile(r"いや|やっぱ(?:り)?|やはり|間違え?|訂正|違う|じゃなくて|ではなく")
_MARK_EN = re.compile(r"\b(?:actually|no,? wait|wait|sorry|i mean|correction|scratch that|instead)\b", re.I)
_KIDS_JA = re.compile(rf"{_KID_JA}|家族|子連れ")
_KIDS_EN = re.compile(rf"\b(?:{_KID_EN}|family)\b", re.I)
_COUNT_JA = re.compile(rf"({_N_JA})(?:人|名)")
_COUNT_EN = re.compile(rf"\b({_NUM_EN})\s+(?:adults?|people|persons?|of us)\b", re.I)
_PARTY_WORDS = re.compile(rf"{_N_JA}(?:人|名)|大人|子ども|子供|夫婦|\b(?:adults?|kids?|children|people|of us)\b", re.I)


def party_talk(text: str) -> bool:
    """人数の話をしている発話か（言い直しの語は人数の話でなくても使うので、案内を出すかの判定に使う）。"""
    return bool(_PARTY_WORDS.search(nfkc(text)))


def restated_party(text: str) -> tuple[int, int | None] | None:
    """言い直しのあとに言った人数（総人数, 子どもの人数。子どもの人数が分からなければ None）。決められなければ None。

    言い直しのあとだけで続柄の足し算が決まるか、子どもに全く触れない発話のときだけ。「大人2人子ども2人、いや大人3人」は
    子どもが残るのか決められないので None（人数は聞き直す）。
    """
    plain = nfkc(text)
    for mark, body, kids, count in (
        (_MARK_JA, re.sub(r"\s+", "", plain), _KIDS_JA, _COUNT_JA),
        (_MARK_EN, plain, _KIDS_EN, _COUNT_EN),
    ):
        marks = list(mark.finditer(body))
        if not marks:
            continue
        head, tail = body[: marks[-1].start()], body[marks[-1].end() :]
        roster = roster_total(tail)
        if roster:
            return roster
        found = count.search(tail) or re.fullmatch(rf"[\s,:]*({_NUM_EN})[\s.!]*", tail, re.I)  # "actually 3" の数だけ
        if found and not kids.search(head) and not kids.search(tail):
            return _num(found[1]), None
        return None
    return None


_ADULTS_ONLY_JA = re.compile(rf"(?:大人)?({_N_JA})(?:人|名)(?:です|で|だけです|だけ)?[。.!]*")


def adults_only_reply(text: str) -> int | None:
    """「大人3人です」「3人です」だけの返事の人数（子どもや「くらい」などが付けば None。LLM に読ませる）。"""
    found = _ADULTS_ONLY_JA.fullmatch(re.sub(r"\s+", "", nfkc(text)))
    return _num(found[1]) if found and 1 <= _num(found[1]) <= 50 else None


def roster_total(text: str) -> tuple[int, int] | None:
    """（総人数, 子どもの人数）。子どもがいて、足し算で決められるときだけ。決められなければ None。"""
    plain = nfkc(text)
    return _roster_ja(re.sub(r"\s+", "", plain)) or _roster_en(plain)


def _roster_ja(t: str) -> tuple[int, int] | None:
    """日本語の文の（総人数, 子どもの人数）。"""
    if _AMBIGUOUS_JA.search(t) or _RESTATED_JA.search(t) or _APPROX_JA.search(t):
        return None
    t = re.sub(
        r"(?:小学生|中学生|高校生|幼児|園児)の(?=子ども|子供|こども)", "", t
    )  # 「小学生の子ども2人」の「小学生の」は修飾
    t = re.sub(rf"({_N_JA})(人|名)の({_KID_JA})", r"\3\1\2", t)  # 「2人の娘」は「娘2人」
    # 子ども → 大人 → 友人 → 夫婦・配偶者・話し手・親の順に数え、数えた語を除いていく
    kids = sum(_num(m[2] or m[4]) for m in _KID_COUNT_JA.finditer(t))
    rest = _KID_COUNT_JA.sub("", t)
    kids += len(_KID_ONE_JA.findall(rest))
    rest = _KID_ONE_JA.sub("", rest)
    if kids == 0 or re.search(_KID_JA, rest):
        return None  # 子どもがいない・人数の無い「子どもたち」「小学生と」
    adults = sum(_num(a or b) for a, b in _ADULT_JA.findall(rest))
    rest = _ADULT_JA.sub("", rest)
    friends = sum(_num(m) for m in _FRIEND_JA.findall(rest))
    rest = _FRIEND_JA.sub("", rest)
    couple = "夫婦" in rest
    rest = rest.replace("夫婦", "")
    spouses = len(re.findall(r"妻|夫", rest))
    has_self = bool(_SELF_JA.search(rest))
    parents = 0
    if _PARENTS_JA.search(rest):
        if not has_self:
            return None  # 「両親と子ども2人」の話し手が親か子か決まらない
        parents = sum(2 if w in ("両親", "祖父母") else 1 for w in _PARENTS_JA.findall(rest))
        rest = _PARENTS_JA.sub("", rest)
    if _UNSURE_JA.search(rest) or _LEFTOVER_JA.search(rest):
        return None
    adults += friends + spouses + parents + (2 if couple else 0) + (1 if has_self and not couple else 0)
    if not (couple or has_self or adults - friends - spouses - parents >= 1) and (spouses or friends):
        adults += 1  # 「妻と」「友達2人と」の相手の話し手
    if adults < 1:
        return None
    return adults + kids, kids


def _roster_en(t: str) -> tuple[int, int] | None:
    """英語の文の（総人数, 子どもの人数）。"""
    if _AMBIGUOUS_EN.search(t) or _RESTATED_EN.search(t) or _APPROX_EN.search(t):
        return None
    # 日本語版と同じ順に数える
    kids = sum(_num(m[1]) for m in _KID_COUNT_EN.finditer(t))
    rest = _KID_COUNT_EN.sub("", t)
    kids += len(_KID_SINGLE_EN.findall(rest))
    rest = _KID_SINGLE_EN.sub("", rest)
    rest = re.sub(
        r"\b(?:kids?|children)\s+(?:are|aged|ages?)\b[^.]*", "", rest, flags=re.I
    )  # 「kids are 8 and 5」は年齢の言い直し
    if kids == 0 or re.search(rf"\b(?:{_KID_EN})\b(?![-'])", rest, re.I):
        return None
    adults = sum(_num(m) for m in _ADULT_EN.findall(rest))
    rest = _ADULT_EN.sub("", rest)
    friends = sum(_num(m) for m in _FRIEND_EN.findall(rest))
    rest = _FRIEND_EN.sub("", rest)
    couple = bool(_COUPLE_EN.search(rest))
    rest = _COUPLE_EN.sub("", rest)
    spouses = len(_SPOUSE_EN.findall(rest))
    rest = _SPOUSE_EN.sub("", rest)
    has_self = bool(re.search(r"\b(?:me|i|myself)\b", rest, re.I))
    parents = 0
    if _PARENTS_EN.search(rest):
        if not has_self:
            return None
        parents = sum(2 if w.lower() == "parents" else 1 for w in _PARENTS_EN.findall(rest))
        rest = _PARENTS_EN.sub("", rest)
    if _UNSURE_EN.search(rest) or _LEFTOVER_EN.search(rest):
        return None
    counted = adults
    adults += friends + spouses + parents + (2 if couple else 0) + (1 if has_self and not couple else 0)
    if not (couple or has_self or counted >= 1) and (spouses or friends):
        adults += 1
    if adults < 1:
        return None
    return adults + kids, kids


# 友人の人数だけを言った発話（「友達4人で行きたい」「友人3人と車2台で」「私と友人3人」）。
# 友達・友人・仲間・同僚は同じに読み、話し手とあわせて N+1 人にする。
# 総人数を言っている・おおよそ・言い直し・来ない人がいる・ほかの同行者（足し算は roster_total）は、ここでは読まない。
_F_WORDS = r"(?:友人|友達|友だち|ともだち|仲間|同僚)"
_FRIENDS_JA = re.compile(rf"{_F_WORDS}(?:たち)?({_N_JA})(?:人|名|にん)")
_TOTAL_STATED_JA = re.compile(
    r"全部で|合計|計\d|みんなで|全員で|皆で|私(?:を|も)(?:入れ|含め)|自分(?:を|も)(?:入れ|含め)|含め(?:て|ると)|入れて\d|込み"
)
_OTHER_COMPANIONS_JA = re.compile(
    r"妻|夫|夫婦|子ども|子供|こども|娘|息子|母|父|両親|祖|孫|家族|恋人|彼氏|彼女|大人\d|兄|姉|弟|妹|犬|ペット"
)


def friends_count(text: str) -> int | None:
    """友人の人数（話し手を除く）。「友達4人で」「友人3人と」のように、友人の人数だけを言った発話のとき。それ以外は None。"""
    ja = re.sub(r"\s+", "", nfkc(text))
    found = _FRIENDS_JA.search(ja)
    if (
        not found
        or len(_FRIENDS_JA.findall(ja)) != 1
        or _TOTAL_STATED_JA.search(ja)
        or _OTHER_COMPANIONS_JA.search(ja)
        or _AMBIGUOUS_JA.search(ja)
        or _RESTATED_JA.search(ja)
        or _APPROX_JA.search(ja)
    ):
        return None
    n = _num(found[1])
    return n if 1 <= n <= 49 else None
