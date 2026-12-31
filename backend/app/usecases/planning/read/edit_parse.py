"""会話からプランの直しを読む（EditSpec）。直しの案への短い返事を保存された操作へ戻す関数もここ"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from functools import cache

from pydantic import BaseModel, Field

from app.schemas.plan import InterestTag, PlanPayload
from app.usecases.answers.caveats import EN_PLACE_ALIASES
from app.usecases.dialogue.plan_day_routing import question
from app.usecases.planning.core.dates import SunTimes, kanji_to_int, parse_time_text
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn, When
from app.usecases.planning.read.edit_remove import leftover_words, negated_removal, strong_removal, weak_removal
from app.usecases.planning.read.kind_words import kind_entry, kind_filter, said_kind
from app.usecases.planning.read.matching import evidence_ok, kana, mention_fold, mention_terms, place_aliases
from app.usecases.planning.read.preference_mentions import INTEREST_WORDS, mask_place_names
from app.usecases.planning.read.request_kind import YES, declined, short_reply

NATURE_TAGS: tuple[InterestTag, ...] = ("wetland_forest", "water", "mountain")


class EditContext(BaseModel):
    shown_ids: list[str]
    shown_titles: dict[str, str]
    prev_assistant: str = ""
    prev_user: str = ""
    # 体験ごとの時間帯（「午前のを替えて」「the morning one」の特定に使う）
    periods: dict[str, str] = Field(default_factory=dict)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def mentioned_tags(text: str) -> list[InterestTag]:
    # 「hot spring」は温泉で、水（湧水の spring）ではない
    t = re.sub(r"\bhot[ -]?springs?\b", "onsen", mask_place_names(_norm(text)))
    if re.search(r"自然|アウトドア|\b(?:nature|outdoors?)\b", t):
        return list(NATURE_TAGS)
    return [
        tag
        for tag, (ja, en) in INTEREST_WORDS.items()
        if re.search(ja + r"|\b(?:" + en + r")s?\b", t) or (tag == "onsen" and "入浴" in t)
    ]


def _matches(act, tags: Sequence[str]) -> bool:
    return not tags or bool({act.primary_tag, act.secondary_tag} & set(tags))


_ORIGIN_USE = re.compile(r"(?:から|より|発|を出発|出発|スタート|集合|で待ち合わせ|を起点|より出発)")


def mentions(text: str, data, ctx: EditContext | None = None) -> list[str]:
    """文に名前が出た体験の ID を、出現順に1つずつ返す（同じ場所の候補は表示中・関心・データ順で1つ）。"""

    @cache
    def fold(value):
        return kana(mention_fold(value))

    t = fold(text)
    hits = []
    excluded = {"鳥海山", "遊佐", "遊佐町", "chokai", "mount chokai", "mt. chokai", "yuza"}
    excluded.update(fold(en) for en, ja in EN_PLACE_ALIASES.items() if ja in excluded)
    excluded = {fold(term) for term in excluded}
    for index, act in enumerate(data.activities.values()):
        titles, sites = mention_terms(act, data)
        terms = titles | sites
        # データの正式名には施設の接頭辞があるため、別名辞書の短い見出しも照合する。
        for name, aliases in place_aliases().items():
            if any(fold(name) in fold(term) for term in terms):
                terms.update([name, *aliases])
        for en, ja in EN_PLACE_ALIASES.items():
            if any(fold(ja) == fold(term) for term in terms):
                terms.add(en)
        for term in terms:
            term = fold(term).strip()
            if len(term) < 2 or term in excluded:
                continue
            pattern = re.escape(term)
            if term.isascii() and term[0].isalnum():
                pattern = r"(?<!\w)" + pattern + r"(?!\w)"
            m = re.search(pattern, t)
            if m and term in {fold(x) for x in sites} and _ORIGIN_USE.match(t[m.end() :]):
                m = None  # 「道の駅象潟から行きたい」の場所名は出発地の言い方で、その場所にある体験（眺海の湯）の名指しではない
            if m:
                hits.append((m.start(), -len(term), index, act.id))
    # 同じ場所の候補は、表示中・種類・データ順で1つにする。
    out = []
    covered = []
    # 関心は元の文から読む（「さいくりんぐ」ではタグの語に当たらない）
    tags = mentioned_tags(text) if hits else []
    for pos, length, _, _aid in sorted(hits):
        if any(lo <= pos < hi for lo, hi in covered):
            continue
        candidates = [h for h in hits if h[0] == pos and h[1] == length]
        candidates.sort(
            key=lambda h: (not (ctx and h[3] in ctx.shown_ids), not _matches(data.activities[h[3]], tags), h[2])
        )
        chosen = candidates[0][3]
        covered.append((pos, pos - length))
        if chosen not in out:
            out.append(chosen)
    return out


_REMOVAL_TOPIC = re.compile(
    r"^(?:(?:やっぱり|やはり|あと|それと|それから|できれば|ちょっと|今回は|でも|じゃあ|では)[、,\s]*)*([^\s、,。.!?！？]{2,14}?)(?:は|を|も|が)"
)
_GENERIC_TOPIC = {
    "ガイド",
    "ツアー",
    "プログラム",
    "イベント",
    "アクティビティ",
    "施設",
    "体験",
    "散策",
    "見学",
    "温泉",
    "牧場",
    "神社",
    "公園",
    "湿原",
    "道の駅",
}  # どの体験の名前にも入る語は、外す体験の指し方にならない
_NOT_A_NOUN_TOPIC = r"^(?:それ|これ|あれ|その|この|あの|ここ|そこ|全部|すべて|もの|やつ|体験|場所)"


def _removal_topic(t: str) -> str:
    """外す言い方の前の話題（「乗馬は紅葉じゃないので外して」の乗馬）。読点で分けて、外す言い方のある節から後ろ向きに探す
    （「子どもは温泉に入らないから、あぽんは外して」はあぽん）。指示語・話題が無いときは空。"""
    seen_verb = False
    for seg in reversed(re.split(r"[、,]", t.strip())):
        has_verb = strong_removal(seg) or weak_removal(seg)
        seen_verb = seen_verb or has_verb
        m = _REMOVAL_TOPIC.match(seg.strip())
        if m and (has_verb or seen_verb):
            topic = m[1]
            return "" if len(topic) < 2 or re.match(_NOT_A_NOUN_TOPIC, topic) else topic
    return ""


def _name_words(aid: str, data) -> str:
    act = data.activities[aid]
    return kana(
        mention_fold(" ".join([act.name("ja"), str(act.raw.get("subcategory") or ""), *(act.raw.get("aliases") or [])]))
    )


def removal_target(t: str, whole: str | None, ctx: EditContext, data) -> str | None:
    """「X は紅葉じゃないので外して」の外す体験。文のどこかの名前（理由に出た紅葉→元滝伏流水）ではなく、外す言い方の前の話題（X）で決める。
    話題が名前・種類・枠の指し方に当たらないときは、プランの体験の名前にその語が入っているもの（乗馬→乗馬体験）が 1 つだけならそれ。
    話題が指示語（それ）・無いときは、文全体の読み（whole）のまま。話題はあるのに決まらないときは外さない（None）。"""
    en = re.search(
        r"\b(?:skip|remove|drop|delete|ditch|cut|take out|get rid of|leave out)\s+(?:the |a |an |my |that )?([a-z][a-z' -]*?)(?=\s+(?:since|because|as|and|but|so|to|for|from|please|now|instead|if|when|it|its|it's)\b|[.,!?;]|$)",
        t,
    )
    if en and t.isascii():  # 英語：外す言い方の後ろの名詞（pond walk）の語が、プランの体験の英語名に全部入っているもの
        words = en[1].split()
        named = [
            aid
            for aid in ctx.shown_ids
            if aid in data.activities
            and all(re.search(r"\b" + re.escape(w) + r"s?\b", data.activities[aid].name("en").lower()) for w in words)
        ]
        return named[0] if len(named) == 1 else whole
    topic = _removal_topic(t)
    if not topic:
        return whole
    found = edit_target(topic, ctx, data)
    if found is None:
        key = kana(mention_fold(topic))
        named = [aid for aid in ctx.shown_ids if aid in data.activities and key in _name_words(aid, data)]
        found = named[0] if len(named) == 1 else None
    return found


def removal_requested(text: str, data=None) -> bool:
    """体験を外す依頼か。「いらない」「no X」のような弱い言い方は、種類か体験の名前が文に出ているときだけ。外さないで・don't drop は外す依頼ではない。"""
    if strong_removal(text):
        return True
    if not weak_removal(text):
        return False
    if data is None:
        from app.catalog.activity_store import get_planning_data

        data = get_planning_data()
    t = _norm(text)
    named = mentions(t, data)
    topic = _removal_topic(t)
    if not (
        mentioned_tags(t)
        or named
        or (
            len(topic) >= 2
            and topic not in _GENERIC_TOPIC
            and any(kana(mention_fold(topic)) in _name_words(aid, data) for aid in data.activities)
        )
    ):
        return False
    if (
        t.isascii()
    ):  # 「no hot spring crowds」「I don't want to drive」のように対象に別の語が続くのは、体験を外す依頼ではない
        known = {w for tag in mentioned_tags(t) for w in re.findall(r"[a-z]+", INTEREST_WORDS[tag][1])} | {
            "hot",
            "spring",
            "springs",
            "onsen",
        }
        known |= {w for aid in named for w in re.findall(r"[a-z]+", data.activities[aid].name("en").lower())}
        return not leftover_words(t, known)
    return True


