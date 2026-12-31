"""「AとBを入れ替えて」「Swap the first two stops」のような、プランの 2 つの体験の入れ替えを読む

置き換えとは別の頼みで、両方がプランに入っているときだけ読む。入れ替えは時間帯の交換だけで、
同じ時間帯の中の順番は移動の少ない順でエンジンが決めるので、時間帯が同じなら入れ替えられないと言う。
"""

from __future__ import annotations

import re

from app.usecases.planning.core.plan_view import activities, period
from app.usecases.planning.read.edit_parse import EditContext, edit_target

_JA_VERB = r"(?:の(?:順番|順序|並び|位置|順))?(?:を|は)?(?:入れ替え|入れかえ|いれかえ|交換|逆に|スワップ)"
_JA_BODY = re.compile(r"^(.+?)" + _JA_VERB)  # 動詞の前の「AとB」
_JA_WO_TO = re.compile(r"^(.+?)(?:を|は)(.+?)と(?:入れ替え|入れかえ|いれかえ|交換|スワップ)")  # 「AをBと入れ替えて」
_JA_FIRST_TWO = re.compile(
    r"(最初|はじめ|初め|最後)の(?:2|二|ふた)(?:つ|か所|箇所|ヵ所|件)(?:の(?:順番|順序|位置))?(?:を|は)?(?:入れ替え|入れかえ|いれかえ|交換|逆に)"
)
_EN_PAIR = re.compile(
    r"\b(?:swap|switch|exchange)\s+(?:the\s+)?(?:order\s+of\s+|positions?\s+of\s+)?(.+?)\s+(?:and|with|&)\s+(.+?)(?=\s*(?:[.,;!?]|$|\bplease\b))"
)
_EN_FIRST_TWO = re.compile(r"\b(?:swap|switch|exchange)\b.*\b(first|last)\s+two\b")
# お昼は体験ではなく、行程の流れで決まる枠。体験との入れ替えは頼めない（プランに入っていないと言わない）
_LUNCH_SWAP = re.compile(
    r"(?:お昼|昼食|ランチ|昼ご飯|昼ごはん)[^、。]*?(?:入れ替え|入れかえ|いれかえ|交換)|(?:入れ替え|入れかえ|いれかえ|交換)[^、。]*?(?:お昼|昼食|ランチ)|\blunch\b.*\b(?:swap|switch|exchange)\b|\b(?:swap|switch|exchange)\b.*\blunch\b",
    re.I,
)
_PERIOD_SWAP = re.compile(r"午前.*午後.*入れ替|\b(?:switch|swap)\b.*morning.*afternoon")


def _two_ids(text: str, ctx: EditContext, data) -> tuple[str | None, str | None, bool]:
    """入れ替える 2 つ（体験ID）と、入れ替えの頼みを読めたか。名前の体験がプランに無いときは None。"""
    ids = ctx.shown_ids
    # 「最初の2つ」「最後の2つ」
    first_two = _JA_FIRST_TWO.search(text) or _EN_FIRST_TWO.search(text)
    if first_two:
        last = first_two.group(1) in ("最後", "last")
        return (
            (ids[-2], ids[-1], True)
            if len(ids) >= 2 and last
            else (ids[0], ids[1], True)
            if len(ids) >= 2
            else (None, None, True)
        )
    wo_to = _JA_WO_TO.search(text)
    if wo_to:
        pieces = [(wo_to.group(1), wo_to.group(2))]
    elif body := _JA_BODY.search(text):
        # 体験の名前に「と」（ジオガイドと歩く滝めぐり）や「・」が入るので、「と」「、」のどこで分けるかを順に試し、2つともプランの体験に決まる分け方を採る
        cuts = [m.start() for m in re.finditer(r"と|、", body.group(1))]
        pieces = [(body.group(1)[:c], body.group(1)[c + 1 :]) for c in cuts]
    else:
        en = _EN_PAIR.search(text)
        pieces = [(en.group(1), en.group(2))] if en else []
    if not pieces:
        return None, None, False
    resolved = [tuple(edit_target(piece.strip(), ctx, data) for piece in pair) for pair in pieces]
    found = next(((a, b) for a, b in resolved if a in ids and b in ids and a != b), None) or resolved[0]
    a, b = found
    return (a if a in ids else None), (b if b in ids else None), True


def swap_ops(text: str, shown, ctx: EditContext, data, make_op):
    """入れ替えの頼みなら操作の並び（時間帯の交換の 2 つの move。できないときは理由を持つ move 1 つ）。入れ替えの頼みでなければ None。
    「AをBに入れ替えて」で B がプランに無いときは置き換えの頼み（ここでは読まない）。make_op は操作を作る関数（PlanEditOp。型は edit_request にあり、循環を避けて受け取る）。"""
    if _PERIOD_SWAP.search(text) or not re.search(
        r"入れ替え|入れかえ|いれかえ|交換|逆に|スワップ|\b(?:swap|switch|exchange)\b", text
    ):
        return None
    if _LUNCH_SWAP.search(text):
        return [make_op(op="move", kind="swap_lunch")]
    a, b, read = _two_ids(text, ctx, data)
    if not read:
        return None
    if not (a and b and a != b):
        if (a or b) and not re.search(r"\b(?:with|for)\b", text):
            return [
                make_op(op="move", target=a or b, kind="swap_unresolved")
            ]  # 片方がプランに無い・読めない：入れ替えられないと言う
        return None  # 2 つとも読めない・「AをBに入れ替えて」で B が無い：ほかの読み方（置き換え）に任せる
    # 時間帯が違えば時間帯を交換する
    rows = activities(shown)
    pa, pb = period(rows[a], "en"), period(rows[b], "en")
    if pa == pb:
        return [make_op(op="move", target=a, with_=b, kind="swap_same_period")]
    return [make_op(op="move", target=a, when=pb), make_op(op="move", target=b, when=pa)]  # type: ignore[arg-type]
