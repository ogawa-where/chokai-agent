"""「この温泉は何時まで？」のように、種類の語でプランの中の体験を指す質問を、その体験の質問として読む。

表示中のプランにその種類が1つなら、発話の「この◯◯」を体験の名前に置き換えて、あとの段（営業時間・
LLM の答え）に渡す（種類の語のままだと、カタログの「資料にある候補」の一覧に当たり、プランに無い施設が出た）。
複数あれば、どれかを聞き返す。無ければ何もしない。プランは変えない・足す案も出さない。
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

from app.catalog.activity_store import get_planning_data
from app.schemas.chat import TokenEvent
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.sse_events import done_event, sse_event
from app.usecases.planning.read.edit_parse import explicit_operation
from app.usecases.planning.read.kind_words import KIND_WORDS, kind_filter

_DEICTIC = re.compile(r"(?:この|その|あの)(温泉|滝|湿原|" + "|".join(w for w in KIND_WORDS if not w.isascii()) + ")")
_ASKING = re.compile(r"[?？]|何時|いつ|どこ|ですか|ますか|教えて|知りたい")


def _of_kind(word: str, ids: list[str], data) -> list[str]:
    """プランの体験のうち、種類の語に当たるもの。"""
    if word == "温泉":
        return [i for i in ids if "onsen" in (data.activities[i].primary_tag, data.activities[i].secondary_tag)]
    if word == "湿原":
        return [
            i for i in ids if "wetland_forest" in (data.activities[i].primary_tag, data.activities[i].secondary_tag)
        ]
    if word == "滝":
        return [i for i in ids if "滝" in data.activities[i].name("ja")]
    return kind_filter(word, ids, data)


def _same_kind_slots(ctx: TurnContext) -> tuple[tuple[str, str], list]:
    """発話の「この◯◯」（その句と種類の語）と、プランの中のその種類の体験のコマ（同じ体験は1つに数える）。"""
    turn = ctx.turn
    shown = turn.plan_payload
    if not shown or shown.status != "ok" or turn.lang != "ja":
        return ("", ""), []
    text = turn.user_text
    match = _DEICTIC.search(text)
    if not match or not _ASKING.search(text) or explicit_operation(text):
        return ("", ""), []
    data = get_planning_data(ctx.settings)
    slots = {s.activity_id: s for s in shown.slots if s.kind == "activity" and s.activity_id in data.activities}
    hits = _of_kind(match.group(1), list(slots), data)
    return (match.group(0), match.group(1)), [slots[i] for i in hits]


async def resolve_plan_kind(ctx: TurnContext) -> AsyncIterator[dict]:
    """1つなら名前に置き換えて次の段へ。複数ならどれかを聞き返す（ターンが終わる）。"""
    (phrase, word), slots = _same_kind_slots(ctx)
    if len(slots) == 1:
        ctx.set_user_text(ctx.turn.user_text.replace(phrase, slots[0].title, 1))
    elif len(slots) > 1:
        names = "・".join(s.title for s in slots)
        yield sse_event(
            "token", TokenEvent(text=f"プランに{word}が{len(slots)}つあります（{names}）。どれのことですか？")
        )
        yield done_event()