def mentioned_activities(text: str, data) -> list[str]:
    """体験名・場所名・別名の出現順。地名だけは対象にしない。"""
    return mentions(text, data)


def resolve_reference(text: str, ctx: EditContext, data, tags: Sequence[str] | None = None) -> str | None:
    """直前の案内を優先して指示語を解く。候補が無ければ前の発話を読む。"""
    wanted = tags if tags is not None else mentioned_tags(text)
    for previous in (ctx.prev_assistant, ctx.prev_user):
        priority = re.findall(
            r"([^。!?！？\n]+?)(?:はもうプランに入っています|を(?:夜|夕方|午前|午後|朝)に移しましょうか)", previous
        )
        for passage in [*priority, previous]:
            for aid in mentions(passage, data, ctx):
                if _matches(data.activities[aid], wanted):
                    return aid
    return None


ADD = r"入れ(?:て(?!いません|いない|ない)|たい|られ|ません(?=か)|ましょう)|組み込(?:んで|みたい|め)|追加(?:して|したい|でき)|加え(?:て|たい|られ)|足し(?:て|たい)|足せ(?:る|ます)|寄りたい|行きたい|増やして|増やしてください"
# 「温泉は最後にして、午後に入れるようにしてね」は移す依頼（関心の表明ではない）
_MOVE = r"移して|(?:夜|夕方|午後|午前|朝)にして|最後に(?:して|回して)|後回しに|(?:夜|夕方|午後|午前|朝)に(?:入れる|回して|回す|行ける|寄れる)"
_OTHER = (
    r"入れなくて(?:いい|よい)|別の(?:もの|体験|場所|やつ)?に(?:して|変更|$)|外して|なしで|やめて|替えて|換えて|変えて|入れ替え|代わりに|"
    + _MOVE
    + r"|残して|延ばして|伸ばして|遅くまで|帰りたい|早めに終わりたい|早(?:め|く)(?:に)?(?:終わ|帰|切り上げ)"
)
_EN = r"\b(?:finish|end|wrap up|get back|be back|head back)\s+(?:a bit |a little |much )?(?:earlier|sooner)\b|\b(?:add|include|put|fit\s+in|one\s+more|another|remove|drop|skip|take\s+out|replace|swap|switch|move|stay\s+until|extend|shorten|keep)\b"
_MORE = r"もう\s*(?:1つ|一つ|ひとつ|いっこ|1こ|1個|一個|一か所|1か所|一箇所)|もっと入れて|\b(?:one more|another)\b"


