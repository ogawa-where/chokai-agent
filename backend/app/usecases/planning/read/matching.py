"""発話と語を照合する道具（LLM の evidence の照合、体験名・地名の読みと正規化、語の取り出し）"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from app.catalog.activity_store import Activity, PlanningData
from app.catalog.knowledge_store import load_aliases
from app.usecases.text import clip_words, nfkc

_PUNCT = re.compile(r"[\s「」『』（）()、。，．,.!！?？・…〜~\"'“”‘’ー-]")


def strip_punct_lower(text: str) -> str:
    """幅（NFKC）・空白・句読点・長音をならして小文字にする。"""
    return _PUNCT.sub("", nfkc(text)).lower()


AGE_WORDS = re.compile(
    r"年生|歳|才|園|幼|未就学|赤ちゃん|乳児|小学|小[1-6一二三四五六]|中学|中[1-3一二三]|高校|低学年|高学年|grade|years? old|year-old|age[ds]?\s+\d"
)


_BARE_ELEMENTARY = re.compile(r"小学(?:生|校)?(?![1-6一二三四五六]|\s*[1-6一二三四五六]\s*年)")


def grade_specific(evidence: str | None) -> bool:
    """年齢・学年まで言っているか。「小学生」だけでは低学年か高学年か決まらない（AGE_WORDS は「小学」だけでも当たる）。"""
    return bool(AGE_WORDS.search(_BARE_ELEMENTARY.sub("", strip_punct_lower(evidence or ""))))


def evidence_ok(evidence: str | None, user_text: str) -> bool:
    ev = strip_punct_lower(evidence or "")
    return bool(ev) and ev in strip_punct_lower(user_text)


def interest_evidence(evidence: str, user_text: str) -> str | None:
    """evidence_ok が幅・大文字小文字をならして一致した場合でも、発話の元の字面を取り出す。"""
    target = strip_punct_lower(evidence)
    if not target:
        return None
    chars, indices = [], []
    for index, char in enumerate(user_text):
        normalized = strip_punct_lower(char)
        chars.extend(normalized)
        indices.extend([index] * len(normalized))
    start = "".join(chars).find(target)
    if start < 0:
        return None
    spoken = user_text[indices[start] : indices[start + len(target) - 1] + 1]
    return clip_words("".join(c for c in spoken if not unicodedata.category(c).startswith("P")).strip(), 40) or None


NEGATIVE_CUES = (
    "嫌",
    "苦手",
    "いらな",
    "要らな",
    "外し",
    "はず",
    "やめ",
    "止め",
    "興味な",
    "興味がな",
    "関心な",
    "しない",
    "したくな",
    "行かな",
    "避け",
    "控え",
    "不要",
    "なしで",
    "抜き",
    "パス",
    "飽き",
    "もういい",
    "十分",
    "しません",
    "以外",
    "なくてもいい",
    "なくていい",
    # 「温泉は入りたくない」「海は好きじゃない」「温泉は結構です」（否定の言い方。見落とすと希望に取り違える）
    "たくない",
    "たくありません",
    "たくなかった",
    "たくなく",
    "好きじゃ",
    "好きでは",
    "好きでな",
    "好みじゃ",
    "好みでは",
    "気分じゃ",
    "気分ではな",
    "入らな",
    "見ない",
    "食べない",
    "結構",
    "遠慮",
    "無理",
    "いいや",
    "余計",
    "見飽き",
)


def has_negative_cue(evidence: str) -> bool:
    """嫌い・控えるの根拠になる言葉があるか。「車がない」「時間がない」のような事実だけでは嫌いとみなさない。"""
    t = strip_punct_lower(evidence)
    return any(c in t for c in NEGATIVE_CUES)


# かなとの混ぜ書き（「シシガ鼻」「なその白滝」「まるいけ様」）のための、漢字の部分の読み。発話と語の両方を
# この表でかなにしてから照合する（漢字のままで地名が1つも当たらなかったときだけ）。ほかの地名と紛れる読み
# （仁賀保＝にかほ市と同じ）は入れない
_KANJI_READINGS = {
    "獅子": "しし",
    "鼻": "はな",
    "奈曽": "なそ",
    "白滝": "しらたき",
    "丸池": "まるいけ",
    "様": "さま",
    "象潟": "きさかた",
    "鉾立": "ほこだて",
    "祓川": "はらいがわ",
    "法体": "ほったい",
    "百宅": "ひゃくたく",
    "飛島": "とびしま",
    "湯の台": "ゆのだい",
    "中島台": "ちゅうじまだい",
    "元滝": "もとたき",
    "桑の木台": "くわのきだい",
    "金浦": "このうら",
    "釜磯": "かまいそ",
    "西浜": "にしはま",
    "九十九島": "くじゅうくしま",
    "鳥海湖": "ちょうかいこ",
    "滝の小屋": "たきのこや",
    "出つぼ": "でつぼ",
    "湿原": "しつげん",
    "伏流水": "ふくりゅうすい",
    # かな書きの名指し（「りゅうがはら」「きゅうあおやまほんてい」）。固有の名前の形だけ
    "竜ヶ原": "りゅうがはら",
    "旧青山本邸": "きゅうあおやまほんてい",
    "青山本邸": "あおやまほんてい",
    "十六羅漢": "じゅうろくらかん",
    "一ノ滝": "いちのたき",
    "二ノ滝": "にのたき",
    "法体の滝": "ほったいのたき",
    "玉田渓谷": "たまだけいこく",
    "牛渡川": "うしわたりがわ",
    "大物忌神社": "おおものいみじんじゃ",
    "鮭": "さけ",
}


def mention_fold(s: str) -> str:
    """名指しの表記ゆれをならす。英語の単語境界と語の長さの下限は保つ。"""
    s = nfkc(s).casefold().translate(str.maketrans("龍瀧澤嶋濱邊邉齋齊", "竜滝沢島浜辺辺斎斎"))
    # カタカナ語の中の「ケ」（「マルイケサマ」）は外さない。漢字のあとの「ケ」（「獅子ケ鼻」）だけ「が」にする
    s = re.sub(r"[ヶヵ]|(?<=[\u3400-\u9fff々])ケ", "が", s)
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def fold(s: str) -> str:
    """照合用の正規化：NFKC、空白・中黒を外す、ヶ・ケ・ヵ を「が」、カタカナをひらがなに（ノ→の）。"""
    return re.sub(r"[\s・]+", "", mention_fold(s))


def kana(s: str) -> str:
    """_fold 済みの文字列の、_KANJI_READINGS の漢字をかなにする（長い語から）。"""
    for k in _KANJI_READINGS_FOLDED:
        s = s.replace(k, _KANJI_READINGS_FOLDED[k])
    return s


_KANJI_READINGS_FOLDED = dict(sorted(((fold(k), v) for k, v in _KANJI_READINGS.items()), key=lambda kv: -len(kv[0])))


# 体験名・場所名の語のうち、それだけでは「その体験を名指しした」とみなさない語
_MENTION_GENERIC = {
    "鳥海山",
    "鳥海山麓",
    "鳥海",
    "日帰り",
    "日帰り登山",
    "散策",
    "周辺散策",
    "園地散策",
    "往復",
    "見学",
    "体験",
    "キャンプ場",
    "海水浴場",
    "道の駅",
    "ビジターセンター",
    "温泉",
    "湿原",
    "公園",
    "神社",
    "牧場",
    "山頂",
    "SEA",
    "SUMMIT",  # 「鳥海山 SEA TO SUMMIT」の一部（sea・summit と言っただけで大会に当たらない）
}


_FRAGMENT_HEAD = re.compile(r"[のをとはがにでもや]")
_MENTION_SPLIT = re.compile(r"[\s・／/（）()「」【】〜]+")


@lru_cache(maxsize=1)
def place_aliases() -> dict[str, list[str]]:
    return load_aliases()


def mention_terms(act: Activity, data: PlanningData) -> tuple[set[str], set[str]]:
    """（体験名の語, 場所名の語）。3字以上で、一般的すぎる語を除く。"""

    def parts(name: str) -> set[str]:
        n = unicodedata.normalize("NFKC", name)
        bare = re.sub(r"(?:周辺散策|園地散策|日帰り入浴|散策|見学|往復|体験)$", "", n).strip()
        cands = {n, bare, _PAREN_RE.sub("", n).strip(), *_MENTION_SPLIT.split(n)}
        out = {
            c.strip()
            for c in cands
            if len(c.strip()) >= 3 and c.strip() not in _MENTION_GENERIC and not _FRAGMENT_HEAD.match(c.strip())
        }  # 「（…）の見学」を区切った「の見学」は名前の切れ端で、名指しの語ではない
        head = re.match(
            r"[ァ-ヶー]{2,}の", n
        )  # 「サケの遡上・採捕見学」を「サケの見学」と呼ぶ：カタカナの名詞＋「の」が名前の頭にあれば、その頭も名指しの語
        if head:
            out.add(head.group(0))
        return out

    title_terms = parts(act.title)
    title_terms.add(unicodedata.normalize("NFKC", act.name("en")))
    for alias in act.raw.get("aliases") or []:
        title_terms |= parts(alias)
    site = data.sites.get(act.first_site) if act.site_ids else None
    site_terms = parts(site.name) if site is not None else set()
    if site is not None:  # 2字の場所名そのもの（「飛島」）も名指しとみなす
        whole = unicodedata.normalize("NFKC", site.name).strip()
        if len(whole) >= 2 and whole not in _MENTION_GENERIC:
            site_terms.add(whole)
    if site is not None:
        site_terms.add(unicodedata.normalize("NFKC", site.display_name("en")))
        for alias in place_aliases().get(site.name, []):
            term = unicodedata.normalize("NFKC", alias).strip()
            if len(term) >= 2 and term not in _MENTION_GENERIC:
                site_terms.add(term)
    return title_terms, site_terms


_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")


def raw_span(phrase: str, user_text: str) -> str:
    """phrase（句読点・空白をならした根拠）に当たる、発話の中の元の字面（"Id love" → "I'd love"）。見つからなければ空。"""
    chars = strip_punct_lower(phrase)
    if not chars:
        return ""
    gap = r"[\s「」『』（）()、。，．,.!！?？・…〜~\"'“”‘’ー-]*"
    match = re.search(gap.join(re.escape(c) for c in chars), nfkc(user_text), re.I)
    return match[0].strip() if match else ""


def _cut_short(phrase: str, user_text: str) -> bool:
    """上限（40字）に近い英語の根拠が、発話の途中で切れているか（"…and a hot" の次に "spring" が続く）。切れた句は理由文で引用しない。"""
    if len(phrase) < 30 or not phrase.isascii():
        return False
    found = re.search(re.escape(phrase) + r"(.*)", nfkc(user_text), re.I | re.S)
    return bool(found and re.match(r"\s+(?!(?:and|but|so|because|then|or)\b)\w", found[1], re.I))


def note_said(state, user_text: str) -> None:
    """この発話で言った関心の語句（Interest.evidence）を state.said に控える。

    evidence は利用者単位の嗜好に入って別の会話にも残るので、理由文が引いてよい語句（この会話で言ったもの）を会話の状態に分けて持つ。
    根拠が句読点を落とした形（"Id love"）なら、発話の元の字面（"I'd love"）に直して持つ（理由文はこれを引用する）。
    """
    for interest in state.interests.values():
        phrase = interest.evidence
        if phrase and evidence_ok(phrase, user_text):
            raw = raw_span(phrase, user_text)
            if raw and raw != phrase and len(raw) <= 40:  # Interest.evidence の上限（超えると読み戻しで弾かれる）
                interest.evidence = phrase = raw
            if phrase not in state.said and not _cut_short(phrase, user_text):
                state.said.append(phrase)
                del state.said[:-20]  # 保存した状態の読み戻し（max_length=20）で弾かれないよう、新しい20件に絞る
