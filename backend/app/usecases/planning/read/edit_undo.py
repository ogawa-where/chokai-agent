"""直前の変更を取り消す頼み（「さっきの変更を取り消して」「1つ前に戻して」「undo」）を読む。文を読むだけで、プランは変えない。

何段も戻す頼み（「最初の案に戻して」「案2に戻して」）は含めない（chat_turn.edit_asks.answer_revert が、できないと答える）。
外した体験を戻す頼み（名前・種類が文にある「温泉を戻して」）も含めない。名前も種類も無い「元に戻して」だけは、
外した体験が残っていなければ直前の変更の取り消し、残っていればどちらとも取れるので聞く。"""
from __future__ import annotations

import re
import unicodedata
from typing import Literal

from app.schemas.plan import PlanPayload
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions

_UNDO = re.compile(
    r"取り消(?:して|したい|す|そう)|キャンセルして|なかったことに"
    r"|(?:さっき|先ほど|直前|今|前)の(?:変更|直し|修正|操作)を?(?:やめ|戻|なし)"
    r"|(?:今|さっき|先ほど)の(?:を|やつを)?やめて|変更をやめて"
    r"|(?:1つ|一つ|ひとつ)前(?:の(?:案|プラン|状態|版))?(?:に|へ)戻"
    r"|(?:前|直前|さっき|先ほど)の(?:案|プラン|状態|版)(?:に|へ)戻"
    r"|\bundo\b(?!.*\b(?:removal|removing)\b)"
    r"|\b(?:go|take\s+me|change|switch|revert|roll)\b.{0,16}\bback\b.{0,24}\b(?:previous|last|prior|one\s+step)\b"
    r"|\b(?:revert|reverse|cancel|take\s+back)\b.{0,12}\b(?:last|previous|that)\b(?:\s+(?:change|edit|step))?")
# 名前も種類も言わない「戻して」だけの文
_BARE = re.compile(r"(?:元に|もとに|前に)?戻(?:して|したい|そう|す|してください|してほしい)(?:ください)?"
                   r"|(?:please\s+)?(?:put\s+(?:it|that|them)\s+back|go\s+back|take\s+(?:it|that)\s+back|revert(?:\s+(?:it|that))?)(?:\s+please)?")


# 「やっぱり戻して」の頭の言いよどみ（戻す意味は変わらない）
_LEAD = re.compile(r"^(?:(?:やっぱり|やっぱ|やはり|でも|ごめん(?:なさい)?|すみません|あっ?|えっと|うーん|ううん|いや|actually|sorry|oh|um|well|no)[、,\s]*)+")


# 値を指して戻す言い方（「日付を元に戻して」「元の出発地に戻して」"change the date back"）。戻す対象の条件を返す
_FIELD_WORDS: tuple[tuple[str, str], ...] = (
    ('visit_date', r'日付|日にち|日程|\bdate\b'),
    ('origin', r'出発地|出発場所|出発点|スタート地点|\b(?:starting point|origin|departure (?:point|place|location))\b'),
    ('start_time', r'出発(?!地|場所|点)(?:時刻|時間)?|スタート(?!地点)(?:時刻|時間)?|開始(?:時刻|時間)?|\b(?:start(?:ing)? time|departure(?: time)?|start)\b'),
    ('end_time', r'終了(?:時刻|時間)?|終わり(?:の時間)?|帰り(?:の時間)?|帰着(?:時刻|時間)?|\b(?:end(?:ing)? time|return(?: time)?|finish(?: time)?)\b'),
    ('party_size', r'人数|\b(?:party size|group size|number of people)\b'),
)
_BACK_TO = r'(?:元|もと|前|さっき|先ほど)(?:の(?:まま|状態|値|ほう|方))?(?:に|へ)戻(?:して|したい|そう|す|してください|してほしい)'
_BACK_OF = r'(?:元|もと|前|さっき|先ほど)の(?:{w})(?:に|へ)戻'
_BACK_EN = r'back(?:\s+to\s+(?:what\s+it\s+was|the\s+(?:original|previous|old|earlier)\b.*|how\s+it\s+was))?'


def revert_fields(text: str) -> tuple[str, ...]:
    """値を指して戻す頼みなら、戻す対象の条件（visit_date・origin・start_time・end_time・party_size）。そうでなければ空。
    「元に戻して」だけの文や、体験を戻す頼みは含めない。「時間を元に戻して」は出発と終了の両方。"""
    t = _LEAD.sub('', unicodedata.normalize('NFKC', text).casefold().strip(' .!。！?？'))
    if re.search(r'\d', t):  # 値を言っている（"put the start back to 9"）のは、その値にする直し
        return ()
    out: list[str] = []
    for key, words in _FIELD_WORDS:
        patterns = (
            rf'(?:{words})(?:の(?:時間|時刻))?(?:を|は)?{_BACK_TO}',
            _BACK_OF.format(w=words),
            rf'\b(?:change|put|set|switch|revert|restore|go|take|move)\b.{{0,14}}(?:{words}).{{0,14}}\b{_BACK_EN}',
            rf'\b(?:revert|restore)\b.{{0,14}}(?:{words})',
            rf'\b(?:original|previous|old|earlier)\s+(?:{words})\b',
        )
        if any(re.search(p, t) for p in patterns):
            out.append(key)
    if not out and re.search(rf'(?:時間|時刻)(?:を|は)?{_BACK_TO}', t):
        out = ['start_time', 'end_time']
    return tuple(out)


def undo_request(text: str, shown: PlanPayload | None, data) -> Literal['undo', 'ask'] | None:
    """直前の変更の取り消しなら 'undo'、外した体験を戻す頼みとどちらとも取れれば 'ask'、どちらでもなければ None。"""
    if shown is None or shown.status != 'ok':
        return None
    t = unicodedata.normalize('NFKC', text).casefold().strip(' .!。！?？')
    if _UNDO.search(t):
        return 'undo'
    if not _BARE.fullmatch(_LEAD.sub('', t)) or mentions(t, data) or mentioned_tags(t):
        return None
    dismissed = [d for d in shown.plan_state.dismissed if d.id in data.activities and not d.automatic]
    return 'ask' if dismissed else 'undo'