def edit_clauses(text):
    return [c.strip() for c in re.split(r"[。．!?！？;；]|(?<=\.)(?=\s)|\b(?:but|and)\b", _norm(text)) if c.strip()]


def quoted_question(text: str) -> bool:
    """注記ボタン由来の説明依頼は、引用内の動詞を操作として読まない。"""
    t = _norm(text).strip()
    return t.startswith("※") or bool(
        re.search(r"(?:について詳しく教えて(?:ください)?|ってどういうこと|とは|って何)[?？。!！]*$", t)
    )


def operation_text(text: str) -> str:
    return re.sub(
        r"入れて(?:いません|いない|ない)|入れ(?:ません(?!か)|ない)|入らない|"
        r"組み込まれて(?:いない|いません)|組み込まない|追加しない",
        "",
        text,
    )


def explicit_operation(text):
    if quoted_question(text):
        return False
    text = operation_text(text)
    # 1つの節の助言の問いが、別の節の依頼を打ち消さないようにする
    return any(
        (
            re.search(ADD + "|" + _OTHER + "|" + _EN + "|早めて|にして", re.sub(r"季節を変えて", "", c))
            or (removal_requested(c) and removal_requested(text))
        )
        and not re.search(r"何|どう|[?？]|\b(?:should|how|what|why)\b", c)
        for c in edit_clauses(text)
    )


def is_plan_reflection(text: str) -> bool:
    t = _norm(text).replace("’", "'")
    if explicit_operation(t) or re.search(r"[?？]|何|どう|\b(?:what|how|should|can|could)\b", t):
        return False
    return bool(re.search(r"楽しそう|しちゃう|出かけちゃう|it.d be fun to|i.ll always", t))


def is_plan_question(text: str, *, intake: bool = False) -> bool:
    t = _norm(text)
    if quoted_question(t):
        return True
    if explicit_operation(t):
        return False
    if intake:
        # 「どれでもよいですか？」「何でもいいです」は問いへの答え（こだわり無し）であって情報の質問ではない
        if re.search(
            r"どれでも|何でも|なんでも|どっちでも|どちらでも|お任せ|おまかせ|\b(?:any(?:thing)? is fine|either is fine|whichever)\b",
            t,
        ):
            return False
        if question(t) or re.search(
            r"大丈夫|天気|降水|気温|時間|営業|料金|駐車|トイレ|行き方|"
            r"\b(?:weather|forecast|temperature|rainfall|opening hours|fees|parking|toilets?|directions)\b",
            t,
        ):
            return True
    return bool(
        re.search(
            r"由来|名前.*(?:何|なに|不思議)|何分|何時間|どのくらいかかる|"
            r"(?:雨|雷|暗|天気).*(?:方がいい|ほうがいい|どうする|どうしたら)|"
            r"\bshould (?:we|i)\b|\b(?:how long|how much time)\b|"
            r"\b(?:where(?:'s| does)|what).*(?:name|come from)|\bname\b.*\bwhere\b",
            t,
        )
    )


