"""「外す」依頼の言い回し（外したい・やめたい・いらない・drop・no hot spring）とその否定（外さないで・don't drop）。
正規表現だけで文を見る（edit_parse が使う）。名前・種類が文に出ているかの判定は edit_parse.removal_requested。"""
from __future__ import annotations

import re
import unicodedata

# 外す意味がはっきりした言い方（それだけで外す依頼）
_STRONG = (r'外して|外したい|外します|外してください|外してほしい|はずして|はずしたい|抜いて|抜きたい|省いて|省きたい|削って|消して|除いて|'
           r'なしで|なしに|無しで|無しに|削除|やめて|やめたい|やめます|やめにし|やめておく|キャンセル|入れなくて(?:いい|よい)|'
           r'\b(?:remove|drop|skip|take\s+out|take\s+(?:\S+\s+){1,4}?out|get\s+rid\s+of|delete|leave\s+out|scratch|ditch|cut\s+out|cut\s+(?:the|that|this|it))\b')
# 種類や名前が文に出ているときだけ外す依頼として読む言い方（「温泉はいらない」「no hot spring」）
_WEAK = (r'いらない|要らない|いりません|不要|パス|行かなくて(?:も)?(?:いい|よい|大丈夫)|行かない|行きません|'
         r"\b(?:i\s+)?(?:don.t|do\s+not)\s+(?:want|need)\b|\bno\s+need\s+(?:for|to)\b|(?:^|[,.;]\s*|\bplease\s+)(?:no|without)\s+\w|"
         r"\blet.s\s+not\b|\bi.d\s+rather\s+not\b|\b(?:we|i)\s+(?:won.t|will\s+not)\s+(?:go|visit)\b")
# 外さないで・外すな・don't drop（外す依頼ではない）
_NEGATED = (r'(?:外さ|はずさ|抜か|省か|消さ|削ら|除か|やめ|止め)ない(?:で|よう|ほうが)|(?:外さ|はずさ|抜か|省か|消さ|削ら|除か)なくて(?:も)?(?:いい|よい|大丈夫)|外さず|外すな|やめるな|やめません|'
            r'(?:外し|はずし|抜き|省き|削り|やめ)たくない|'
            r"\b(?:don.t|do\s+not|dont|never|please\s+don.t|no\s+need\s+to|(?:would|should|could|can|won)(?:n.t|\s+not)(?:\s+want\s+to)?)\s+(?:\w+\s+){0,2}?"
            r"(?:remove|drop|skip|take\s+out|get\s+rid\s+of|delete|leave\s+out|scratch|ditch|cut)\b")
# 外す依頼ではない文脈（質問・仮定・ほかの人の話・否定の否定・「思ってたけど」）。弱い言い方にだけ使う
_HEDGE = (r'[?？]|か[なね]?[。.!！]*$|かどうか|でしょうか|人も(?:いる|います)|とは言って|わけ(?:では|じゃ)(?:ない|なく)|'
          r'たら|(?<!それ)なら|もし|場合|けど|けれど|のに|思って|代わり|代替|代案|(?:子ども|子供|こども|息子|娘|妻|夫|母|父|祖父|祖母|おじいちゃん|おばあちゃん|友達|友人|彼|彼女|みんな|家族)(?:は|が|も)|'
          r"^(?:is|are|do(?!\s+not)|does|did|can|could|should|will|would|what|how|why|which|who|where|when)\b|"
          r'\b(?:if|when|unless|because|although|though|kids?|child(?:ren)?|wife|husband|he|she|they|people|someone|others?)\b')
# 「外したらどうなる？」「If I skip …?」：外す言い方でも、問いの中の仮定は外す依頼ではない
_HYPOTHETICAL = r'たら|もし|キャンセル料|どうなる|\bif\b|\bwhat\s+happens\b'
_THIRD_PARTY = r'\b(?:people|others?|kids?|child(?:ren)?|wife|husband|he|she|they|everyone)\b'  # 「Do people skip the hot spring?」はほかの人の話
_FILLER = (r"\b(?:i|we|let.s|i.d|rather|do|don.t|not|want|need|no|without|need\s+for|need\s+to|please|the|a|an|any|that|this|to|go|visit|see|"
           r"for|me|us|at|all|now|today|then|thanks|will|won.t)\b")
_MEAL = r'お昼|昼食|ランチ|ご飯|ごはん|食事|\b(?:lunch|meal)\b'


def _fold(text: str) -> str:
    return unicodedata.normalize('NFKC', text).casefold()


def negated_removal(text: str) -> bool:
    """外さないで・don't drop のように、外すことを断る言い方。"""
    return bool(re.search(_NEGATED, _fold(text)))


