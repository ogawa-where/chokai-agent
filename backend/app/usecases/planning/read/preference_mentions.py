"""発話から関心（嗜好）と体力の値を読む語の照合。明示の好み・願望・名指しの体力。
"""
from __future__ import annotations

import re
import unicodedata

from app.schemas.plan import InterestTag
from app.usecases.planning.read.condition_mentions import DAY_TRIP_ONLY
from app.usecases.planning.read.matching import has_negative_cue
from app.usecases.planning.read.request_kind import QUESTION
from app.usecases.text import nfkc

INTEREST_WORDS: dict[InterestTag, tuple[str, str]] = {
    "mountain": ("山|登山|山歩き|登[りるれろ]|のぼ[りるれろ]", r"hik(?:e|ing)|mountain|summit"),
    "wetland_forest": ("森|湿原|ブナ|林|紅葉", "forest|wetland|beech|woods|autumn leaves|fall colors"),
    "water": ("水|湧水|滝|海|川|池", "water|spring|waterfall|sea|coast|lake"),
    "faith_history": ("歴史|神社|寺|信仰|史跡|文化", "history|historic|shrine|temple|heritage"),
    "food": ("食|グルメ|ごはん|ご飯|料理|名物", "food|eat|lunch|cuisine|local dishes"),
    "onsen": ("温泉|湯", "onsen|hot spring|bath"),
    "snow": ("雪|スキー|スノー", "snow|ski"),
    "drive_cycle": ("ドライブ|サイクリング|自転車", "drive|cycling|bike"),
}


PLACE_NAMES = re.compile(r"鳥海(?:山麓|山|高原|ブルーライン)?|湯ノ台|祓川|\b(?:mt\.?|mount)\s*chokai\b|\bchokai(?:san|-san)?\b", re.I)


def mask_place_names(text: str) -> str:
    return PLACE_NAMES.sub(lambda m: " " * len(m.group()), text)


def en_word(en: str) -> str:
    """英語の関心の語を語境界で、複数形（waterfalls・lakes）も拾う（実機の指摘 2026-10-21）。"""
    return r"\b(?:" + en + r")s?\b"


_NEGATIVE_CUE = (r"少なめ|減らし|はいらない|は要らない|は避け|抜き|なし|やめた(?:方|ほう)がいい", r"\b(?:less|fewer|no more|skip|avoid|not into|(?:don.t|do not)\s+want\s+to\s+(?:drive|ride|cycle|bike|hike|climb|swim))\b")


_POSITIVE_CUE = (r"もっと|多め|中心|重視|メイン|好き|がいい|にして|を増や", r"\b(?:more|prefer|love|focus on|mostly|want(?:s|ed)?)\b")


# 「見たい・行きたい」は願望の合図（研究者の指示 2026-10-22）：確定ではなく推定の重み（W_STRONG）で観測し、言葉は残す
_WISH_CUE = (r"見たい|行きたい|入りたい|食べたい|歩きたい|楽しみたい|やりたい|したい|登[りるれろ]|のぼ[りるれろ]",
             r"\b(?:would like|'d like|hoping|hope to|looking forward|keen on|interested in)\b")


def explicit_preference_phrase(tag: InterestTag, user_text: str, lang: str = "ja", wish: bool = False) -> str:
    """明示の好みの語句（「もっと滝を」「温泉が好き」）を発話の文の部分から取る（計画15）。

    タグの語と好みの合図（もっと・好き…。wish=True なら「見たい・行きたい」も）が同じ文の部分にあるものだけ。
    「滝は昨日見た。もっと滝を」で「滝は昨日見た」を引かない（レビューの指摘 2026-10-21）。無ければ空（本人の言葉は残さない）。
    """
    ja, en = INTEREST_WORDS[tag]
    word = ja if lang != "en" else en_word(en)
    cue = _POSITIVE_CUE[lang == "en"] + ("|" + _WISH_CUE[lang == "en"] if wish else "")
    for part in re.split(r"[。！？.!?、,\n]", user_text):
        norm = mask_place_names(unicodedata.normalize("NFKC", part).lower())
        if re.search(word, norm, re.I) and re.search(cue, norm):
            return part
    return ""