_KEEP = r"残して(?:おいて)?|\bkeep\b"
_KEEP_SCOPE = r"だけ|のみ|以外|ほか|他|\b(?:only|just|rest|else|others?)\b"  # 「温泉だけ残して」「keep the rest」は残す範囲を決める直し


def is_edit_request(text: str, lang: str = "ja") -> bool:
    """場所を探す問いや好みの表明と、操作の依頼を区別する。"""
    t = _norm(text)
    if is_plan_question(t) or is_plan_reflection(t):
        return False
    if re.search(r"どうですか|営業時間|(?:場所|ところ|温泉|滝).*はありませんか|どこか寄れる", t):
        return False
    # 別の日・別のプランの相談（「another day」「別の日も」）は直しではなく新しい相談
    if re.search(
        r"別の日|ほかの日|他の日|\banother\s+(?:day|date|plan|trip|weekend)\b|\b(?:a|one)\s+more\s+(?:day|plan|trip)\b",
        t,
    ):
        return False
    if re.search(
        r"入れないで|追加しないで|組み込まないで|\b(?:do not|don.t)\s+(?:add|include|remove|move)", t
    ) or negated_removal(t):
        return False
    operation = operation_text(t)
    if not re.search(_KEEP_SCOPE, t):
        operation = re.sub(
            _KEEP, " ", operation
        )  # 「温泉は残して」「keep the hot spring」は、今のままでという言い方で、直しの依頼ではない
    return bool(
        re.search(ADD + "|" + _OTHER + "|" + _EN + "|" + _MORE + "|反映して|反映してください", operation)
    ) or removal_requested(t)


def _when(t: str) -> When | None:
    for pattern, value in (
        (r"夕方|夜|\b(?:evening|night)\b", "evening"),
        (r"午後|昼から|\bafternoon\b", "afternoon"),
        (r"朝|午前|\bmorning\b", "morning"),
    ):
        if re.search(pattern, t):
            return value
    return None


def _slot_reference(t: str, ctx: EditContext) -> str | None:
    """「午前の」「最初の」「the morning one」「the last one」のような枠での指し方。"""
    if not ctx.shown_ids:
        return None
    if re.search(
        r"最後の(?:場所|体験|立ち寄り|もの|やつ|を|は)?|\b(?:the )?last (?:stop|one|activity|experience)\b", t
    ):
        return ctx.shown_ids[-1]
    if re.search(
        r"最初の(?:場所|体験|立ち寄り|もの|やつ|を|は)?|\b(?:the )?first (?:stop|one|activity|experience)\b", t
    ):
        return ctx.shown_ids[0]
    word = re.search(
        r"(午前|朝|午後|昼から|夕方|夜)の(?:体験|もの|やつ|立ち寄り|場所|スポット|ほう|方)?(?=を|は|が|も|$|[、,\s])"
        r"|\b(?:the )?(morning|afternoon|evening)\s+(?:one|stop|activity|experience)\b",
        t,
    )
    if word:
        label = word.group(1) or word.group(2)
        period = {
            "午前": "morning",
            "朝": "morning",
            "午後": "afternoon",
            "昼から": "afternoon",
            "夕方": "evening",
            "夜": "evening",
        }.get(label, label)
        for aid in ctx.shown_ids:
            if ctx.periods.get(aid) == period:
                return aid
    return None


_EN_KIND_JA = {"waterfall": "滝", "lake": "湖", "sea": "海", "coast": "海", "shrine": "神社", "temple": "寺"}


def narrow_to_kind(t: str, tags: Sequence[InterestTag], ids: list[str], data) -> list[str]:
    """種類の語（海・神社…）が文にあって、ids にその語に当たる体験（kind_words の規則）が1つも無いとき、そのタグだけで当たる体験
    （水のタグだけの丸池様を「海」で）を除く。語のタグでない別の種類（「海と温泉」の温泉）は残す。語に当たるものがあれば何も変えない。"""
    word = said_kind(t, removal=True)
    entry = kind_entry(word, removal=True) if word else None
    if entry is None or kind_filter(word or "", ids, data, removal=True):
        return ids
    others = [x for x in tags if x != entry[0]]
    return [aid for aid in ids if others and _matches(data.activities[aid], others)]


def _narrow_by_kind_word(same: list[str], tags: Sequence[InterestTag], t: str, data) -> list[str]:
    """言った語が名前・種類（subcategory・別名）に入っている体験が1つだけならそれに絞る。英語は名前か、対応する日本語の語で見る。"""
    text = _norm(t)
    words = [
        m[0]
        for tag in tags
        for m in [re.search(INTEREST_WORDS[tag][0] + r"|\b(?:" + INTEREST_WORDS[tag][1] + r")s?\b", text)]
        if m
    ]

    def hit(aid: str) -> bool:
        act = data.activities[aid]
        ja = " ".join([act.name("ja"), str(act.raw.get("subcategory") or ""), *(act.raw.get("aliases") or [])])
        en = act.name("en").lower()
        return any(w in ja or w.lower() in en or _EN_KIND_JA.get(w.lower().rstrip("s"), "\0") in ja for w in words)

    named = [aid for aid in same if hit(aid)]
    return named if len(named) == 1 else same