def strong_removal(text: str) -> bool:
    """外す意味がはっきりした言い方があり、断る言い方ではない。"""
    t = _fold(text)
    if re.search(_NEGATED, t) or not re.search(_STRONG, t):
        return False
    return not ((re.search(r'[?？]', t) and re.search(_HYPOTHETICAL + '|' + _THIRD_PARTY, t)) or re.match(r'\s*(?:what\s+)?if\b', t))  # 節に分けられると「？」が離れるので、if で始まる節も仮定


def leftover_words(text: str, known: set[str]) -> list[str]:
    """英語の文で、外す言い方・つなぎの語・対象の語（known）を除いた残りの語。残るなら、対象に別の語が続く（no hot spring crowds）。"""
    t = re.sub(_FILLER, ' ', _fold(text))
    return [w for w in re.findall(r"[a-z][a-z'-]*", t) if w not in known]


def weak_removal(text: str) -> bool:
    """「いらない」「no X」のように、種類や名前が文に出ているときだけ外す依頼になる言い方（昼食の語があれば除く）。"""
    t = _fold(text)
    if re.search(_NEGATED, t) or re.search(_MEAL, t):
        return False
    sentences = re.findall(r'[^。.!！?？\n]+[。.!！?？]*', t)  # 文ごとに見る（「温泉はいらない。昼はどこ？」の前の文は外す依頼）
    return any(re.search(_WEAK, s) and not re.search(_HEDGE, s.strip()) for s in sentences)


# 外すかどうかの相談（「外した方がいいかな」「外せますか」）にだけ使う言い方。外す依頼の言い方（_STRONG・_WEAK）に足して見る
_CONSULT_PHRASE = (r'外した(?:ほう|方)|外そう|外すべき|外せ(?:る|ます)|はずせ(?:る|ます)|なくても(?:いい|よい|大丈夫)|無くても(?:いい|よい|大丈夫)|'
                   r'\b(?:take\s+out|skip|drop|remove|cut)(?:ping|ting)?\b')
# 質問・相談の形（問い・「かな」「よね」・英語の助動詞で始まる文・文末の「right?」）
_CONSULT_SHAPE = (r'[?？]|か[なね]?[。.!！…]*$|でしょうか|よね[。.!！…]*$|かしら|'
                  r'^(?:should|shall|can|could|may|would|do|does|is|are|am|maybe|perhaps)\b|,\s*(?:right|ok|okay)\s*$')
# 相談ではなく一般の質問・ほかの人の話（「どうして要らないの」「要らない人もいますか」「楽しめる？」「入浴料はいらないの？」）。文ごとに見る
_NOT_A_CONSULT = (r'何|どう|なぜ|どこ|いつ|どれ|どの|けど|けれど|のに|なら(?!ない)|人(?:も|は|が|って)?(?:いる|います|多い)|人たち|楽しめ|満足|困|損|おすすめ|'
                  r'料|いくら|値段|費用|(?:子ども|子供|こども|息子|娘|妻|夫|母|父|祖父|祖母|おじいちゃん|おばあちゃん|友達|友人|彼|彼女|みんな|家族)(?:は|が|も)|'
                  r'\b(?:what|why|how|which|who|where|when|people|someone|anyone|others?|kids?|child(?:ren)?|wife|husband|he|she|they|everyone|fees?|price|cost)\b')
# 仮定の話（「外したらどうなる」「雨なら…外した方がいい？」）は、ほかの文にあっても相談にしない（文全体で見る）
_HYPOTHETICAL_ANY = r'たら|もし|場合|キャンセル|\b(?:if|unless|because|what\s+if|in\s+case)\b'


def consulting_removal(text: str) -> bool:
    """プランの体験を外すかどうかを、質問・相談の形で聞いている文があるか（「温泉はいらないかな？」「Should I skip the hot spring?」）。
    外す依頼そのもの・外さない言い方・一般の質問（外したらどうなる・要らない人もいる）・ほかの人の話は含めない。
    文ごとに見る（「温泉はいらない。昼はどこ？」の前の文は相談ではなく外す依頼）。"""
    t = _fold(text)
    if re.search(_NEGATED, t) or re.search(_HYPOTHETICAL_ANY, t):
        return False
    sentences = [s.strip() for s in re.findall(r'[^。.!！?？\n]+[。.!！?？]*', t)]
    return any(re.search(_STRONG + '|' + _WEAK + '|' + _CONSULT_PHRASE, s) and re.search(_CONSULT_SHAPE, s)
               and not re.search(_NOT_A_CONSULT, s) and not re.search(_MEAL, s) for s in sentences)
