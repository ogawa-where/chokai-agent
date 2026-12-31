"""表示中のプランへの直しの検査：EditSpec から試し組みの状態を作り（_prepare）、直しが成立したかを確かめる（edit_satisfied）。
実行は run/plan_edit.py と edit_* の段。"""

from app.schemas.plan import Dismissed, PlanAction
from app.usecases.planning.apply.preferences import apply_action
from app.usecases.planning.core.plan_view import (
    activities,
    minutes,
    period,
)


def prepare(spec, state, shown, data):
    st = state.model_copy(deep=True)
    old = activities(shown)
    if shown.mode == "rain" and st.weather_mode == "auto":
        st.weather_mode = "rain"
    d = st.day
    d.short_activities = list(dict.fromkeys([*d.short_activities, *spec.short_ids]))
    if spec.counts:
        d.counts = dict(spec.counts)
    if (
        spec.op != "keep"
        and shown.area
        and len({data.site_of(data.activities[a]).area for a in old if a in data.activities}) > 1
    ):
        d.edit_area = shown.area.id
    # 体験の削除でも、表示中のお昼の希望を引き継ぐ
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    if lunch:
        d.lunch_spot = lunch.spot_id
    d.include = {
        a: "any"
        for a in old
        if not (spec.op in ("remove", "replace", "keep") and (a == spec.target or spec.op == "keep"))
    }
    d.want_tags = []
    if spec.op == "extend" and spec.keep:
        d.edit_area = shown.area.id if shown.area else None
        d.include = dict.fromkeys(spec.keep, "any")
        if spec.target and spec.when:
            d.include[spec.target] = spec.when

    def dismiss(a):
        if a:
            st.dismissed = [x for x in st.dismissed if x.id != a] + [Dismissed(id=a)]

    if spec.op in ("add", "move") and spec.target in data.activities:
        d.include[spec.target] = spec.when or "any"
    if spec.op == "add_one" or (spec.op == "add" and spec.target not in old):
        slots = {f"{s.slot}#{i}": s.activity_id for i, s in enumerate(old.values())}
        if spec.when in ("morning", "afternoon"):
            d.counts = {p: sum(s.slot == p for s in old.values()) for p in ("morning", "afternoon")}
        if len(old) < 4:
            key = (
                f"count_{spec.when}"
                if spec.op == "add_one" and spec.when in ("morning", "afternoon")
                else "count_total"
            )
            st = apply_action(
                st,
                PlanAction(kind="set_condition", key=key, value="+1"),
                today=st.conditions.visit_date.value,
                data=data,
                current_area=shown.area.id if shown.area else None,
                current_slots=slots,
            ).state
            d = st.day
        d.want_tags = spec.tags
    if spec.op == "add" and spec.tags:
        d.want_tags = spec.tags
    if spec.op in ("remove", "replace"):
        if spec.op == "replace" and spec.with_id:
            # 名指しの交換は、利用者自身による固定解除も含む。
            st.pinned = {k: v for k, v in st.pinned.items() if v != spec.target}
            d.edit_protected = [
                a for a in (d.edit_protected if d.edit_protected is not None else state.day.include) if a != spec.target
            ]
        dismiss(spec.target)
        if spec.op == "replace":
            if spec.with_id:
                d.include[spec.with_id] = old[spec.target].slot if spec.target in old else "any"
            else:
                d.want_tags = spec.tags
    if spec.op == "keep":
        d.include = dict.fromkeys(spec.keep, "any")
        for a in old:
            if a not in spec.keep:
                dismiss(a)
    if spec.op == "shorten" and spec.target in data.activities:
        d.short_activities = list(dict.fromkeys([*d.short_activities, spec.target]))
    if spec.op in ("extend", "shorten") and spec.until is not None:
        st.conditions.end_time.value = spec.until
        st.conditions.end_time.status = "confirmed"
        d.evening_until = spec.until if spec.op == "extend" else None
    st.dismissed = [x for x in st.dismissed if x.id not in d.include]
    return st


def edit_satisfied(spec, before, after, data):
    old, new = activities(before), activities(after)
    if (spec.target and spec.target not in data.activities) or after.status != "ok":
        return False
    if spec.op in ("add", "add_one", "move", "extend", "shorten") and not set(old) <= set(new):
        return False
    if spec.op == "extend" and spec.keep and not set(spec.keep) <= set(new):
        return False

    def matches(a, when):
        return a in new and (not when or when == "any" or period(new[a], "en") == when)

    tagged = any(
        a not in after.plan_state.day.include
        and bool({data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(spec.tags))
        for a in new
    )
    if spec.op in ("add", "move"):
        return matches(spec.target, spec.when)
    if spec.op == "add_one":
        in_period = spec.when not in ("morning", "afternoon") or sum(
            period(x, "en") == spec.when for x in new.values()
        ) > sum(period(x, "en") == spec.when for x in old.values())
        return set(old) <= set(new) and len(new) > len(old) and (not spec.tags or tagged) and in_period
    if spec.op == "remove":
        return spec.target not in new
    if spec.op == "replace":
        return spec.target not in new and (
            spec.with_id in new if spec.with_id else bool(set(new) - set(old)) and (not spec.tags or tagged)
        )
    if spec.op == "keep":
        return set(spec.keep) <= set(new) and not (set(old) - set(spec.keep)) & set(new)
    if spec.op == "extend" and spec.target and not matches(spec.target, spec.when):
        return False
    if spec.op == "shorten" and spec.target in old and spec.target in new:
        return minutes(new[spec.target].end) - minutes(new[spec.target].start) < minutes(
            old[spec.target].end
        ) - minutes(old[spec.target].start)
    return spec.until is not None and (after.return_leg is None or minutes(after.return_leg.time) <= spec.until)
