"""1 文に複数の頼みがあるとき、反映されなかった頼みを見つけて返事に添える。"""

from __future__ import annotations

import copy
import re
import unicodedata

from app.schemas.plan import PlanPayload
from app.usecases.i18n import t
from app.usecases.planning.core.dates import parse_time_text, sun_times
from app.usecases.planning.core.origin import explicit_origin
from app.usecases.planning.read.request_kind import is_question

# 頼みの境目：読点・句点、または「〜して／〜で」のあとに次の頼みの頭（お昼・出発・終わり・「◯◯を外す／入れる」）が続くところ
_HEAD = r"お昼|昼食|ランチ|昼ご飯|昼ごはん|出発|終わり|帰り|帰着|[^\s、。,.]{2,12}?[をは](?:外|入れ|足し|追加|抜い|消し|軽く)"
_BOUNDARY = re.compile(
    rf"[、。,;；]|(?:(?<=[しれえい]て)|(?<=たい)|(?<=ください))(?=(?:{_HEAD}))|\band\b|\bthen\b", re.I
)


def pieces(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKC", text).strip()
    return [p.strip(" 　、。,.") for p in _BOUNDARY.split(plain) if p and p.strip(" 　、。,.")]


def _lunch_sig(p: PlanPayload) -> tuple:
    row = next((s for s in p.slots if s.lunch), None)
    day = p.plan_state.day
    return (
        row.lunch.spot_id if row and row.lunch else None,
        bool(row and row.lunch and row.lunch.packed),
        row is not None,
        day.lunch_skip,
        day.lunch_packed,
        day.lunch_spot,
    )


def _clock(leg) -> str | None:
    return leg.time if leg else None


def dropped_requests(
    text: str, before: PlanPayload, after: PlanPayload, data, lang: str = "ja", turn=None
) -> list[str]:
    """読めたのに結果に反映されていない頼みの節を返す。節が 1 つなら空。"""
    from app.usecases.planning.read.edit_request import _lunch_phrase_ops, ops_from_text

    parts = pieces(text)
    if len(parts) < 2 or is_question(text) or before.status != "ok" or after.status != "ok":
        return []
    probe = copy.copy(turn) if turn is not None else None  # 直す前の行程を基準に、節ごとの操作を読み直す
    if probe is not None:
        probe.payloads = [before]
    now_ids = {s.activity_id for s in after.slots if s.activity_id}
    was_ids = {s.activity_id for s in before.slots if s.activity_id}
    lost: list[str] = []
    note = after.change_note or ""  # 返事がその頼みに触れていれば（できない理由を言っていれば）、落としたのではない
    # 節ごとに、出発地・昼食・時刻・体験の追加削除の順で反映を確かめる
    for part in parts:
        folded = unicodedata.normalize("NFKC", part).casefold()
        origin = explicit_origin(part, data, lang)
        if origin is not None:
            current = after.plan_state.origin
            if (current is None or current.ref != origin.ref) and not (
                before.plan_state.origin and before.plan_state.origin.ref == origin.ref
            ):
                lost.append(part)
            continue
        lunch_ops = _lunch_phrase_ops(folded, before, data)
        if lunch_ops:
            if _lunch_sig(before) == _lunch_sig(after) and not re.search(r"昼|ランチ|弁当|lunch", note, re.I):
                if not (
                    any(o.kind == "none" for o in lunch_ops) and not any(s.lunch for s in before.slots)
                ):  # 枠がもう無いなら、頼みどおり
                    lost.append(part)
            continue
        parsed = parse_time_text(folded, sun_times(before.date)) if before.date else None
        if (
            parsed
            and re.search(r"出発|出たい|終わり|帰り|帰着|まで|から", folded)
            and not re.search(r"出発|帰|終わり|\bdepart|\breturn|\bback\b", note, re.I)
        ):
            start = bool(re.search(r"出発|出たい|から", folded)) and not re.search(r"終わり|帰り|帰着|まで", folded)
            if (_clock(before.departure) if start else _clock(before.return_leg)) == (
                _clock(after.departure) if start else _clock(after.return_leg)
            ):
                value = parsed[0] if start else (parsed[1] if parsed[1] is not None else parsed[0])
                leg = before.departure if start else before.return_leg
                if (
                    leg
                    and value is not None
                    and int(leg.time.split(":")[0]) * 60 + int(leg.time.split(":")[1]) != value
                    and not (not start and int(leg.time.split(":")[0]) * 60 + int(leg.time.split(":")[1]) <= value)
                ):
                    lost.append(part)
            continue
        if probe is not None:
            ops = ops_from_text(part, probe)
            for op in ops:
                if op.op == "remove" and op.target in was_ids and op.target in now_ids:
                    lost.append(part)
                    break
                if op.op == "add" and op.target and op.target not in was_ids and op.target not in now_ids:
                    lost.append(part)
                    break
    return lost


def dropped_note(lost: list[str], lang: str = "ja") -> str:
    quoted = ("」「" if lang != "en" else '", "').join(lost)
    return t("edit.dropped_part", lang, parts=quoted)


def origin_note(text: str, before: PlanPayload, after: PlanPayload, data, lang: str = "ja") -> str:
    """出発地を変える頼みが他の頼みと一緒に言われて反映されたのに、返事が出発地に触れていないとき、その一文。"""
    origin = explicit_origin(text, data, lang)
    current = after.plan_state.origin
    if (
        origin is None
        or current is None
        or current.ref != origin.ref
        or (before.plan_state.origin and before.plan_state.origin.ref == origin.ref)
    ):
        return ""
    if current.label in (after.change_note or ""):
        return ""
    return f"The starting point is now {current.label}." if lang == "en" else f"出発地を{current.label}にしました。"