_WISH_LEAD = re.compile(
    r"^[、,\s]*(?:その)?(?:代わりに|かわりに|あと|それと|それから|そして|また|and|then|instead,?)\s*"
)
_COUNT_JA = r"(?:[0-9１-３一二三](?:つ|か所|ヵ所|個|件))?"
_ADD_JA = r"(?:入れ(?![替換])|追加|加え|足し|組み込|お願い|見たい|見に行きたい|行きたい|体験したい)(?!ない|なくて|ず|ません|たくない)"
_WISH_JA = re.compile(
    r"^(.+?)(?:に関する|に関連する|に関わる|についての?|のような|みたいな)?(?:もの|体験|こと|場所|ところ|スポット)?(?:を|も|が)?\s*"
    + _COUNT_JA
    + r"\s*"
    + _ADD_JA
)
_WISH_EN = re.compile(
    r"\b(?:add|include|put\s+in|fit\s+in)\s+(?:in\s+)?(?:(?:something|anything|an?\s+(?:experience|place|spot|activity)|one)\s+(?:about|related\s+to|with|involving|on|like)\s+|an?\s+|the\s+)?(.+?)(?:\s+(?:instead|please|too|as\s+well)\b.*)?[.!]*$"
)
# 入れたくない言い方（「鮭は入れないで」「鮭は要らない」「don't add salmon」）
_WISH_NEGATED = re.compile(
    r"入れ(?:ない|なくて)|要らない|いらない|不要|やめ|(?:don't|do not|dont|never|no need to|without)\b[^.]*\b(?:add|include|put)"
)
# 語のまわりの言い回し（「鮭が見られる場所」「鮭っぽいところ」「a salmon experience」「something cat related」）を落とす
_NOUN_TAIL_JA = re.compile(
    r"(?:[がを]?(?:見られる|見れる|見える|見学できる|体験できる|楽しめる|食べられる|行ける|遊べる)|っぽい|みたいな|のような|らしい|の?(?:イベント|体験|もの|ところ|場所|スポット|施設|アクティビティ|プログラム))+$"
)
_NOUN_HEAD_EN = re.compile(
    r"^(?:(?:something|anything)\s+(?:about|related\s+to|with|involving|on|like)\s+)?(?:(?:an?|the|some|any|something|anything)\s+)*|^(?:places?|spots?)\s+(?:where|to|for)\s+(?:i|we|you)?\s*(?:can\s+)?(?:see|watch|view|visit|try|do|eat|enjoy)\s+(?:the\s+)?"
)
_NOUN_TAIL_EN = re.compile(
    r"(?:\s+(?:experiences?|places?|spots?|activit(?:y|ies)|things?|stuff|related|watching|viewing|tours?))+$"
)
_WISH_SPLIT = re.compile(
    r"\s*(?:、|,|と(?!ころ|いう)|や|および|＆|&|\band\b|\bplus\b)\s*"
)  # 「景色のいいところ」の「と」で切らない


# 入れたいものを言っていない語（「何か」「別のもの」）
_WISH_VAGUE = re.compile(
    r"何か|なにか|何でも|なんでも|別の(?:もの|体験|場所)?|ほかの(?:もの|体験|場所)?|他の(?:もの|体験|場所)?|適当(?:に|な(?:もの|体験))?|もう(?:1つ|一つ|ひとつ|1か所|一か所)?|おすすめ(?:の(?:もの|体験))?|いい感じのもの|it|that|this|one|something|anything|something else|another(?: one)?|another stop|one more|a different one|(?:the )?same|(?:something|anything)(?: fun| nice| good| interesting| different| new)?"
)


def _wish_noun(word: str) -> str:
    """入れたいものの名詞部分（言い回しを落とす）。"""
    word = word.strip(" 、,.")
    word = (
        _NOUN_TAIL_JA.sub("", word)
        if not word.isascii()
        else _NOUN_TAIL_EN.sub("", _NOUN_HEAD_EN.sub("", _NOUN_HEAD_EN.sub("", word))).strip()
    )
    return (
        word.strip(" 、,.").removesuffix("の") if not word.isascii() else word.strip(" 、,.")
    )  # 「展望のところ」の「ところ」を落としたあとの「の」


def wish_word(clause: str) -> str:
    """「鮭に関するものを入れて」「add something about salmon instead」の、入れたいものの語（読めなければ・入れたくないなら空）。"""
    t = _WISH_LEAD.sub("", _norm(clause).strip())
    if _WISH_NEGATED.search(t):
        return ""
    m = _WISH_JA.search(t) or _WISH_EN.search(t)
    if not m or _WISH_VAGUE.fullmatch(m[1].strip()):
        return ""
    word = _wish_noun(m[1])
    return "" if _WISH_VAGUE.fullmatch(word) else word


