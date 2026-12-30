"""操作をまとめて組み直し、頼まれた形か検証して成立済みの行程を守る段。"""

from __future__ import annotations

import re
import unicodedata
from itertools import combinations

from app.schemas.plan import Dismissed
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.travel import travel_minutes
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions, removal_requested
from app.usecases.planning.read.edit_request import CLAUSES
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied
from app.usecases.planning.run.edit_state import _EditRun, _resolve, on_route
from app.usecases.planning.run.edit_texts import unchanged_time_reply


def _decide_flags(run: _EditRun) -> None:
    """成立した操作（valid）から、お昼の依頼・景色のお昼・「もっと」を決める。_apply_ops のあと、以降の段より前に行う。"""
    run.lunch_requested = any(o.op == "set_lunch" for o in run.valid)
    run.scenic_lunch = run.lunch_requested and bool(re.search(r"景色|scenic|view", run.text, re.I))
    run.wants_more = any(o.op in ("more", "add") for o in run.valid)


def _kind_removed(run: _EditRun) -> set[str]:
    """利用者が名前でなく種類で外した（「温泉を外して」）体験の種類のうち、同じ文で入れたいと言っていないもの。"""
    data, ctx = run.data, run.ctx
    kinds: set[str] = set()
    wanted: set[str] = set()
    for clause in re.split(CLAUSES, unicodedata.normalize("NFKC", run.text).casefold()):
        if removal_requested(clause, data):
            if not mentions(clause, data, ctx):
                kinds.update(mentioned_tags(clause))
        else:
            wanted.update(mentioned_tags(clause))
    wanted.update(x for o in run.valid if o.op in ("add", "more") for x in (o.kind or "").split(","))
    return kinds - wanted


def _exclude_same_kind(run: _EditRun) -> None:
    """種類で外して別のものを入れるとき、組み直しの空きに、外した種類の別の体験を自動で足さない（この編集の組み直しの間だけ）。"""
    if not any(o.op in ("add", "more") for o in run.valid):
        return
    removed = {a for o in run.valid if o.op == "remove" and (a := _resolve(run, o.target)) in run.old}
    kinds = _kind_removed(run) & {
        x for a in removed for x in (run.data.activities[a].primary_tag, run.data.activities[a].secondary_tag)
    }
    if not kinds:
        return
    named = set(run.old) | set(run.included) | {d.id for d in run.st.dismissed}
    run.kind_excluded = {
        a.id for a in run.data.activities.values() if a.id not in named and {a.primary_tag, a.secondary_tag} & kinds
    }
    run.st.dismissed = [
        *run.st.dismissed,
        *(Dismissed(id=a) for a in sorted(run.kind_excluded)),
    ]  # automatic にしない（先ほど外した体験を戻す案に出さない）


def _rebuild_without_unplaceable(run: _EditRun) -> None:
    """外して名指しで入れる・名指しの体験に替える依頼で、入れたい体験が入らなかった（季節外など）とき、その空きに頼んでいない体験を足さない。
    入れたい体験を除き、外すだけの依頼と同じに、残る体験の数を保って組み直す（入らない理由は _say_what_was_dropped が言う）。"""
    st, old = run.st, run.old
    wanted = {o.target for o in run.valid if o.op == "add"} | {
        _resolve(run, o.with_) for o in run.valid if o.op == "replace"
    }
    missing = {a for a in wanted if a in run.included and a not in old} - set(activities(run.result))
    if (
        not missing
        or run.result.status != "ok"
        or not any(o.op in ("remove", "replace") for o in run.valid)
        or any(o.op == "more" for o in run.valid)
    ):
        return
    st.day.include = {a: slot for a, slot in run.included.items() if a not in missing}
    st.day.counts = {p: sum(old[a].slot == p for a in st.day.include if a in old) for p in ("morning", "afternoon")}
    st.day.addon = None
    rebuilt = engine.plan(st, run.now, run.weather, data=run.data, lang=run.lang)
    if rebuilt.status == "ok":
        run.result = rebuilt


