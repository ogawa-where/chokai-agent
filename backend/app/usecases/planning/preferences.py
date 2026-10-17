"""嗜好の更新の式と反応の規則表（docs/21 §6.3・§6.4・§6.6）。LLM を通さず、コードが適用する。

更新: mean ← (mean·n + v·w)/(n + w)、n ← n + w。mean は −1〜+2 に収める。
  チップ「もっと◯◯を」・前提の1行で関心を選ぶ  v=+2, w=W_CHIP=1（confirmed。E3 で {1,2,4} から決めた）
  「外す」＋興味がない                          主タグに v=−1, w=1（confirmed）
  「◯◯は外して」                                avoid=true（confirmed）
  チップ「◯◯を中心に」（好みを同じ地域で組めない日） ◯◯に v=+2, w=W_CHIP、ほかの好みを1段下げる
                                                （mean を FOCUS_LOWERED に。好みの数え方 LIKED_MIN を下回る）
変化の1行は状態の差分からコードが作る（LLM は作らない：17編 §3.5）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date

from app.schemas.plan import Dismissed, HistoryEntry, Interest, PlanAction, PlanState
from app.usecases.planning.assemble import LIKED_MIN
from app.usecases.planning.context import DAY_END_MAX, DAY_OVER_MARGIN_MIN, DAY_START, EFFORT_LABELS, SLOT_LABELS
from app.usecases.planning.dates import hm, md_label, parse_date_text, parse_hm, sun_times

# E3（eval/stage2・規則の模擬利用者 18型×365日）で {1,2,4} から決めた。往復数 1 は 1.31〜1.32、2 は 1.37〜1.38、
# 4 は 1.40。「チップでは湿原を選んだが実際は神社」型が早く直る分が、好きな関心の中で1件ずつ外す人の遅れを上回った
W_CHIP = 1.0
W_REACTION = 1.0
# 「◯◯を中心に」で、ほかの好みを下げる先。LIKED_MIN（好みとして網羅を数える）を下回るが、関心としては残る
# （0 より上なので、空いた枠では引き続き点が上がる）。好みから「1段」外す、という意味で 0.5
FOCUS_LOWERED = LIKED_MIN - 0.5
EFFORT_ORDER = ("easy", "normal", "hard")
HISTORY_MAX = 20
YOUNGEST_LABELS = {
    "none": "大人のみ", "preschool": "未就学の子ども", "elementary_low": "小学1〜3年生",
    "elementary_high": "小学4〜6年生", "junior_high_plus": "中学生以上の子ども",
}
CONDITION_LABELS = {
    "visit_date": "日付", "party_size": "人数", "youngest": "同行者", "has_75plus": "75歳以上の方",
    "has_car": "車", "pets": "ペット", "wheelchair": "車椅子", "effort": "体力",
    "start_time": "出発", "end_time": "終了",
}
# 終了時刻の「日の入りまで」（前提の1行の選択肢）。値は None（17:00 と日の入りの早い方）にする
END_SUNSET = "sunset"


class ActionError(ValueError):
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
    # confirmed は inferred より強い。一度 confirmed になった関心は confirmed のまま
    st = "confirmed" if "confirmed" in (cur.status, status) else status
    state.interests[tag] = Interest(mean=max(-1.0, min(2.0, mean)), n=n, status=st, avoid=cur.avoid)


def _effort_down(state: PlanState) -> str | None:
    cur = state.conditions.effort.value
    i = EFFORT_ORDER.index(cur)
    if i == 0:
        return None
    new = EFFORT_ORDER[i - 1]
    state.conditions.effort.value = new
    state.conditions.effort.status = "confirmed"
    return new


def _push_history(state: PlanState, kind: str, target: str | None, reason: str | None, change: str | None) -> None:
    seq = (state.history[-1].seq + 1) if state.history else 1
    state.history = [*state.history, HistoryEntry(seq=seq, kind=kind, target=target, reason=reason,
                                                  change=change)][-HISTORY_MAX:]


def _coerce_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "1", "yes", "あり"):
        return True
    if isinstance(v, str) and v.lower() in ("false", "0", "no", "なし"):
        return False
    raise ActionError(f"真偽値ではありません: {v!r}")


def apply_action(state: PlanState, action: PlanAction, *, today: Date, data, current_area: str | None,
                 current_slots: dict[str, str]) -> ActionResult:
    """操作を状態に当てる（元の state は変えない）。

    current_area / current_slots は、操作の前の状態で組んだプランの地域と枠（固定・ほかの地域で に使う）。
    """
    st = state.model_copy(deep=True)
    res = ActionResult(state=st)
    labels = data.tag_labels
    k = action.kind

    if k == "undo":  # 元に戻すは usecase（conversations.apply_plan_action）が snapshot から組み直す（§4.3）
        raise ActionError("元に戻すはここでは扱いません")
    if k == "recompute":
        _push_history(st, "recompute", None, None, None)
        return res

    if k == "remove":
        aid = action.activity_id
        if not aid or aid not in data.activities:
            raise ActionError("activity_id が不正です")
        act = data.activities[aid]
        reason = action.reason or "none"
        if all(d.id != aid for d in st.dismissed):
            st.dismissed = [*st.dismissed, Dismissed(id=aid, reason=reason)]
        st.pinned = {s: a for s, a in st.pinned.items() if a != aid}
        tag = act.primary_tag
        if reason == "not_interested":
            observe(st, tag, -1.0, W_REACTION)
            change = f"{tag} −1（観測1回分）"
            res.change_note = f"『興味がない』を受けて、{labels[tag]}の体験を控えめにしました"
        elif reason == "too_hard":
            new = _effort_down(st)
            if new is None:
                st.difficulty_cap = "L1"
                change = "difficulty ≤ L1"
                res.change_note = "『きつそう』を受けて、急な道を避けて組み直しました"
            else:
                change = f"effort → {new}"
                res.change_note = f"『きつそう』を受けて、体力の目安を「{EFFORT_LABELS[new]}」にしました"
        elif reason == "visited":
            change = None
            res.change_note = f"行ったことがある「{act.title}」を外しました"
        else:
            change = None
            res.change_note = f"「{act.title}」を外しました"
            prev = [h for h in st.history if h.kind == "remove"][-1:] if st.history else []
            if prev and prev[0].reason == "none" and prev[0].target in data.activities and \
                    data.activities[prev[0].target].primary_tag == tag and tag not in st.prompted_avoid:
                st.prompted_avoid = [*st.prompted_avoid, tag]
                res.extra_chips.append((f"avoid:{tag}", f"{labels[tag]}を控えますか？"))
        _push_history(st, "remove", aid, reason, change)
        return res

    if k in ("pin", "unpin"):
        slot = action.slot
        if slot is None:
            raise ActionError("slot が必要です")
        if k == "unpin":
            st.pinned = {s: a for s, a in st.pinned.items() if s != slot}
            res.change_note = f"{SLOT_LABELS[slot]}の固定を外しました"
            _push_history(st, "unpin", None, slot, None)
            return res
        aid = action.activity_id or current_slots.get(slot)
        if not aid or aid not in data.activities:
            raise ActionError("固定する体験がありません")
        st.pinned = {**{s: a for s, a in st.pinned.items() if a != aid}, slot: aid}
        res.change_note = f"{SLOT_LABELS[slot]}の「{data.activities[aid].title}」を固定しました"
        _push_history(st, "pin", aid, slot, None)
        return res

    if k == "chip":
        cid = action.chip_id or ""
        if cid.startswith("date:"):
            return _set_condition(st, res, "visit_date", cid[5:], today)
        if cid.startswith("time:"):
            # 出発時刻のチップ（need_time）。「time:now」は /plan が今の時刻の分に直してから来る
            if not cid[5:].isdigit():
                raise ActionError(f"チップが不正です: {cid}")
            return _set_condition(st, res, "start_time", int(cid[5:]), today)
        if cid in ("rain_mode", "fair_mode"):
            st.weather_mode = "rain" if cid == "rain_mode" else "fair"
            res.change_note = "雨の日版にしました" if cid == "rain_mode" else "晴れの日版にしました"
        elif cid == "easier":
            new = _effort_down(st)
            if new is None:
                st.difficulty_cap = "L1"
                res.change_note = "急な道を避けて組み直しました"
            else:
                res.change_note = f"体力の目安を「{EFFORT_LABELS[new]}」にしました"
        elif cid == "no_pets":
            st.conditions.pets.value = False
            st.conditions.pets.status = "confirmed"
            res.change_note = "ペットを連れない前提で組み直しました"
        elif cid == "harder":
            st.conditions.effort.value = "hard"
            st.conditions.effort.status = "confirmed"
            st.difficulty_cap = None
            res.change_note = f"体力の目安を「{EFFORT_LABELS['hard']}」にしました"
        elif cid == "steep":
            st.difficulty_cap = "L1"
            res.change_note = "急な道を避けて組み直しました"
        elif cid == "no_car":
            st.conditions.has_car.value = False
            st.conditions.has_car.status = "confirmed"
            res.change_note = "車なしで行ける体験で組み直しました"
        elif cid == "other_area":
            if current_area:
                st.excluded_areas = [*[a for a in st.excluded_areas if a != current_area], current_area]
                if set(st.excluded_areas) >= set(data.areas):
                    st.excluded_areas = [current_area]
                res.change_note = f"{data.areas.get(current_area, current_area)}以外の地域で組みました"
        elif cid.startswith("more:"):
            tag = cid[5:]
            if tag not in labels:
                raise ActionError(f"関心が不正です: {tag}")
            observe(st, tag, 2.0, W_CHIP)
            if st.interests[tag].avoid:
                st.interests[tag] = st.interests[tag].model_copy(update={"avoid": False})
            res.change_note = f"{labels[tag]}を多めにしました"
        elif cid.startswith("focus:"):
            # 好みを同じ地域で一緒に組めない日に、どれを中心にするかを選ぶ（render.chips が出す）。利用者の明示の
            # 選択なので confirmed の値を動かしてよい（E5：confirmed は明示の操作でだけ変わる）
            tag = cid[6:]
            if tag not in labels:
                raise ActionError(f"関心が不正です: {tag}")
            observe(st, tag, 2.0, W_CHIP)
            if st.interests[tag].avoid:
                st.interests[tag] = st.interests[tag].model_copy(update={"avoid": False})
            lowered = [t for t, i in st.interests.items()
                       if t != tag and not i.avoid and i.mean >= LIKED_MIN]
            for t in lowered:
                st.interests[t] = st.interests[t].model_copy(update={"mean": FOCUS_LOWERED, "status": "confirmed"})
            rest = "・".join(labels[t] for t in lowered)
            res.change_note = f"{labels[tag]}を中心にしました" + (f"（{rest}は控えめに）" if rest else "")
            _push_history(st, "chip", cid, None, "; ".join([f"{tag} +2", *(f"{t} → {FOCUS_LOWERED}" for t in lowered)]))
            return res
        elif cid.startswith("avoid:"):
            tag = cid[6:]
            if tag not in labels:
                raise ActionError(f"関心が不正です: {tag}")
            cur = st.interests.get(tag) or Interest()
            st.interests[tag] = cur.model_copy(update={"avoid": True, "status": "confirmed"})
            res.change_note = f"{labels[tag]}の体験を外しました"
        else:
            raise ActionError(f"チップが不正です: {cid}")
        _push_history(st, "chip", cid, None, None)
        return res

    if k == "set_condition":
        return _set_condition(st, res, action.key or "", action.value, today)
    raise ActionError(f"操作が不正です: {k}")


def _set_condition(st: PlanState, res: ActionResult, key: str, value, today: Date) -> ActionResult:
    c = st.conditions
    if key == "visit_date":
        d = None
        if isinstance(value, str):
            try:
                d = Date.fromisoformat(value)
            except ValueError:
                d = parse_date_text(value, today)
        if d is None:
            raise ActionError(f"日付を読めません: {value!r}")
        changed = d != c.visit_date.value
        c.visit_date.value, c.visit_date.status = d, "confirmed"
        st.excluded_areas = []
        res.change_note = f"日付を{md_label(d)}にしました"
        if changed:
            # 設計書 2026-10-17 §5.3：日付が変わったら固定は前の日のもの。外し、出発時刻の聞き返しも新しい日でやり直す
            had_pins = bool(st.pinned)
            st.pinned = {}
            st.prompted_time = False
            if had_pins:
                res.change_note += "。固定を外しました"
    elif key == "party_size":
        try:
            n = int(value)
        except (TypeError, ValueError) as e:
            raise ActionError("人数が不正です") from e
        if not 1 <= n <= 50:
            raise ActionError("人数が不正です")
        c.party_size.value, c.party_size.status = n, "confirmed"
        res.change_note = f"人数を{n}人にしました"
    elif key == "youngest":
        if value not in YOUNGEST_LABELS:
            raise ActionError("同行者が不正です")
        c.youngest.value, c.youngest.status = value, "confirmed"
        res.change_note = f"同行者を「{YOUNGEST_LABELS[value]}」にしました"
    elif key in ("has_75plus", "has_car", "pets", "wheelchair"):
        b = _coerce_bool(value)
        cond = getattr(c, key)
        cond.value, cond.status = b, "confirmed"
        word = {"has_75plus": ("75歳以上の方あり", "75歳以上の方なし"), "has_car": ("車あり", "車なし"),
                "pets": ("ペット同伴", "ペットなし"), "wheelchair": ("車椅子あり", "車椅子なし")}[key]
        res.change_note = f"「{word[0] if b else word[1]}」で組み直しました"
    elif key == "effort":
        if value not in EFFORT_ORDER:
            raise ActionError("体力が不正です")
        c.effort.value, c.effort.status = value, "confirmed"
        if value != "easy":
            st.difficulty_cap = None
        res.change_note = f"体力の目安を「{EFFORT_LABELS[value]}」にしました"
    elif key in ("start_time", "end_time"):
        _set_time(st, res, key, value)
    elif key == "interest":
        tag = str(value)
        if tag not in ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle"):
            raise ActionError("関心が不正です")
        observe(st, tag, 2.0, W_CHIP)
        res.change_note = None
    else:
        raise ActionError(f"項目が不正です: {key}")
    _push_history(st, "set_condition", key, None, str(value))
    return res


def day_end_of(d: Date | None) -> int:
    """その日の終わりの上限＝17:00 と日の入りの早い方（日付が未定なら 17:00）。設計書 2026-10-17 §5.2。"""
    return DAY_END_MAX if d is None else min(DAY_END_MAX, sun_times(d).sunset)


def _parse_minutes(value) -> int:
    """「HH:MM」か分（整数）。読めなければ ActionError。"""
    if isinstance(value, bool):
        raise ActionError(f"時刻が不正です: {value!r}")
    if isinstance(value, int):
        m = value
    elif isinstance(value, str):
        m = parse_hm(value)
        if m is None and value.strip().isdigit():
            m = int(value.strip())
    else:
        m = None
    if m is None or not 0 <= m <= 24 * 60:
        raise ActionError(f"時刻が不正です: {value!r}")
    return m


def _set_time(st: PlanState, res: ActionResult, key: str, value) -> None:
    """出発・終了時刻（§5.2）。出発は 9:00 より前を 9:00 に、終了は 17:00 と日の入りの早い方で切る。

    今日の計画で出発が今より前なら今から組む（PlanContext.start）。ここは今の時刻を知らないので切らない。
    """
    c = st.conditions
    end_cap = day_end_of(c.visit_date.value)
    sunset_capped = end_cap < DAY_END_MAX
    if key == "start_time":
        m = max(DAY_START, _parse_minutes(value))
        if m > end_cap - DAY_OVER_MARGIN_MIN:
            raise ActionError(f"出発が遅すぎます（終了 {hm(end_cap)} まで）")
        c.start_time.value, c.start_time.status = m, "confirmed"
        res.change_note = f"出発を{hm(m)}にしました"
        return
    if value == END_SUNSET:
        c.end_time.value, c.end_time.status = None, "confirmed"
        res.change_note = f"終了を日の入り（{hm(end_cap)}）にしました" if sunset_capped else f"終了を{hm(end_cap)}にしました"
        return
    m = _parse_minutes(value)
    if m < DAY_START:
        raise ActionError(f"終了が早すぎます（出発は {hm(DAY_START)} から）")
    m = min(end_cap, m)
    c.end_time.value, c.end_time.status = m, "confirmed"
    sunset = sunset_capped and m == end_cap
    res.change_note = f"終了を{hm(m)}（日の入り）にしました" if sunset else f"終了を{hm(m)}にしました"


def weather_changed_note(prev_sig: str | None, sig: str) -> str | None:
    if prev_sig is not None and prev_sig != sig:
        return "天気の情報が更新されました"
    return None