def wish_noun(phrase: str) -> str:
    """「温泉を鮭に変えて」の「鮭」のように、動詞の無い名詞句から入れたいものの語（読めなければ空）。"""
    word = _wish_noun(_norm(phrase).strip())
    return "" if _WISH_VAGUE.fullmatch(word) else word


def _wish_hits(word: str, ctx: EditContext, data, *, short_ok: bool = False) -> list[str]:
    """語に当たる体験の一覧。名前・別名・ローマ字（mentions）、なければ名前・種類の順。
    説明文では照合しない（「雨水」「熊野神社」「旧西村食堂」のような、ついでに出た語で無関係な体験を入れてしまうため）。"""
    names = mentions(word, data, ctx)
    if names:
        return names[:1]
    w = kana(mention_fold(word)).strip()
    if len(w) < 2 and not (
        short_ok and not w.isascii()
    ):  # 1字（雨・湖・熊）は他の語の一部に当たりやすい。候補を挙げるときだけ、日本語の種類（馬）に限って許す
        return []
    ascii_word = w.isascii()
    pattern = re.compile(r"\b" + re.escape(w) + r"(?:s|ing)?\b") if ascii_word else None

    def hit(aid: str) -> bool:
        act = data.activities[aid]
        if pattern:  # 英語名の（運営者名）と大文字の固有名（SEA TO SUMMIT）は、語の意味ではないので見ない
            return bool(pattern.search(re.sub(r"\([^)]*\)|\b[A-Z]{3,}\b", " ", act.name("en")).lower()))
        searched = (
            str(act.raw.get("subcategory") or "")
            if len(w) == 1
            else act.name("ja") + " " + str(act.raw.get("subcategory") or "")
        )  # 1字は種類だけ（酒田・矢島・遊佐町の一字に当てない）
        return w in kana(mention_fold(searched))  # 別名は mentions が見る（道路名の別名に「公園」が入る）

    return [aid for aid in data.activities if hit(aid)]


def _wish_one(word: str, ctx: EditContext, data) -> str | None:
    """語1つから体験を1つに決める。1件に決まるときだけ。"""
    found = _wish_hits(word, ctx, data)
    return found[0] if len(found) == 1 else None


def wish_choices(word: str, ctx: EditContext, data) -> list[str]:
    """1つに決まらない語（カヌー・馬・farm）に当たる体験の候補（2〜5件。多すぎる語は広い言い方なので空）。"""
    found = _wish_hits(word, ctx, data, short_ok=True)
    return found if 2 <= len(found) <= 5 else []


def wish_activities(word: str, ctx: EditContext, data) -> list[tuple[str, str | None]]:
    """入れたい語から（語, 体験ID。決まらなければ None）の一覧。「鮭と牧場」「salmon and a waterfall」は語ごとに。
    全部は決まらず、全体なら名前に当たるとき（「ジオガイドと歩く滝めぐり」）は全体で見る。"""
    parts = [_wish_noun(p) for p in _WISH_SPLIT.split(word)] if _WISH_SPLIT.search(word) else [word]
    parts = [p for p in parts if p and not _WISH_VAGUE.fullmatch(p)] or [word]
    found = [(p, _wish_one(p, ctx, data)) for p in parts]
    if len(parts) > 1 and any(aid is None for _, aid in found):
        whole = mentions(word, data, ctx)
        if len(whole) == 1:
            return [(word, whole[0])]
    out: list[tuple[str, str | None]] = []
    for p, aid in found:
        if aid is None or aid not in {a for _, a in out}:
            out.append((p, aid))
    return out