def _first_build(run: _EditRun) -> None:
    """成立した操作をまとめて 1 回組み、最初の result を作る（時刻だけの変更は条件だけを更新する）。"""
    st, old, shown, ops, lang = run.st, run.old, run.shown, run.ops, run.lang
    st.day.include = run.included
    run.requested_removals = set(old) - set(run.included)
    if any(
        o.op in ("add", "more") for o in run.valid
    ):  # 外して入れる操作では、組み直しの空きに外した体験が戻らないよう、外したものを却下にする
        removed = {a for o in run.valid if o.op == "remove" and (a := _resolve(run, o.target)) in old}
        st.dismissed = [x for x in st.dismissed if x.id not in removed] + [Dismissed(id=a) for a in sorted(removed)]
        _exclude_same_kind(run)
    if any(o.op in ("fewer", "remove", "keep_only") for o in run.valid) and not any(
        o.op in ("more", "add") for o in run.valid
    ):
        st.day.counts = {p: sum(old[a].slot == p for a in run.included if a in old) for p in ("morning", "afternoon")}
        st.day.addon = None
    run.stable = (
        bool(run.valid)
        and all(o.op in ("set_start", "set_end") or (o.op == "extend_evening" and not o.target) for o in run.valid)
        and not run.specs
    )
    if run.stable:
        st.day.keep_only = list(old)
        # 保持候補は必須条件にしない。新しい時間に入らない分は外せる。
        st.day.include = {}
    if unchanged_time_reply(shown, shown, ops, lang):
        # 既に間に合う行程を組み直すと、滞在時間などまで変わり得る。条件だけを更新する。
        run.result = shown.model_copy(deep=True)
        run.result.plan_state.conditions = st.conditions.model_copy(deep=True)
        run.result.plan_state.day.evening_until = st.day.evening_until
    else:
        run.result = (
            engine.plan(st, run.now, run.weather, data=run.data, lang=lang)
            if run.valid
            else shown.model_copy(deep=True)
        )
        _rebuild_without_unplaceable(run)


def _rebuild_keeping_chosen(run: _EditRun):
    """時間に収まる利用者の選択を優先し、収まらない体験を外して組み直せた行程を返す（無ければ None）。"""
    st, shown, lang = run.st, run.shown, run.lang
    included = run.included
    chosen = set(st.pinned.values()) | set(st.day.edit_protected or [])
    priorities = sorted(included, key=lambda a: a not in chosen)
    subsets = [kept for size in range(len(priorities), -1, -1) for kept in combinations(priorities, size)]
    subsets.sort(key=lambda kept: (-len(set(kept) & chosen), -len(kept)))
    for kept in subsets:
        for area in (shown.area.id if shown.area else None, None):
            trial = st.model_copy(deep=True)
            trial.day.include = {a: included[a] for a in kept}
            trial.pinned = {p: a for p, a in trial.pinned.items() if a in kept}
            trial.day.counts = {}
            trial.day.edit_area = area
            candidate = engine.plan(trial, run.now, run.weather, data=run.data, lang=lang)
            if candidate.status == "ok" and activities(candidate) and set(kept) <= set(activities(candidate)):
                return candidate
    return None


def _fit_time_change(run: _EditRun) -> None:
    """時刻を変えて行程が収まらなくなったとき、体験を外して組み直す（選んだものは最後まで残す）。"""
    result = run.result
    if run.time_notes and (
        result.status != "ok" or not activities(result) or not set(run.included) <= set(activities(result))
    ):
        rebuilt = _rebuild_keeping_chosen(run)
        if rebuilt:
            run.result = rebuilt
            run.time_removals = set(run.old) - set(activities(rebuilt))
    if run.result.status != "ok" and run.time_notes:
        st, old = run.st, run.old
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in sorted(
            run.included, key=lambda a: (a in protected, -int(old[a].start.replace(":", "")) if a in old else 0)
        ):
            if aid in protected:
                continue
            st.day.include.pop(aid, None)
            run.result = engine.plan(st, run.now, run.weather, data=run.data, lang=run.lang)
            if run.result.status == "ok":
                break