def explicit_interest_mentions(user_text: str, lang: str = "ja") -> list[tuple[InterestTag, str]]:
    """対話試験 2026-10-19 追加ラウンド：明示の好みだけをチップ相当で拾う。

    日本語は体験名を除いた文の部分一致、英語は空白を保ち語境界で照合する。
    """
    text = mask_place_names(nfkc(user_text).lower()).strip()
    if QUESTION.search(text) or DAY_TRIP_ONLY.search(text) or "日帰り" in text:
        return []
    if re.search(r"\b(?:don.t|do not|never)\s+want\s+to\s+(?:miss|skip|drop|remove|leave out)\b", text):
        return []  # 「外したくない」は好みの表明ではない
    negative, positive = _NEGATIVE_CUE[lang == "en"], _POSITIVE_CUE[lang == "en"]
    direction = "avoid" if re.search(negative, text) else "like" if re.search(positive, text) else None
    if direction is None:
        return []
    return [(tag, direction) for tag, (ja, en) in INTEREST_WORDS.items()
            if (lang != "en" and re.search(ja, text)) or re.search(en_word(en), text)]


def wish_interest_mentions(user_text: str, lang: str = "ja") -> list[InterestTag]:
    """「〜を見たい・行きたい」の願望だけの関心（明示の好みの合図が無いもの）。推定の重みで観測する。"""
    text = mask_place_names(nfkc(user_text).lower()).strip()
    if QUESTION.search(text) or DAY_TRIP_ONLY.search(text) or "日帰り" in text:
        return []
    if has_negative_cue(text) or re.search(_NEGATIVE_CUE[lang == "en"], text) or not re.search(_WISH_CUE[lang == "en"], text):
        return []
    return [tag for tag in INTEREST_WORDS if explicit_preference_phrase(tag, user_text, lang, wish=True)]


_NAMED_EFFORT = re.compile(
    r"体力(?:の目安)?(?:を|は|が)?\s*[「『\"]?(ゆったり|らく|楽|ふつう|普通|しっかり)"
    r"|\b(?:activity level|fitness(?: level)?|stamina)\s*(?:to|=|:|set to|at|as|of)?\s*[\"“'']?(easy|normal|moderate|active|hard)\b")


_EFFORT_WORD = {"ゆったり": "easy", "らく": "easy", "楽": "easy", "ふつう": "normal", "普通": "normal", "しっかり": "hard",
                "easy": "easy", "normal": "normal", "moderate": "normal", "active": "hard", "hard": "hard"}


# 体力の値の語。「楽しい」「楽しみ」の「楽」、「普通の」は値にしない。「しっかりめ」は「しっかり」。
_EFFORT_VALUE = re.compile(r"(ゆったり|らく(?!しい|しく|しみ)|楽(?!し|しい|しく|しみ|天)|ふつう|普通(?!の)|しっかり)(?:め|目)?"
                           r"|\b(easy|normal|moderate|active|hard)\b")


_EFFORT_NEG_BEFORE = re.compile(r"\b(?:not|no|rather than|instead of)\s+(?:(?:too|very|so|that|really|super|overly)\s+)?[「『\"']?$")


_EFFORT_NEG_AFTER = re.compile(r"[」』\"'\s]*(?:に|で)?(?:は)?(?:じゃなく|ではなく|じゃない|ではない|でなく|でない)")


def named_effort(text: str) -> str | None:
    """「体力をしっかりに」「activity level to Active」のように、体力の値を名指ししたときだけ値を返す。
    否定した値（「しっかりじゃなくて」「not (too) active」）は採らず、最後に肯定した値を採る（計画62）。
    肯定の値が無ければ None（今の値のまま）。"""
    text = unicodedata.normalize("NFKC", text).lower()
    # 体力の句から後ろだけを見る（「楽しい場所で、体力は普通」の前半を拾わない）
    m0 = re.search(r"体力|\bactivity level\b|\bfitness\b|\bstamina\b", text)
    scope = text[m0.start():] if m0 else text
    affirmed, negated = [], False
    for m in _EFFORT_VALUE.finditer(scope):
        if _EFFORT_NEG_BEFORE.search(scope[:m.start()]) or _EFFORT_NEG_AFTER.match(scope, m.end()):
            negated = True
            continue
        affirmed.append(_EFFORT_WORD[m.group(1) or m.group(2)])
    # 「体力」の語が無いときは、名指しの形か「AじゃなくてB」「not A, B」の形だけを体力の言い方と読む
    if not (m0 or _NAMED_EFFORT.search(text) or negated):
        return None
    return affirmed[-1] if affirmed else None
