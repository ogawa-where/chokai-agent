"""操作（PlanAction）を状態へ当てる。嗜好の更新の式と反応の規則表もここ。LLM を通さず、コードが適用する。

更新: mean ← (mean·n + v·w)/(n + w)、n ← n + w。mean は −1〜+2 に収める。
  チップ「もっと◯◯を」・前提の1行で関心を選ぶ  v=+2, w=W_CHIP=1（confirmed）
  「外す」＋興味がない                          主タグに v=−1, w=1（confirmed）
  「◯◯は外して」                                avoid=true（confirmed）
  チップ「◯◯を中心に」（好みを同じ地域で組めない日） ◯◯に v=+2, w=W_CHIP、ほかの好みを1段下げる
                                                （mean を FOCUS_LOWERED に。好みの数え方 LIKED_MIN を下回る）
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date as Date
from typing import Any

from app.core.errors import ChokaiError
from app.schemas.plan import VALUE_IDS, Dismissed, HistoryEntry, Interest, PlanAction, PlanState, ValueId
from app.usecases.i18n import t
from app.usecases.planning.core.assemble import LIKED_MIN
from app.usecases.planning.core.dates import ambiguous_date_choices, hm, md_label, parse_date_text, parse_hm, sun_times
from app.usecases.planning.core.origin import resolve_place, same_point, stated_origin
from app.usecases.planning.core.plan_context import (
    DAY_END_MAX,
    DAY_OVER_MARGIN_MIN,
    EARLIEST_START,
    area_name,
    tag_label,
)

# 観測の重み。チップの選択は確かな表明なので 1（外す・反応も同じ）
W_CHIP = 1.0
W_REACTION = 1.0
# 「◯◯を中心に」で、ほかの好みを下げる先。LIKED_MIN（好みとして網羅を数える）を下回るが、関心としては残る
# （0 より上なので、空いた枠では引き続き点が上がる）。好みから1段外す、という意味で 0.5
FOCUS_LOWERED = LIKED_MIN - 0.5
EFFORT_ORDER = ("easy", "normal", "hard")
HISTORY_MAX = 40
W_VALUE_EXPLICIT = 2.0
W_VALUE_TEXT = 1.0
W_VALUE_IMPLICIT = 0.5
W_VALUE_SAVE = 0.25
W_VALUE_REACTION = 1.0
VALUE_SOURCES = {"question", "text", "focus", "pin", "save", "remove", "refine", "onboarding"}
YOUNGEST_LABELS = {
    k: t(f"youngest.{k}") for k in ("none", "preschool", "elementary_low", "elementary_high", "junior_high_plus")
}
CONDITION_LABELS = {
    k: t(f"label.{k}")
    for k in (
        "visit_date",
        "party_size",
        "youngest",
        "has_75plus",
        "has_car",
        "pets",
        "wheelchair",
        "effort",
        "start_time",
        "end_time",
    )
}


# 終了時刻の「日の入りまで」の選択肢。値は None（17:00 と日の入りの早い方）にする
END_SUNSET = "sunset"


class ActionError(ChokaiError, ValueError):
    """操作の値が不正（routers が 422 にする）。"""


@dataclass
class ActionResult:
    state: PlanState
    change_note: str | None = None
    extra_chips: list[tuple[str, str]] = field(default_factory=list)  # (id, label)
    exclude_area_now: str | None = None


def observe(state: PlanState, tag: str, v: float, w: float, status: str = "confirmed") -> None:
    cur = state.interests.get(tag) or Interest()
    n = cur.n + w
    mean = (cur.mean * cur.n + v * w) / n if n > 0 else 0.0
    # 一度 confirmed になった関心は confirmed のまま
    st = "confirmed" if "confirmed" in (cur.status, status) else status
    state.interests[tag] = Interest(
        mean=max(-1.0, min(2.0, mean)),
        n=n,
        status=st,
        avoid=cur.avoid,
        evidence=cur.evidence,
        registered=cur.registered,
    )


def observe_value(
    state: PlanState,
    value: ValueId,
    v: float,
    w: float,
    status: str = "confirmed",
    source: str = "text",
    *,
    record: bool = True,
) -> None:
    if value not in VALUE_IDS or source not in VALUE_SOURCES:
        raise ActionError("invalid value observation")
    cur = state.values.get(value) or Interest()
    n = cur.n + w
    mean = (cur.mean * cur.n + v * w) / n if n > 0 else 0.0
    st = "confirmed" if "confirmed" in (cur.status, status) else status
    state.values[value] = Interest(
        mean=max(-1.0, min(2.0, mean)), n=n, status=st, avoid=cur.avoid, evidence=cur.evidence
    )
    if record:
        push_history(state, "value", value, source, f"v={v:+g} w={w:g} {status}")


def central_values(data, act_id: str) -> list[ValueId]:
    tags = data.value_tags.get(act_id, {})
    return [v for v in VALUE_IDS if tags.get(v, 0) == 2]


def choose_values(state: PlanState, ids: list[ValueId], source: str = "question") -> None:
    if not 1 <= len(ids) <= 2 or len(set(ids)) != len(ids) or any(v not in VALUE_IDS for v in ids):
        raise ActionError("choose one or two known values")
    state.chosen_values = list(ids)
    for value in ids:
        observe_value(state, value, 2, W_VALUE_EXPLICIT, source=source)


def apply_value_words(
    state: PlanState, values_like: list[ValueId], values_dislike: list[ValueId], source: str = "text"
) -> None:
    for value in values_like:
        observe_value(state, value, 2, W_VALUE_TEXT, source=source)
    for value in values_dislike:
        observe_value(state, value, -1, W_VALUE_TEXT, source=source)


def _effort_down(state: PlanState) -> str | None:
    cur = state.conditions.effort.value
    i = EFFORT_ORDER.index(cur)
    if i == 0:
        return None
    new = EFFORT_ORDER[i - 1]
    state.conditions.effort.value = new
    state.conditions.effort.status = "confirmed"
    return new


def push_history(state: PlanState, kind: str, target: str | None, reason: str | None, change: str | None) -> None:
    seq = (state.history[-1].seq + 1) if state.history else 1
    state.history = [*state.history, HistoryEntry(seq=seq, kind=kind, target=target, reason=reason, change=change)][
        -HISTORY_MAX:
    ]


def coerce_bool(v, lang: str = "ja") -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "1", "yes", "あり"):
        return True
    if isinstance(v, str) and v.lower() in ("false", "0", "no", "なし"):
        return False
    raise ActionError(t("err.bool", lang, v=repr(v)))


@dataclass
class _ActionEnv:
    """apply_action の各ハンドラが共有する入力（コピーした状態 st と結果 res を含む）。"""

    st: PlanState
    res: ActionResult
    action: PlanAction
    today: Date
    data: Any
    current_area: str | None
    current_slots: dict[str, str]
    lang: str

    def lab(self, x: str) -> str:
        return tag_label(self.data, x, self.lang)

    def eff(self, x: str) -> str:
        return t(f"effort.{x}", self.lang)

    def slot_in(self, x: str) -> str:
        return t(f"slot_in.{x}", self.lang)


def _skip_question(env: _ActionEnv) -> ActionResult:
    """答えない問いを「聞かない」ことにする。"""
    st, res, action = env.st, env.res, env.action
    if "agentq" in st.asked:
        push_history(st, "skip_question", action.key, None, None)
    if action.key not in st.asked:
        st.asked.append(action.key)
    if action.key == "values":
        st.chosen_values = []
        push_history(st, "choose", "omakase", "values", None)
    if action.key == "start_time":
        st.prompted_time = True
    return res


def _undo(env: _ActionEnv) -> ActionResult:
    """元に戻すは usecase（plan_action.apply_plan_action）が snapshot から組み直すので、ここでは拒む。"""
    lang = env.lang
    raise ActionError(t("err.undo_here", lang))


def _recompute(env: _ActionEnv) -> ActionResult:
    """条件は変えずに組み直す。履歴に残すだけ。"""
    st, res = env.st, env.res
    push_history(st, "recompute", None, None, None)
    return res


def _remove(env: _ActionEnv) -> ActionResult:
    """体験を外す。理由（興味なし・きつい・行った・なし）ごとに好み・体力を動かす。"""
    st, res, action, data, lang, lab, eff = env.st, env.res, env.action, env.data, env.lang, env.lab, env.eff
    aid = action.activity_id
    if not aid or aid not in data.activities:
        raise ActionError(t("err.activity_id", lang))
    act = data.activities[aid]
    reason = action.reason or "none"
    if all(d.id != aid for d in st.dismissed):
        st.dismissed = [*st.dismissed, Dismissed(id=aid, reason=reason)]
    st.pinned = {s: a for s, a in st.pinned.items() if a != aid}
    tag = act.primary_tag
    if reason == "not_interested":
        observe(st, tag, -1.0, W_REACTION)
        for value in central_values(data, aid):
            observe_value(st, value, -1, W_VALUE_REACTION, source="remove")
        change = f"{tag} −1（観測1回分）"
        res.change_note = t("change.not_interested", lang, tag=lab(tag))
    elif reason == "too_hard":
        observe_value(st, "move", -1, W_VALUE_REACTION, source="remove")
        new = _effort_down(st)
        if new is None:
            st.difficulty_cap = "L1"
            change = "difficulty ≤ L1"
            res.change_note = t("change.too_hard_steep", lang)
        else:
            change = f"effort → {new}"
            res.change_note = t("change.too_hard_effort", lang, effort=eff(new))
    elif reason == "visited":
        change = None
        res.change_note = t("change.removed_visited", lang, title=act.name(lang))
    else:
        change = None
        res.change_note = t("change.removed", lang, title=act.name(lang))
        prev = [h for h in st.history if h.kind == "remove"][-1:] if st.history else []
        if (
            prev
            and prev[0].reason == "none"
            and prev[0].target in data.activities
            and data.activities[prev[0].target].primary_tag == tag
            and tag not in st.prompted_avoid
        ):
            st.prompted_avoid = [*st.prompted_avoid, tag]
            res.extra_chips.append((f"avoid:{tag}", t("chip.avoid", lang, tag=lab(tag))))
    push_history(st, "remove", aid, reason, change)
    return res


def _pin(env: _ActionEnv) -> ActionResult:
    """枠に体験を固定する／固定を外す。"""
    st, res, action, data, lang, current_slots, slot_in = (
        env.st,
        env.res,
        env.action,
        env.data,
        env.lang,
        env.current_slots,
        env.slot_in,
    )
    k = env.action.kind
    slot = action.slot
    if slot is None:
        raise ActionError(t("err.slot_required", lang))
    if k == "unpin":
        st.pinned = {s: a for s, a in st.pinned.items() if s != slot}
        res.change_note = t("change.unpin", lang, slot=slot_in(slot))
        push_history(st, "unpin", None, slot, None)
        return res
    aid = action.activity_id or current_slots.get(slot)
    if not aid or aid not in data.activities:
        raise ActionError(t("err.nothing_to_pin", lang))
    st.pinned = {**{s: a for s, a in st.pinned.items() if a != aid}, slot: aid}
    res.change_note = t("change.pin", lang, slot=slot_in(slot), title=data.activities[aid].name(lang))
    for value in central_values(data, aid):
        observe_value(st, value, 2, W_VALUE_IMPLICIT, "inferred", "pin")
    push_history(st, "pin", aid, slot, None)
    return res


def _chip_condition(env: _ActionEnv, cid: str) -> bool:
    """条件を動かすチップ（天気・楽にする・ペット・車・別の地域など）。知らない cid なら False。"""
    st, res, data, lang, current_area, eff = env.st, env.res, env.data, env.lang, env.current_area, env.eff
    if cid in ("rain_mode", "fair_mode"):
        st.weather_mode = "rain" if cid == "rain_mode" else "fair"
        res.change_note = t("change.rain_mode" if cid == "rain_mode" else "change.fair_mode", lang)
    elif cid == "easier":
        observe_value(st, "rest", 2, W_VALUE_REACTION, source="refine")
        observe_value(st, "move", -1, W_VALUE_REACTION, source="refine")
        new = _effort_down(st)
        if new is None:
            st.difficulty_cap = "L1"
            res.change_note = t("change.steep", lang)
        else:
            res.change_note = t("change.effort", lang, effort=eff(new))
    elif cid == "no_pets":
        st.conditions.pets.value = False
        st.conditions.pets.status = "confirmed"
        res.change_note = t("change.no_pets", lang)
    elif cid == "harder":
        observe_value(st, "move", 2, W_VALUE_REACTION, source="refine")
        observe_value(st, "rest", -1, W_VALUE_REACTION, source="refine")
        st.conditions.effort.value = "hard"
        st.conditions.effort.status = "confirmed"
        st.difficulty_cap = None
        res.change_note = t("change.effort", lang, effort=eff("hard"))
    elif cid == "steep":
        st.difficulty_cap = "L1"
        res.change_note = t("change.steep", lang)
    elif cid == "no_car":
        st.conditions.has_car.value = False
        st.conditions.has_car.status = "confirmed"
        res.change_note = t("change.no_car", lang)
    elif cid == "other_area":
        if current_area is None and st.excluded_areas:
            # no_plan には今の地域が無いので、失敗した制限を外す
            st.excluded_areas = []
        if current_area:
            st.excluded_areas = [*[a for a in st.excluded_areas if a != current_area], current_area]
            if set(st.excluded_areas) >= set(data.areas):
                st.excluded_areas = [current_area]
            res.change_note = t("change.other_area", lang, area=area_name(data, current_area, lang))
    else:
        return False
    return True


def _chip_interest(env: _ActionEnv, cid: str) -> bool:
    """関心のチップ（more:・focus:・avoid:）。focus: は履歴まで自分で積むので True を返す。"""
    st, res, data, lang, lab = env.st, env.res, env.data, env.lang, env.lab
    labels = data.tag_labels
    if cid.startswith("more:"):
        tag = cid[5:]
        if tag not in labels:
            raise ActionError(t("err.interest_of", lang, tag=tag))
        observe(st, tag, 2.0, W_CHIP)
        if st.interests[tag].avoid:
            st.interests[tag] = st.interests[tag].model_copy(update={"avoid": False})
        res.change_note = t("change.more", lang, tag=lab(tag))
    elif cid.startswith("focus:"):
        # 好みを同じ地域で一緒に組めない日に、どれを中心にするかを選ぶ（render.chips が出す）。利用者の明示の
        # 選択なので confirmed の値を動かしてよい
        tag = cid[6:]
        if tag not in labels:
            raise ActionError(t("err.interest_of", lang, tag=tag))
        observe(st, tag, 2.0, W_CHIP)
        if st.interests[tag].avoid:
            st.interests[tag] = st.interests[tag].model_copy(update={"avoid": False})
        lowered = [x for x, i in st.interests.items() if x != tag and not i.avoid and i.mean >= LIKED_MIN]
        for x in lowered:
            st.interests[x] = st.interests[x].model_copy(update={"mean": FOCUS_LOWERED, "status": "confirmed"})
        rest = t("sep.list", lang).join(lab(x) for x in lowered)
        res.change_note = t("change.focus", lang, tag=lab(tag)) + (
            t("change.focus_rest", lang, rest=rest) if rest else ""
        )
        push_history(st, "chip", cid, None, "; ".join([f"{tag} +2", *(f"{x} → {FOCUS_LOWERED}" for x in lowered)]))
        return True
    elif cid.startswith("avoid:"):
        tag = cid[6:]
        if tag not in labels:
            raise ActionError(t("err.interest_of", lang, tag=tag))
        cur = st.interests.get(tag) or Interest()
        st.interests[tag] = cur.model_copy(update={"avoid": True, "status": "confirmed"})
        res.change_note = t("change.avoid", lang, tag=lab(tag))
    return False


def _chip(env: _ActionEnv) -> ActionResult:
    """チップ（札）の操作。"""
    st, res, action, data, lang, today, current_area, current_slots = (
        env.st,
        env.res,
        env.action,
        env.data,
        env.lang,
        env.today,
        env.current_area,
        env.current_slots,
    )
    cid = action.chip_id or ""
    if cid.startswith("origin:"):
        return apply_action(
            st,
            PlanAction(kind="set_condition", key="origin", value=cid[7:]),
            today=today,
            data=data,
            current_area=current_area,
            current_slots=current_slots,
            lang=lang,
        )
    if cid == "omakase":
        push_history(st, "choose", "omakase", "tap", None)
        return res
    if cid.startswith("date:"):
        return set_condition(st, res, "visit_date", cid[5:], today, lang)
    if cid.startswith("time:"):
        # 出発時刻のチップ（need_time）。「time:now」は /plan が今の時刻の分に直してから来る
        if not cid[5:].isdigit():
            raise ActionError(t("err.chip", lang, cid=cid))
        return set_condition(st, res, "start_time", int(cid[5:]), today, lang)
    if cid.startswith(("more:", "focus:", "avoid:")):
        if _chip_interest(env, cid):
            return res
    elif not _chip_condition(env, cid):
        raise ActionError(t("err.chip", lang, cid=cid))
    push_history(st, "chip", cid, None, None)
    return res


def _origin_condition(env: _ActionEnv) -> ActionResult:
    """出発地・戻り方・到着地の条件。"""
    st, res, action, data, lang = env.st, env.res, env.action, env.data, env.lang
    if action.key == "return_trip":
        if st.origin:
            st.origin.return_trip = coerce_bool(action.value, lang)
        # 「戻る／決めずに」は以前の別の到着地を引き継がない
        st.destination = None
    elif action.key == "destination_same":
        if coerce_bool(action.value, lang):
            st.destination = None
            if st.origin:
                st.origin.return_trip = True
    else:
        found = resolve_place(str(action.value), data, lang)
        if found is None and action.key == "origin":
            found = stated_origin(str(action.value), data, lang)
        if found is None:
            raise ActionError(
                ("Unknown destination" if lang == "en" else "到着地が分かりません")
                if action.key == "destination"
                else ("Unknown departure point" if lang == "en" else "出発地が分かりません")
            )
        if action.key == "destination":
            st.destination = None if same_point(found, st.origin) else found
            if st.origin:
                st.origin.return_trip = True
        else:
            st.origin = found
    return res


def _areas(env: _ActionEnv) -> ActionResult:
    """探す地域の指定。"""
    st, res, action, data = env.st, env.res, env.action, env.data
    if not isinstance(action.value, list) or any(a not in data.areas for a in action.value):
        raise ActionError("invalid areas")
    st.conditions.areas.value = list(dict.fromkeys(action.value))
    st.conditions.areas.status = "confirmed" if action.value else "default"
    st.day.edit_area = None
    st.day.keep_only = None
    st.excluded_areas = []
    push_history(st, "set_condition", "areas", None, str(action.value))
    return res


def _set_conditions(env: _ActionEnv) -> ActionResult:
    """条件のまとめ（コピーへ順に適用し、失敗時は全体を捨てる）。"""
    st, res, action, data, lang, today, current_area, current_slots, lab = (
        env.st,
        env.res,
        env.action,
        env.data,
        env.lang,
        env.today,
        env.current_area,
        env.current_slots,
        env.lab,
    )
    # 組み直しは呼び出し側で1回
    notes = []
    for item in action.items or []:
        if item.key in {
            "areas",
            "origin",
            "return_trip",
            "destination",
            "destination_same",
            "addon",
            "pace",
            "count_morning",
            "count_afternoon",
            "count_total",
            "period_tag",
            "lunch_position",
            "lunch_spot",
            "lunch_near",
        }:
            applied = apply_action(
                st,
                PlanAction(kind="set_condition", key=item.key, value=item.value),
                today=today,
                data=data,
                current_area=current_area,
                current_slots=current_slots,
                lang=lang,
            )
            st = res.state = applied.state
            res.change_note = applied.change_note
        else:
            set_condition(st, res, item.key, item.value, today, lang)
        note = res.change_note
        if note is None and item.key == "interest":
            note = t("change.more", lang, tag=lab(str(item.value)))
        if note:
            notes.append(note)
    res.change_note = "・".join(notes) or None
    return res


def _set_count(
    st: PlanState, data, current_slots: dict[str, str], key: str, value: str | int | bool | list[str] | None
) -> None:
    """時間帯ごと・合計の件数を、表示中の行程から決めて day.counts に入れる。範囲外は ActionError。"""
    d = st.day
    shown = {p: sum(k.split("#")[0] == p for k in current_slots) for p in ("morning", "afternoon")}
    period = key[6:]
    relative = isinstance(value, str) and value in ("+1", "-1")
    if not relative and (type(value) is not int or not 0 <= value <= 4):
        raise ActionError("count must be an integer 0..4 or +1/-1")
    if period == "total":
        target = sum(shown.values()) + int(value) if relative else value
        if not 0 <= target <= 4:
            raise ActionError("total count must be 0..4")
        # 表示中の所要時間から、どちらの時間帯に余りが多いかを決める
        free = {
            p: (
                max(0, 720 - max(540, st.conditions.start_time.value or 540))
                if p == "morning"
                else max(0, min(day_end_of(st.conditions.visit_date.value), st.conditions.end_time.value or 1020) - 780)
            )
            - sum(
                (data.activities[a].dmax or 60)
                for k, a in current_slots.items()
                if k.split("#")[0] == p and a in data.activities
            )
            for p in shown
        }
        while sum(shown.values()) != target:
            adding = sum(shown.values()) < target
            p = (
                max(shown, key=lambda p: (free[p], p == "afternoon"))
                if adding
                else max(shown, key=lambda p: (shown[p], p == "afternoon"))
            )
            shown[p] += 1 if adding else -1
            free[p] += -60 if adding else 60
        d.counts = shown
    else:
        target = shown[period] + int(value) if relative else value
        if not 0 <= target <= 4:
            raise ActionError("period count must be 0..4")
        d.counts[period] = target


def _record_lunch_choice(st: PlanState, value: str | int | bool | list[str] | None) -> None:
    """昼の位置・店の選びを、聞いた印と履歴に残す。"""
    d = st.day
    source = "control"
    if "lunch" not in st.asked:
        st.asked.append("lunch")
    import json

    push_history(
        st,
        "lunch",
        str(value) if value is not None else None,
        source,
        json.dumps({"position": d.lunch_position or "between", "spot_id": d.lunch_spot, "near": d.lunch_near}),
    )


def _day_shape(env: _ActionEnv) -> ActionResult:
    """一日の形（ペース・件数・時間帯の関心・昼の位置）。"""
    st, res, action, data, lang, current_slots = env.st, env.res, env.action, env.data, env.lang, env.current_slots
    key, value = action.key, action.value
    assert key is not None  # _set_condition_action の振り分けで key は決まっている
    d = st.day
    if key == "pace":
        if value not in (None, "slow", "normal", "full"):
            raise ActionError("invalid pace")
        d.pace = value
    elif key.startswith("count_"):
        _set_count(st, data, current_slots, key, value)
    elif key == "period_tag":
        if not isinstance(value, str) or ":" not in value:
            raise ActionError("period_tag requires period:tag")
        period, tag = value.split(":", 1)
        if period not in ("morning", "afternoon") or (tag and tag not in data.tag_labels):
            raise ActionError("invalid period/tag")
        if tag:
            d.period_tags[period] = tag
        else:
            d.period_tags.pop(period, None)
    elif key == "lunch_position":
        if value not in (None, "between", "morning", "afternoon"):
            raise ActionError("invalid lunch position")
        d.lunch_position = value
        d.lunch_spot = d.lunch_near = None
    elif key == "lunch_spot":
        if value is not None and value not in data.lunch_spots:
            raise ActionError("unknown lunch spot")
        d.lunch_spot = value
        d.lunch_near = None
    else:
        if value in data.activities:
            value = data.activities[value].first_site
        elif value in data.lunch_spots:
            value = data.lunch_spots[value].site_id
        if value is not None and value not in data.sites:
            raise ActionError("unknown lunch location")
        d.lunch_near = value
        d.lunch_spot = None
    res.change_note = t("change.day." + key, lang)
    if key == "lunch_position":
        res.change_note = t(
            "change.day.lunch_position_to", lang, position=t("lunch.position." + str(value or "between"), lang)
        )
    elif key in ("count_morning", "count_afternoon"):
        period = key[6:]
        res.change_note = t("change.day.count", lang, period=t("slot." + period, lang), count=d.counts[period])
    push_history(st, "set_condition", key, None, str(value))
    if key.startswith("lunch_"):
        _record_lunch_choice(st, value)
    return res


def _addon(env: _ActionEnv) -> ActionResult:
    """余り時間に足す体験の指定。"""
    st, res, action, data, lang = env.st, env.res, env.action, env.data, env.lang
    if action.value not in data.activities:
        raise ActionError(t("err.focus", lang))
    st.day.addon = action.value
    return res


def _focus(env: _ActionEnv) -> ActionResult:
    """中心にしたい体験を選ぶ（札の選択）。"""
    st, res, action, data, lang = env.st, env.res, env.action, env.data, env.lang
    aid = action.value
    if not isinstance(aid, str) or aid not in data.activities:
        raise ActionError(t("err.focus", lang))
    st.focus = aid
    for value in central_values(data, aid):
        observe_value(st, value, 2, W_VALUE_IMPLICIT, "inferred", "focus")
    tag = data.activities[aid].primary_tag
    observe(st, tag, 2.0, W_CHIP)
    st.interests[tag].avoid = False
    push_history(st, "choose", aid, "tap", None)
    return res


def _edit(env: _ActionEnv) -> ActionResult:
    """編集は edit_plan の入口で扱う。"""
    raise ActionError(t("err.edit_here", env.lang))


_DAY_SHAPE_KEYS = {
    "pace",
    "count_morning",
    "count_afternoon",
    "count_total",
    "period_tag",
    "lunch_position",
    "lunch_spot",
    "lunch_near",
}
_ORIGIN_KEYS = ("origin", "return_trip", "destination", "destination_same")


def _set_condition_action(env: _ActionEnv) -> ActionResult:
    """kind が set_condition の操作を、項目（key）ごとのハンドラへ振り分ける。"""
    key = env.action.key
    if key in _ORIGIN_KEYS:
        return _origin_condition(env)
    if key == "areas":
        return _areas(env)
    if key in _DAY_SHAPE_KEYS:
        return _day_shape(env)
    if key == "addon":
        return _addon(env)
    if key == "focus":
        return _focus(env)
    return set_condition(env.st, env.res, key or "", env.action.value, env.today, env.lang)


# 操作の種類 -> ハンドラ。ここに無い種類は ActionError（"restore" は apply_restore が別に扱う）
_HANDLERS = {
    "skip_question": _skip_question,
    "undo": _undo,
    "recompute": _recompute,
    "remove": _remove,
    "pin": _pin,
    "unpin": _pin,
    "chip": _chip,
    "set_condition": _set_condition_action,
    "set_conditions": _set_conditions,
    "edit": _edit,
}


def apply_action(
    state: PlanState,
    action: PlanAction,
    *,
    today: Date,
    data,
    current_area: str | None,
    current_slots: dict[str, str],
    lang: str = "ja",
) -> ActionResult:
    """操作を状態に当てる（元の state は変えない）。種類ごとのハンドラ（上）へ振り分ける。

    current_area / current_slots は、操作の前の状態で組んだプランの地域と枠（固定・ほかの地域で に使う）。
    lang は変化の1行・エラーの文の言語だけ（状態の変え方は変えない）。
    """
    st = state.model_copy(deep=True)
    handler = _HANDLERS.get(action.kind)
    if handler is None:
        raise ActionError(t("err.action", lang, kind=action.kind))
    env = _ActionEnv(st, ActionResult(state=st), action, today, data, current_area, current_slots, lang)
    return handler(env)


def _set_toggle_condition(st: PlanState, res: ActionResult, key: str, value, lang: str) -> ActionResult:
    """天気・見ごろ優先・前と同じ場所・予約・クマの答え（条件の値は動かさず、履歴だけ残す）。"""
    if key == "weather_mode":
        if value not in ("rain", "fair", "auto"):
            raise ActionError("invalid weather mode")
        st.weather_mode = value
        if value != "auto":
            st.learned["rain_outdoor"] = value == "fair"
    elif key in ("peak_first", "avoid_previous"):
        setattr(st, key, coerce_bool(value, lang))
        st.learned[key] = getattr(st, key)
    else:
        aid = st.focus or next(iter(st.pinned.values()), None)
        if value == "drop" and aid:
            st.dismissed = [d for d in st.dismissed if d.id != aid] + [
                Dismissed(id=aid, reason="booking" if key == "booking" else "none")
            ]
            st.pinned = {slot: a for slot, a in st.pinned.items() if a != aid}
            if st.focus == aid:
                st.focus = None
        elif value not in ("keep", "drop"):
            raise ActionError("invalid focus answer")
    push_history(st, "set_condition", key, None, str(value))
    res.change_note = None
    return res


def _set_visit_date(st: PlanState, res: ActionResult, value, today: Date, lang: str) -> bool:
    """訪問日を決める。日付が曖昧で候補を出すときは True（履歴は積まない）。"""
    c = st.conditions
    choices = ambiguous_date_choices(value, today) if isinstance(value, str) else []
    if choices:
        st.pending_date_choices = choices
        return True
    d = None
    if isinstance(value, str):
        try:
            d = Date.fromisoformat(value)
        except ValueError:
            d = parse_date_text(value, today)
    if d is None:
        raise ActionError(t("err.date", lang, v=repr(value)))
    st.pending_date_choices = []
    changed = d != c.visit_date.value
    c.visit_date.value, c.visit_date.status = d, "confirmed"
    st.excluded_areas = []
    res.change_note = t("change.date", lang, date=md_label(d, lang))
    if changed:
        # 日付が変わったら固定は前の日のものなので外し、出発時刻の聞き返しも新しい日でやり直す
        had_pins = bool(st.pinned)
        st.pinned = {}
        st.prompted_time = False
        if "stay" in st.asked:
            # 滞在のチップで決めた出発・終わりは前の日のもの（今日の「今から」など）なので、新しい日で聞き直す。
            # 「13時になりそう」と言った時刻は前の日のものではないので、滞在のチップで決めたときだけ
            stay_seq = max((h.seq for h in st.history if h.kind == "stay"), default=None)
            if stay_seq is not None:
                # そのあとに自分で言った時刻は、日付を変えても残す（「出発は11時にして」のあとの日付の変更）
                said = {h.target for h in st.history if h.seq > stay_seq and h.kind == "set_condition"}
                if "start_time" not in said:
                    c.start_time = type(c.start_time)()
                if "end_time" not in said:
                    c.end_time = type(c.end_time)()
            st.asked = [k for k in st.asked if k not in ("stay", "start_time")]
        if had_pins:
            res.change_note += t("change.pins_removed", lang)
    return False


def set_condition(st: PlanState, res: ActionResult, key: str, value, today: Date, lang: str = "ja") -> ActionResult:
    c = st.conditions
    if key in ("weather_mode", "peak_first", "avoid_previous", "booking", "bear"):
        return _set_toggle_condition(st, res, key, value, lang)
    if key == "values":
        if value == "omakase":
            st.chosen_values = []
        elif isinstance(value, str):
            choose_values(st, value.split(","), "question")
        else:
            raise ActionError("invalid values")
        if "values" not in st.asked:
            st.asked.append("values")
        push_history(st, "choose", "omakase" if value == "omakase" else str(value), "values", None)
        res.change_note = None
    elif key == "visit_date":
        if _set_visit_date(st, res, value, today, lang):
            return res
    elif key == "party_children":
        if c.youngest.value == "none":
            c.youngest.status = "default"
        if "party_children" not in st.asked:
            st.asked.append("party_children")
    elif key == "party_size":
        try:
            n = int(value)
        except (TypeError, ValueError) as e:
            raise ActionError(t("err.party", lang)) from e
        if not 1 <= n <= 50:
            raise ActionError(t("err.party", lang))
        c.party_size.value, c.party_size.status = n, "confirmed"
        res.change_note = t("change.party", lang, n=n)
    elif key == "youngest":
        if value not in YOUNGEST_LABELS:
            raise ActionError(t("err.youngest", lang))
        c.youngest.value, c.youngest.status = value, "confirmed"
        res.change_note = t("change.youngest", lang, v=t(f"youngest.{value}", lang))
    elif key in ("has_75plus", "has_car", "pets", "wheelchair"):
        b = coerce_bool(value, lang)
        cond = getattr(c, key)
        cond.value, cond.status = b, "confirmed"
        res.change_note = t("change.condition", lang, word=t(f"cond.{key}.{'yes' if b else 'no'}", lang))
    elif key == "effort":
        if value not in EFFORT_ORDER:
            raise ActionError(t("err.effort", lang))
        c.effort.value, c.effort.status = value, "confirmed"
        if value != "easy":
            st.difficulty_cap = None
        res.change_note = t("change.effort", lang, effort=t(f"effort.{value}", lang))
    elif key in ("start_time", "end_time"):
        _set_time(st, res, key, value, lang)
    elif key == "interest":
        # 中立化でも avoid と観測数は維持する
        neutral = isinstance(value, str) and value.endswith(":neutral")
        tag = value[:-8] if neutral else str(value)
        if tag not in ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle"):
            raise ActionError(t("err.interest", lang))
        if neutral:
            cur = st.interests.get(tag) or Interest()
            st.interests[tag] = cur.model_copy(update={"mean": 0.0, "status": "confirmed"})
            res.change_note = t("change.interest_reset", lang, tag=t(f"tag.{tag}", lang))
        else:
            observe(st, tag, 2.0, W_CHIP)
            steps = [h for h in st.history if h.kind in ("experience", "choose")]
            if steps and steps[-1].kind == "experience":
                push_history(st, "choose", tag, "tap", None)
            res.change_note = None
    else:
        raise ActionError(t("err.key", lang, item=key))
    push_history(st, "set_condition", key, None, str(value))
    return res


def day_end_of(d: Date | None) -> int:
    """その日の終わりの上限（17:00 と日の入りの早い方。日付が未定なら 17:00）。"""
    return DAY_END_MAX if d is None else min(DAY_END_MAX, sun_times(d).sunset)


def parse_minutes(value, lang: str = "ja") -> int:
    """「HH:MM」か分（整数）。読めなければ ActionError。"""
    if isinstance(value, bool):
        raise ActionError(t("err.time", lang, v=repr(value)))
    if isinstance(value, int):
        m = value
    elif isinstance(value, str):
        m = parse_hm(value)
        if m is None and value.strip().isdigit():
            m = int(value.strip())
    else:
        m = None
    if m is None or not 0 <= m <= 24 * 60:
        raise ActionError(t("err.time", lang, v=repr(value)))
    return m


def _set_time(st: PlanState, res: ActionResult, key: str, value, lang: str = "ja") -> None:
    """出発・終了時刻を条件に当てる。出発は 6:00 以降、終了は 17:00 と日の入りの早い方で切る。

    今日の計画で出発が今より前なら今から組む（PlanContext.start）。ここは今の時刻を知らないので切らない。
    """
    c = st.conditions
    end_cap = day_end_of(c.visit_date.value)
    sunset_capped = end_cap < DAY_END_MAX
    if key == "start_time":
        m = parse_minutes(value, lang)
        if m < EARLIEST_START:
            raise ActionError(t("err.start_early", lang))
        if m > end_cap - DAY_OVER_MARGIN_MIN:
            raise ActionError(t("err.start_late", lang, t=hm(end_cap)))
        c.start_time.value, c.start_time.status = m, "confirmed"
        res.change_note = t("change.start", lang, t=hm(m))
        return
    if value == END_SUNSET:
        c.end_time.value, c.end_time.status = None, "confirmed"
        res.change_note = t("change.end_sunset" if sunset_capped else "change.end", lang, t=hm(end_cap))
        return
    m = parse_minutes(value, lang)
    if m < EARLIEST_START:
        raise ActionError(t("err.end_early", lang, t=hm(EARLIEST_START)))
    m = min(end_cap, m)
    c.end_time.value, c.end_time.status = m, "confirmed"
    sunset = sunset_capped and m == end_cap
    res.change_note = t("change.end_capped" if sunset else "change.end", lang, t=hm(m))


def weather_changed_note(prev_sig: str | None, sig: str, lang: str = "ja") -> str | None:
    if prev_sig is not None and prev_sig != sig:
        return t("note.weather_updated", lang)
    return None


def has_weak_member(st: PlanState) -> bool:
    """75歳以上の方か、未就学の子どもがいる（一番弱い人に合わせる対象）。"""
    c = st.conditions
    return bool(c.has_75plus.value) or c.youngest.value == "preschool"


def apply_weakest_member(st: PlanState, before: PlanState | None = None) -> None:
    """体力が既定値（default）のままなら、一番弱い人に合わせて「らく」を推定（inferred）にする。

    利用者が選んだ体力（confirmed）・LLM が推定した体力は上書きしない。同行者の条件を外して弱い人が
    いなくなったら、この規則で付けた「らく（推定）」を既定の「ふつう」に戻す（前の状態で弱い人がいて、
    体力が「らく（推定）」のままのときだけ）。
    """
    e = st.conditions.effort
    if has_weak_member(st):
        if e.status == "default":
            e.value, e.status = "easy", "inferred"
    elif (
        before is not None
        and has_weak_member(before)
        and e.status == "inferred"
        and e.value == "easy"
        and before.conditions.effort.status in ("default", "inferred")
        and before.conditions.effort.value in ("easy", "normal")
    ):
        e.value, e.status = "normal", "default"


def push_edit(state, target, status, change, text):
    """直しの記録（events の edit_requested・edit_result の元）。text はこのターンの返答の文（古い記録と見分ける）。"""
    push_history(state, "edit", target, status, json.dumps({**change, "text": text}, ensure_ascii=False))


def is_edit_turn(p) -> bool:
    """payload がこのターンの直しの結果か（返答は直しの文だけ）。前のターンの記録が残っているだけなら False。"""
    if (
        not (p.plan_state.history and p.plan_state.history[-1].kind == "edit" and p.change_note)
        or p.suggest_new_conversation
    ):
        return False
    try:
        return json.loads(p.plan_state.history[-1].change or "{}").get("text") == p.change_note
    except ValueError:
        return False
