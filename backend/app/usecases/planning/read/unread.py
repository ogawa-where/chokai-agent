"""発話のうち、規則のどの読み取りにも使われなかった「中身のある頼み・条件」の節を返す（読み残しの検出）

読めなかった言い方は黙って落ちるので、返事の最後に「◯◯の部分は反映できていません」と言う（chat_turn/entry.py）。
節ごとに、中身があるか（体験・場所・種類の語、時刻・日付・人数、頼みの動詞）と、読み取りが読めるかを見る。
相づち・挨拶・理由・感想・問いは数えない。迷う節は返さない（誤検出は偽の了解より害が大きい）。"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# 節の境目：句読点・改行、つなぎ語、「〜して」のあとに次の頼みが続くところ
_SPLIT = re.compile(
    r"[。．、，,;；!！\n]+|(?<=[？?])"
    r"|(?<=それと)|(?<=それから)|(?<=あとは)|(?<=ついでに)|(?<=けど)|(?<=けれど)|(?<=ですが)"
    r"|(?<=[外抜消]して)(?=(?!ください|下さい|ほしい|欲しい|もらえ|くれ|いい|おい|おく|も)\S)|(?<=はずして)(?=(?!ください|下さい|ほしい|欲しい|もらえ|くれ|いい|おい|おく|も)\S)"
    r"|(?<=[入足替変換]えて)(?=(?!\d|[一二三四五六七八九十]人|ください|下さい|ほしい|欲しい|もらえ|くれ|いい|おい|おく|も|みたい|みて)\S)|(?<=入れて)(?=(?!\d|[一二三四五六七八九十]人|ください|下さい|ほしい|欲しい|もらえ|くれ|いい|おい|おく|も|みたい|みて)\S)|(?<=足して)(?=(?!ください|下さい|ほしい|欲しい|もらえ|くれ|いい|おい|おく|も)\S)|(?<=にして)(?=(?!ください|下さい|ほしい|欲しい|もらえ|くれ|いい|おい|おく|も)\S)|(?<=増やして)(?=(?!ください|下さい|ほしい|もらえ|くれ|いい|も)\S)"
    r"|\s+(?:and|but|then|also|plus)\s+|(?<=\.)\s+",
    re.I,
)
_CONNECT_HEAD = re.compile(
    r"^(?:それと|それから|あとは|あと|ついでに|また|さらに|ただ|でも|しかし|けれど|けど|だけど|ですが|and|but|then|also|plus)[\s,、]*",
    re.I,
)

# 数えない節：相づち・挨拶・感想・お礼・承諾
_SOCIAL = re.compile(
    r"^(?:はい|うん|ええ|いいえ|ううん|そう|そうですね|そうなんですね|なるほど|了解|りょうかい|わかりました|分かりました|ok|okay|yes|no|thanks?|thank you|hello|hi|hey|こんにちは|こんばんは|おはよう|はじめまして|初めまして|よろしく|"
    r"ありがとう|ありがと|お願い(?:します|いたします)?|よろしくお願い(?:します|いたします)?|お疲れ様|すみません|ごめん|すごい|いいですね|いいね|楽しみ|素敵|嬉しい|助かる|助かります|良さそう|よさそう|いいかも|"
    r"お世話になります|失礼します|それで(?:お願い|いい)|それでいい|それでおねがい|大丈夫|だいじょうぶ|問題ない|オッケー|おっけー|ちょっと|少し|とりあえず|まあ|えっと|あの|ええと|うーん|へえ|ほう|おお|わあ|やった|やったー)"
    r"[ー〜!！。、,.\s]*(?:です|ます|ね|よ|な|かな|か|ありがとうございます|ございます)?[ー〜!！。.\s]*$",
    re.I,
)
_FEELING = re.compile(
    r"楽しみ|たのしみ|嬉しい|うれしい|助かる|ありがたい|ありがとう|素敵|すてき|いいですね|いいね|良さそう|よさそう|ワクワク|わくわく|楽しそう|たのしそう|\b(?:looks? (?:great|good|nice)|sounds? (?:great|good|nice)|thanks?|thank you|awesome|nice|great)\b",
    re.I,
)
# 理由の節（「〜なので」「〜だから」）。理由のあとに頼みが続くなら、頼みの側だけを見る
_REASON_TAIL = re.compile(r"(?:なので|ですので|ので|だから|ですから|だし|のため|ため|からです|からね|から)$")
_REASON_HEAD = re.compile(r"^.*?(?:なので|ですので|ので|だから|ですから|だし|のため|ため)[、,\s]*")

# 頼みの動詞
EDIT_REQUEST = re.compile(
    r"入れ(?:て|たい|られ|ましょう)|入りたい|足し(?:て|たい)|追加|加え(?:て|たい)|組み込|外し(?:て|たい)|はずし(?:て|たい)|抜い(?:て|たい)|消し(?:て|たい)|やめ(?:て|たい)|取り消|削(?:って|りたい)|カット|"
    r"変え(?:て|たい)|替え(?:て|たい)|換え(?:て|たい)|代え(?:て|たい)|にして|にしたい|に変更|したい|してほしい|してください|して下さい|ほしい|欲しい|戻し(?:て|たい)|移し(?:て|たい)|回し(?:て|たい)|延ばし|伸ばし|"
    r"短く|長く|早く|遅く|早め|遅め|増や(?:し|して|したい)|減ら(?:し|して|したい)|[いきしちにひみりぎじびぴえけせてねへめれげぜでべぺ]たい|行って|見て|寄って|立ち寄|入って|の方がいい|のほうがいい|がいい|でいい|にする|にします|"
    r"\b(?:add|remove|drop|skip|swap|replace|change|move|include|put|make|shorten|extend|start|end|finish|leave|take|want|would like|like to|prefer|rather)\b",
    re.I,
)
# 体験・場所の種類の語（名指しでなくても中身がある）
_KIND = re.compile(
    r"温泉|滝|海|湖|池|川|山|湿原|神社|寺|雪|紅葉|桜|花|景色|写真|夕日|夕陽|星|酒|蔵|そば|ラーメン|寿司|魚|肉|カフェ|喫茶|牧場|馬|カヌー|カヤック|サイクリング|自転車|登山|ハイキング|散策|散歩|博物館|美術館|ガイド|体験|施設|公園|展望|レストラン|食堂|お店|店|"
    r"\b(?:hot springs?|onsen|waterfalls?|falls|sea|ocean|beach|lake|pond|river|mountain|hiking|hike|wetlands?|shrine|temple|snow|foliage|cherry|scenery|photos?|sunset|sake|brewery|soba|ramen|sushi|cafe|farm|horse|canoe|kayak|cycling|bike|museum|tour|guide|restaurant|park|view)\b",
    re.I,
)
# 強い中身（動詞が無くても、読まれなかったら言う）：数字つきの時刻・日付・人数、出発地、昼食
_STRONG = re.compile(
    r"\d{1,2}\s*(?:時|:\d{2})|\d{1,2}\s*月|\d{1,2}\s*日(?![間目])|来月|再来月|来週|今週|明日|あした|明後日|あさって|[月火水木金土日]曜|週末|連休|\d+\s*(?:人|名|にん)|[一二三四五六七八九十]\s*人|出発|集合|スタート|お昼|昼食|ランチ|弁当|"
    r"\b(?:\d{1,2}\s*(?:am|pm)|\d+ (?:people|adults?|kids?|children)|lunch|depart\w*|start(?:ing)? (?:from|at))\b",
    re.I,
)
# 数えない：問い・知識の質問（頼みの言い方を伴う問いは別）
_ASKING = re.compile(
    r"[?？]|か[。.!！]*$|かな$|教えて|知りたい|\b(?:what|when|where|which|who|why|how|is|are|do|does|can|could|should)\b",
    re.I,
)
_ASK_WORD = re.compile(
    r"どこ|いつ|何|なん[でだの]|どう(?!ぞ)|どれ|どの|どんな|いくら|なぜ|誰|だれ"
)  # 疑問の語。「何か滝を入れて」のように、直しの言い方が一緒なら頼み
# 「そのままで」「遊楽里は残して」「keep lunch」は、変えない頼み（読み残しにならない）
_NO_CHANGE = re.compile(
    r"残して|残したい|そのまま|のまま(?:で|に)?(?:いい|お願い)?[ですます]*$|変えないで|変えなくて|外さないで|\bkeep\b|\bleave (?:it|that|them|everything|as is)\b|\bno need to\b|\b(?:don.?t|do not|never)\b.*\b(?:remove|drop|skip|miss|change)\b",
    re.I,
)
_CONDITIONAL = re.compile(r"^(?:if|when|whether|in case|suppose|what if)\b", re.I)
_CAN_ASK_AND_REQUEST = re.compile(
    r"入れられ(?:ませんか|ない)|できませんか|もらえ(?:ませんか|る)|くれ(?:ませんか|る)|\b(?:could you|can you|would you|please)\b",
    re.I,
)


# 明示の直しの言い方（質問と一緒に言われた「〜したいんだけど、〜できる？」の前置きと区別する）
EDIT_VERB = re.compile(
    r"外し|はずし|抜い|消し|やめ|入れて|足して|追加|替え|変えて|換え|にして|戻して|移し|延ばし|伸ばし|増やして|減らして|\b(?:remove|drop|skip|add|swap|replace|change|move|make)\b",
    re.I,
)


def nfkc_strip(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").strip()


def clauses(text: str) -> list[str]:
    """発話を節に分ける（つなぎ語を頭から外し、空の節は捨てる）。"""
    out: list[str] = []
    for part in _SPLIT.split((text or "").strip()):
        if not part:
            continue
        part = _CONNECT_HEAD.sub("", part.strip(" 　、。，,.!！"))
        if part:
            out.append(part)
    return out


def _request_text(clause: str) -> str:
    """理由（「〜なので」）を除いた、頼みの側。理由だけの節は空。"""
    if _REASON_HEAD.match(clause):
        return _REASON_HEAD.sub("", clause, count=1)
    if _REASON_TAIL.search(clause) and not EDIT_REQUEST.search(clause):
        return ""
    return clause


# 前の節の頼みを受けるだけの節（「土田牧場に行きたいんです。入れてください」の「入れてください」）。名前も種類も数も言わない
_BARE_IMPERATIVE = re.compile(
    r"^(?:それ|これ|あれ|そこ|ここ)?(?:も|を)?(?:入れて|足して|追加して|加えて|お願い|やって|して)(?:ください|下さい|ほしい|欲しい|くれる|もらえる)?(?:ます)?[ー〜!！。.\s]*$|^(?:please|do it|add it|put it in)[.!\s]*$",
    re.I,
)


def substantive(clause: str) -> bool:
    """節に中身のある頼み・条件があるか。"""
    c = _request_text(nfkc_strip(clause))
    if _BARE_IMPERATIVE.match(c):
        return False
    if not c or _SOCIAL.match(c) or (_FEELING.search(c) and not EDIT_REQUEST.search(c) and not _STRONG.search(c)):
        return False
    if (
        (_ASKING.search(c) and not _CAN_ASK_AND_REQUEST.search(c))
        or (_ASK_WORD.search(c) and not EDIT_VERB.search(c))
        or _CONDITIONAL.search(c)
        or _NO_CHANGE.search(c)
    ):
        return False
    if EDIT_REQUEST.search(c):
        return True
    return bool(_STRONG.search(c))


def unread_clauses(text: str, reader: Any) -> list[str]:
    """中身があるのに、規則のどの読み取りにも使われなかった節（発話の順）。reader.claimed(節) が真の節（既存の読み取りが読める節）は除く。"""
    out: list[str] = []
    parts = clauses(text)
    # 質問が一緒にあれば、直しの動詞の無い節（前置き）は数えない
    asking = any(
        _ASKING.search(nfkc_strip(c)) or (_ASK_WORD.search(c) and not EDIT_VERB.search(c)) for c in parts
    )  # 質問と一緒に言われた前置き（「山にのぼりたいんだけど、1月でものぼれる？」）は頼みに数えない
    for clause in parts:
        if not substantive(clause) or (asking and not EDIT_VERB.search(clause)):
            continue
        request = _request_text(clause)
        if reader.claimed(clause) or (request != clause and reader.claimed(request)):
            continue
        out.append(clause)
    return out