def edit_target(t: str, ctx: EditContext, data) -> str | None:
    """直しの対象の体験を、序数・名前・枠・指示語・種類の順に探す。決まらなければ None。"""
    # 順番での指し方（最後・真ん中・N 番目・次の）
    if ctx.shown_ids and re.search(r"最後の(?:場所|体験|立ち寄り)|\blast stop\b", t):
        return ctx.shown_ids[-1]
    if "真ん中" in t and len(ctx.shown_ids) % 2 == 1:
        return ctx.shown_ids[len(ctx.shown_ids) // 2]
    ordinal = re.search(r"(\d+|[一二三四五六七八九十]+)(?:番目|つ目)", t)
    if ordinal:
        number = int(ordinal[1]) if ordinal[1].isdigit() else kanji_to_int(ordinal[1])
        if 1 <= number <= len(ctx.shown_ids):
            return ctx.shown_ids[number - 1]
    en_ordinal = re.search(
        r"\b(?:the\s+)?(first|second|third|fourth|fifth|\d+(?:st|nd|rd|th))\s+(?:stop|one|place|activity|experience|spot)\b",
        t,
    )
    if en_ordinal:
        word = en_ordinal[1]
        number = (
            int(re.sub(r"\D", "", word))
            if word[0].isdigit()
            else ("first", "second", "third", "fourth", "fifth").index(word) + 1
        )
        if 1 <= number <= len(ctx.shown_ids):
            return ctx.shown_ids[number - 1]
    if re.search(r"次の", t) and len(ctx.shown_ids) > 1:
        return ctx.shown_ids[1]
    # 名前・枠・指示語・種類での指し方
    named = mentions(t, data, ctx)
    if named:
        return named[0]
    slot = _slot_reference(t, ctx)
    if slot:
        return slot
    tags = mentioned_tags(t)
    if re.search(r"そこ|そちら|さっきの|その|あの場所|\b(?:there|that place|that onsen|it)\b", t):
        return resolve_reference(t, ctx, data, tags)
    same = [aid for aid in ctx.shown_ids if aid in data.activities and tags and _matches(data.activities[aid], tags)]
    same = narrow_to_kind(t, tags, same, data)
    if len(same) > 1:
        same = _narrow_by_kind_word(
            same, tags, t, data
        )  # 同じ種類が複数でも、言った語（滝・waterfall）に当たるものが1つならそれ
    return same[0] if len(same) == 1 else None  # 同じ種類が複数あるときは決められない（最初のものを外さず、聞き返す）


def _until(t: str) -> int | None:
    # 日の入りを仮定せず、数値の時刻だけを既存の読み方へ渡す。
    # 時刻以外の数字（件数など）で、夜までを架空の日没に変換しない。
    clock = re.search(
        r"(?:午前|午後|朝|昼|夕方)?(?:\d{1,2}|[一二三四五六七八九十]+)時(?!間)(?:半|\d{1,2}分)?"
        r"|\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?"
        r"|\b\d{1,2}\s*[ap]\.?m\.?"
        r"|\b(?:until|till|by|at)\s+\d{1,2}(?::\d{2})?(?:\s*[ap]\.?m\.?)?\b",
        t,
    )
    if clock is None:
        return None
    literal = re.sub(r"[一二三四五六七八九十]+(?=時)", lambda m: str(kanji_to_int(m.group())), clock.group())
    result = parse_time_text(literal, SunTimes(0, 0, 0, 0))
    if result:
        value = result[1] if result[1] is not None else result[0]
        return value if value is not None and 0 <= value <= 1440 else None
    return None


def _text_edit(t: str, ctx: EditContext, data) -> EditSpec | None:
    """発話の文だけから直し（EditSpec）を読む。読めなければ None。"""
    when = _when(t)
    target = edit_target(t, ctx, data)
    if re.search(r"残して.*(?:ほか|他)|\bkeep\b.*\b(?:rest|change)\b", t):
        kept = [a for a in mentions(t, data, ctx) if a in ctx.shown_ids]
        if not kept and target in ctx.shown_ids:
            kept = [target]
        return EditSpec(op="keep", keep=kept) if kept else None
    # 帰着時刻の変更
    if re.search(r"延ば|伸ば|遅くまで|\b(?:extend|stay until)\b", t):
        return EditSpec(op="extend", until=_until(t))
    if re.search(
        r"帰りたい|早めに終わりたい|早(?:め|く)(?:に)?(?:終わ|帰|切り上げ)|\bshorten\b|\b(?:finish|end|wrap up|get back|be back|head back)\s+(?:a bit |a little |much )?(?:earlier|sooner)\b",
        t,
    ):
        return EditSpec(op="shorten", until=_until(t))
    # 入れ替え
    if (
        re.search(
            r"別の(?:もの|体験|場所|やつ)?に(?:して|変更|入れ替え|替え|換え|変え|$)|(?:を|は)(?:替えて|換えて|変えて|入れ替えて)$",
            t,
        )
        and target in ctx.shown_ids
    ):
        return EditSpec(op="replace", target=target)
    replacement = re.search(r"(.+?)(?:を)(.+?)(?:に(?:替えて|換えて|変えて))", t)
    alternative = re.search(r"(.+?)(?:の代わりに)(.+)", t)
    english = re.search(r"\b(?:replace|swap)\s+(.+?)\s+(?:with|for)\s+(.+)", t)
    parts = replacement or alternative or english
    if parts:
        old, new = parts.group(1), parts.group(2)
        old_id = edit_target(old, ctx, data)
        if old_id not in ctx.shown_ids:
            return None
        names = mentions(new, data, ctx)
        tags = [] if names else mentioned_tags(new)
        if not names and not tags:  # 「温泉を鮭に変えて」：種類ではなく、語から体験を1つに決める
            noun = wish_word(new) or wish_noun(new)
            names = [aid for _, aid in wish_activities(noun, ctx, data) if aid] if noun else []
            names = names if len(names) == 1 else []
        return EditSpec(op="replace", target=old_id, with_id=names[0] if names else None, tags=tags)
    # 外す・移す
    if removal_requested(t):
        target = removal_target(t, target, ctx, data)
        return EditSpec(op="remove", target=target) if target in ctx.shown_ids else None
    if re.search(_MOVE + r"|\bmove\b", t):
        # 「最後に」だけで時間帯の語が無ければ午後（日の終わりの側）に移す。
        when = when or ("afternoon" if re.search(r"最後|後回し", t) else None)
        return EditSpec(op="move", target=target, when=when) if target in ctx.shown_ids and when else None
    # 「他に」の前の体験は追加対象ではなく、残すもの。
    addition = re.search(r"(.+?)(?:の他に|に加えて|はそのままで)(.+)", t)
    en_addition = re.search(r"(.+?)\bas well as\s+(.+)", t)
    keep = []
    body = t
    if addition or en_addition:
        old, body = addition.groups() if addition else (en_addition.group(2), en_addition.group(1))
        old_id = edit_target(old, ctx, data)
        keep = [old_id] if old_id in ctx.shown_ids else []
    # 足す
    target = edit_target(body, ctx, data)
    tags = mentioned_tags(body)
    if re.search(_MORE, body):
        return EditSpec(op="add_one", tags=tags, when=when, keep=keep)
    if re.search(ADD + r"|\b(?:add|include|put|fit in)\b", body):
        if target and (not tags or mentions(body, data, ctx) or re.search(r"そこ|そちら|\b(?:that|there|it)\b", body)):
            return EditSpec(op="add", target=target, when=when, keep=keep)
        if tags:
            return EditSpec(op="add_one", tags=tags, when=when, keep=keep)
    return None


def parse_edit(text: str, ctx: EditContext, data, lang: str = "ja", llm: dict | None = None) -> EditSpec | None:
    """発話を優先し、根拠のある LLM の操作指定だけを補助として採る。"""
    t = _norm(text)
    if not is_edit_request(t, lang):
        return None
    parsed = _text_edit(operation_text(t), ctx, data)
    # 「もっと温泉に行きたい」「滝を見に行きたい」は好みの表明（関心の経路で組み直し、変わらなければ
    # add_one の案になる）。名指しが無く、足す動詞・「も」「もう1つ」が無い願望は直しにしない
    if (
        parsed is not None
        and parsed.op == "add_one"
        and not parsed.target
        and re.search(r"行きたい|寄りたい", t)
        and not re.search(_MORE + r"|入れ|組み込|追加|加え|足し|増や|にも|も(?:行き|寄り|見)", t)
    ):
        return None
    # LLM の操作指定は、発話に根拠があり対象が決まるときだけ採る
    if not isinstance(llm, dict):
        return parsed
    phrase = llm.get("target")
    if not isinstance(phrase, str) or not evidence_ok(phrase, text):
        return parsed
    target = edit_target(_norm(phrase), ctx, data)
    if not target:
        return parsed
    try:
        candidate = EditSpec(op=llm.get("op"), target=target, when=llm.get("when"), source="llm")
    except ValueError:
        return parsed
    if candidate.op in ("remove", "replace", "move", "keep") and target not in ctx.shown_ids:
        return parsed
    if parsed:
        if (
            parsed.op == candidate.op
            and parsed.target == target
            and (candidate.when is None or candidate.when == parsed.when)
        ):
            return parsed.model_copy(update={"source": "both"})
        return parsed
    return candidate


def edit_answer(shown: PlanPayload, text: str) -> EditSpec | None:
    """表示中の案への短い返事を、保存された操作へ戻す。"""
    q = shown.question
    if not q or q.kind != "edit":
        return None
    word = short_reply(text)
    yes = word in YES
    for i, option in enumerate(q.options):
        if option.action.kind == "edit" and (
            word == option.label.casefold() or (yes and i == 0 and q.key != "wish")
        ):  # 「どれにしますか？」への「はい」は答えにならない
            value = option.action.value
            assert isinstance(value, str)  # edit の選択肢は EditSpec.dumps() の文字列を持つ
            return EditSpec.loads(value)
    return _named_candidate(q, text) if q.key == "wish" else None


_ASKING = (
    r"[?？]|何|どう|いつ|どこ|なぜ|教えて|\b(?:what|when|where|which|who|why|how|is|are|do|does|can|could|should)\b"
)


def _named_candidate(q, text: str) -> EditSpec | None:
    """「どれを入れますか？」のあと、候補の名前だけを打ったとき、その候補を入れる選択として読む（問いの形は読まない）。"""
    from app.catalog.activity_store import get_planning_data

    t = _norm(text)
    if re.search(_ASKING, t):
        return None
    named = mentions(t, get_planning_data())
    specs = [
        EditSpec.loads(o.action.value) for o in q.options if o.action.kind == "edit" and isinstance(o.action.value, str)
    ]
    picked = [spec for spec in specs if spec.target in named]
    return picked[0] if len(picked) == 1 else None


def edit_turn_requested(turn: PlanTurn) -> bool:
    return (
        is_edit_request(turn.user_text)
        or bool(
            turn.plan_payload
            and turn.plan_payload.question
            and turn.plan_payload.question.kind == "edit"
            and (edit_answer(turn.plan_payload, turn.user_text) is not None or declined(turn.user_text))
        )
        or bool(
            ("移しましょうか？" in turn.prev_assistant or "Shall I move it to the evening?" in turn.prev_assistant)
            and short_reply(turn.user_text) in YES
        )
    )