def _lunch_options(run: _EditRun) -> None:
    """お昼の依頼（lunch_requested）で、行程の途中で寄れるお昼の場所を最大 2 つ試して、選べる案（options）にする。
    先頭の案で result を差し替えることがある。"""
    st, data, lunch, lang = run.st, run.data, run.lunch, run.lang
    if not run.lunch_requested:
        return
    anchor = next((data.activities[a].first_site for a in run.old), None)
    ranked = sorted(
        data.lunch_spots.values(), key=lambda x: travel_minutes(data, anchor, x.site_id)[0] if anchor else 0
    )
    if run.scenic_lunch:
        ranked = [
            x
            for x in ranked
            if x.value_tags.get("view", 0) or re.search(r"景色|眺|展望|海|view|scen", str(x.experience), re.I)
        ]
    current_scenic = run.scenic_lunch and lunch and any(x.id == lunch.spot_id for x in ranked)
    for spot in ranked:
        if lunch and spot.id == lunch.spot_id:
            continue
        trial = st.model_copy(deep=True)
        trial.day.lunch_spot = spot.id
        trial.day.lunch_search_extra = 30
        candidate = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
        found = next((s.lunch for s in candidate.slots if s.lunch and s.lunch.spot_id == spot.id), None)
        if (
            candidate.status != "ok"
            or not found
            or not set(run.included) <= set(activities(candidate))
            or not on_route(candidate, spot, PlanContext.build(data, trial, run.now, run.weather))
        ):
            continue
        run.options.append((found.name or spot.id, EditSpec(op="lunch", target=spot.id)))
        if (run.scenic_lunch and not current_scenic and len(run.options) == 1) or (
            not lunch and not any(s.lunch and s.lunch.spot_id for s in run.result.slots)
        ):
            run.result = candidate
        if len(run.options) >= 2:
            break
    if not run.options:
        run.options.append(
            ("Bring a packed lunch" if lang == "en" else "お弁当を持っていく", EditSpec(op="lunch", target="packed"))
        )
    if not run.specs and not run.time_notes:
        selected_lunch = next(
            (s.lunch for s in run.result.slots if s.lunch and (s.lunch.spot_id or s.lunch.packed)), None
        )
        explicit_lunch = next((o for o in run.valid if o.op == "set_lunch" and o.target), None)
        if not selected_lunch or (lunch and not explicit_lunch and (not run.scenic_lunch or current_scenic)):
            run.result = run.shown.model_copy(deep=True)


def _base_for(run: _EditRun, spec):
    """spec の成立を確かめる基準の行程（追加・移動・延長・短縮は、外す体験を除いた行程）。"""
    return run.baseline if spec.op in ("add", "add_one", "move", "extend", "shorten") else run.shown


def _satisfied(run: _EditRun, spec, after) -> bool:
    return edit_satisfied(spec, _base_for(run, spec), after, run.data)


def _make_baseline(run: _EditRun) -> None:
    """外す体験を除いた表示中の行程（baseline）を作る。included が確定した（_fit_time_change のあと）で行う。"""
    run.baseline = run.shown.model_copy(deep=True)
    run.baseline.slots = [s for s in run.baseline.slots if not s.activity_id or s.activity_id in run.included]
    removed = set(run.old) - set(run.included)
    if removed:
        # 体験を抜いただけの写しは、帰着・出発の時刻が元のまま（足す頼みが入らず、この行程を返すとき、外したのに帰着が古い）。外すだけで組み直した行程にする
        trial = run.st.model_copy(deep=True)
        trial.day.want_tags = list(run.shown.plan_state.day.want_tags)  # 足す頼みの種類は入れない（外すだけ）
        trial.day.include = dict(run.included)
        trial.day.counts = {
            p: sum(run.old[a].slot == p for a in run.included if a in run.old) for p in ("morning", "afternoon")
        }
        trial.day.addon = None
        rebuilt = engine.plan(trial, run.now, run.weather, data=run.data, lang=run.lang)
        if rebuilt.status == "ok" and set(activities(rebuilt)) == set(activities(run.baseline)):
            run.baseline = rebuilt


def _more_with_consent(run: _EditRun) -> None:
    """複数追加は、昼に一つ入っただけでも残りを同意済みの夕方まで試す。"""
    st, data, lang = run.st, run.data, run.lang
    baseline = run.baseline
    requested_more = sum(o.count or 1 for o in run.valid if o.op == "more")
    if run.consent and requested_more and len(activities(run.result)) < len(activities(baseline)) + requested_more:
        trial = st.model_copy(deep=True)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
        if (
            candidate.status == "ok"
            and set(activities(baseline)) <= set(activities(candidate))
            and len(activities(candidate)) > len(activities(run.result))
            and candidate.return_leg
        ):
            h, m = map(int, candidate.return_leg.time.split(":"))
            until = ((h * 60 + m + 9) // 10) * 10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            verified = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
            if verified.status == "ok" and set(activities(candidate)) <= set(activities(verified)):
                run.result = verified


def _keep_lunch_nearby(run: _EditRun) -> None:
    """元のお昼だけが営業時間・移動に合わなくなったら、体験を保持して近くを探す。"""
    result = run.result
    if run.lunch and result.status == "ok" and not any(s.lunch and s.lunch.spot_id for s in result.slots):
        alternate = result.plan_state.model_copy(deep=True)
        alternate.day.lunch_spot = None
        alternate.day.lunch_search_extra = 30
        candidate = engine.plan(alternate, run.now, run.weather, data=run.data, lang=run.lang)
        if (
            candidate.status == "ok"
            and set(activities(result)) <= set(activities(candidate))
            and any(s.lunch and s.lunch.spot_id for s in candidate.slots)
        ):
            run.result = candidate
