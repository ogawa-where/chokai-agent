"""「外す」依頼の言い回し（外したい・やめたい・いらない・drop・no hot spring）とその否定（外さないで・don't drop）。
正規表現だけで文を見る（edit_parse が使う）。名前・種類が文に出ているかの判定は edit_parse.removal_requested。"""
from __future__ import annotations

import re
import unicodedata

# 外す意味がはっきりした言い方（それだけで外す依頼）
_STRONG = (r'外して|外したい|外します|外してください|外してほしい|はずして|はずしたい|抜いて|抜きたい|省いて|省きたい|削って|消して|除いて|'
           r'なしで|なしに|やめて|やめたい|やめます|やめにし|やめておく|キャンセル|入れなくて(?:いい|よい)|'
           r'\b(?:remove|drop|skip|take\s+out|take\s+(?:\S+\s+){1,4}?out|get\s+rid\s+of|delete|leave\s+out|scratch|ditch|cut\s+out|cut\s+(?:the|that|this|it))\b')
# 種類や名前が文に出ているときだけ外す依頼として読む言い方（「温泉はいらない」「no hot spring」）
_WEAK = (r'いらない|要らない|いりません|不要|パス|行かなくて(?:も)?(?:いい|よい|大丈夫)|行かない|行きません|'
         r"\b(?:i\s+)?(?:don.t|do\s+not)\s+(?:want|need)\b|\bno\s+need\s+(?:for|to)\b|(?:^|[,.;]\s*|\bplease\s+)(?:no|without)\s+\w|"
         r"\blet.s\s+not\b|\bi.d\s+rather\s+not\b|\b(?:we|i)\s+(?:won.t|will\s+not)\s+(?:go|visit)\b")
# 外さないで・外すな・don't drop（外す依頼ではない）
_NEGATED = (r'(?:外さ|はずさ|抜か|省か|消さ|削ら|除か|やめ|止め)ない(?:で|よう|ほうが)|外さず|外すな|やめるな|やめません|'
            r"\b(?:don.t|do\s+not|dont|never|please\s+don.t|no\s+need\s+to)\s+(?:\w+\s+){0,2}?"
            r"(?:remove|drop|skip|take\s+out|get\s+rid\s+of|delete|leave\s+out|scratch|ditch|cut)\b")
_MEAL = r'お昼|昼食|ランチ|ご飯|ごはん|食事|\b(?:lunch|meal)\b'


def _fold(text: str) -> str:
    return unicodedata.normalize('NFKC', text).casefold()


def negated_removal(text: str) -> bool:
    """外さないで・don't drop のように、外すことを断る言い方。"""
    return bool(re.search(_NEGATED, _fold(text)))


def strong_removal(text: str) -> bool:
    """外す意味がはっきりした言い方があり、断る言い方ではない。"""
    t = _fold(text)
    return not re.search(_NEGATED, t) and bool(re.search(_STRONG, t))


def weak_removal(text: str) -> bool:
    """「いらない」「no X」のように、種類や名前が文に出ているときだけ外す依頼になる言い方（昼食の語があれば除く）。"""
    t = _fold(text)
    return not re.search(_NEGATED, t) and bool(re.search(_WEAK, t)) and not re.search(_MEAL, t)
