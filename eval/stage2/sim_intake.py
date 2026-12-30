"""Seeded, offline rule-based intake comparison. All user actions use engine.plan.
Run: backend/.venv/bin/python eval/stage2/sim_intake.py --run-name sim --n 240"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import statistics
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from value_coverage import DATES, D, now_for

from app.schemas.plan import VALUE_IDS, PlanAction, PlanState
from app.usecases.planning.core import assemble
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write import intake_cards, voi

OUT = Path(__file__).resolve().parent / "results" / "sim_intake"
FLOWS = ["A", "B40", "B41", "C"]
ORDER = ("has_car", "youngest", "has_75plus", "wheelchair", "party_size", "effort", "start_time", "end_time")


def personas(n=240, seed=35):
    rng = random.Random(seed)
    tags = sorted({t for a in D.activities.values() for t in (a.primary_tag, a.secondary_tag) if t})
    rows = []
    for i in range(n):
        children = rng.random() < 0.25
        adults = rng.randint(1, 4)
        rows.append(
            dict(
                id=i,
                visit_date=rng.choice(DATES).isoformat(),
                start_time=rng.choices([480, 540, 600, 780], [15, 45, 25, 15])[0],
                end_time=rng.choices([None, 900, 960], [60, 20, 20])[0],
                adults=adults,
                party_size=adults + int(children),
                youngest=rng.choice(["preschool", "elementary_low", "elementary_high", "junior_high_plus"])
                if children
                else "none",
                has_75plus=rng.random() < 0.10,
                wheelchair=rng.random() < 0.04,
                has_car=rng.random() < 0.8,
                effort=rng.choices(["easy", "normal", "hard"], [30, 45, 25])[0],
                interests=rng.sample(tags, rng.randint(1, 2)),
                values=rng.sample(list(VALUE_IDS), rng.randint(1, 2)),
            )
        )
    # Separate RNG preserves every date/time/party/value preference.
    origins = random.Random(seed + 3600)
    stations = {o.id: o for o in D.origins}
    sites = sorted(D.sites.values(), key=lambda site: site.id)
    for row in rows:
        choice = origins.random()
        if 0.5 <= choice < 0.85:
            row["origin"] = "ORG-0001" if choice < 0.7 else "ORG-0002"
        else:
            point = stations["ORG-0006"] if choice < 0.5 else origins.choice(sites)
            row["origin"] = f"here:{point.lat:.2f},{point.lon:.2f}"
    weather_rng = random.Random(seed + 4100)
    attitudes = random.Random(seed + 4200)
    for row in rows:
        row["rainy"] = weather_rng.random() < 0.35
        row.update(
            rain_ok=attitudes.random() < 0.4,
            prefers_peak=attitudes.random() < 0.6,
            booking_ok=attitudes.random() < 0.5,
            bear_ok=attitudes.random() < 0.7,
            previous_activities=[],
            avoid_previous=False,
        )
        if attitudes.random() < 0.3:
            st = true_state(PlanState(), row)
            ctx = PlanContext.build(D, st, now_for(st.conditions.visit_date.value), weather_for(row))
            ev = assemble.Evaluator(ctx)
            usable = [
                a
                for a in D.activities.values()
                if assemble.is_usable(ev.all(assemble.mode_for(ctx, D.site_of(a).area))[a.id], ctx)
            ]
            matched = [a for a in usable if {a.primary_tag, a.secondary_tag} & set(row["interests"])]
            pool = matched if len(matched) >= 2 else usable
            row["previous_activities"] = [a.id for a in attitudes.sample(pool, min(2, len(pool)))]
            row["avoid_previous"] = attitudes.random() < 0.6
    return rows


def weather_for(person):
    from app.schemas.weather import DayForecast, WeatherContext

    day = date.fromisoformat(person["visit_date"])
    rainy = person.get("rainy", False)
    return WeatherContext(
        fetched_at=now_for(day),
        forecast_ok=True,
        warnings_ok=True,
        volcano_ok=True,
        forecasts={
            pref: [
                DayForecast(
                    date=day,
                    weather_code="300" if rainy else "100",
                    weather_text="雨" if rainy else "晴れ",
                    pop=70 if rainy else 10,
                    source_area=pref,
                )
            ]
            for pref in ("050000", "060000")
        },
    )


def stay_answer(p, person, now):
    from app.usecases.planning.apply.stay import apply_stay

    truth = PlanContext.build(D, true_state(p.plan_state, person), now, weather_for(person))
    candidates = []
    for option in p.question.options:
        choice = option.action.chip_id.split(":", 1)[1]
        if choice == "custom":
            continue
        state = p.plan_state.model_copy(deep=True)
        apply_stay(state, choice, now, D, weather_for(person), "ja")
        ctx = PlanContext.build(D, state, now, weather_for(person))
        ds, de = abs(ctx.start - person["start_time"]), abs(ctx.end - truth.end)
        if max(ds, de) <= 30:
            candidates.append((ds + de, option.action))
    return min(candidates, key=lambda x: x[0])[1] if candidates else PlanAction(kind="chip", chip_id="stay:custom")


def action(key, value):
    return PlanAction(kind="set_condition", key=key, value="sunset" if key == "end_time" and value is None else value)


def answer(p, person, flow):
    q = p.question
    key = q.key if q else "visit_date" if p.status == "need_date" else "start_time"
    if key in ("rain", "peak", "repeat", "walk", "booking", "bear"):
        return situational_action(key, person)
    if key == "stay":
        return stay_answer(p, person, now_for(date.fromisoformat(person["visit_date"])))
    if key == "origin":
        return (
            action("origin", person["origin"])
            if person["origin"].startswith("here:")
            else PlanAction(kind="chip", chip_id="origin:" + person["origin"])
        )
    if key == "start_past":
        return PlanAction(kind="chip", chip_id="time:now")
    if key == "values":
        return action("values", ",".join(person["values"]))
    if key == "experience":
        opts = [
            o
            for o in q.options
            if o.activity_id and any(D.value_tags.get(o.activity_id, {}).get(v) == 2 for v in person["values"])
        ]
        matched = [
            o
            for o in opts
            if {D.activities[o.activity_id].primary_tag, D.activities[o.activity_id].secondary_tag}
            & set(person["interests"])
        ]
        return (matched or opts or [next(o for o in q.options if o.action.chip_id == "omakase")])[0].action
    if key == "start_time":
        items = [dict(key="start_time", value=person["start_time"])]
        if person["end_time"] is not None:
            items.append(dict(key="end_time", value=person["end_time"]))
        return PlanAction(kind="set_conditions", items=items)
    if key == "party":
        if flow == "A":
            index = 3 if person["youngest"] != "none" else min(person["adults"], 3) - 1
            return q.options[index].action
        # One UI card only; overlapping attributes are disclosed by corrections.
        target = (
            "children"
            if person["youngest"] != "none"
            else "wheelchair"
            if person["wheelchair"]
            else "older"
            if person["has_75plus"]
            else "adults"
        )
        if target == "children":
            return next(o.action for o in q.options if o.label == "子どもも一緒")
        for attr, name in [("wheelchair", "wheelchair"), ("has_75plus", "older")]:
            if target == name:
                return next(o.action for o in q.options if any(x.key == attr for x in o.action.items or []))
        counts = [o for o in q.options if o.label in ("ひとり", "大人2人", "大人3人以上")]
        return counts[min(person["adults"], 3) - 1].action
    if key == "interest":
        return next(
            (o.action for o in q.options if o.action.value == person["interests"][0]),
            next(o.action for o in q.options if o.skip or o.action.chip_id == "omakase"),
        )
    if key in person:
        return action(key, person[key])
    raise AssertionError((p.status, key))


def situational_action(key, person):
    if key == "rain" or key == "rain_outdoor":
        return action("weather_mode", "fair" if person["rain_ok"] else "rain")
    if key == "peak":
        return action("peak_first", person["prefers_peak"])
    if key == "repeat":
        return action("avoid_previous", person["avoid_previous"])
    if key == "walk":
        return action("effort", "easy" if person["effort"] == "easy" else "normal")
    if key in ("booking", "bear"):
        return action(key, "keep" if person[key + "_ok"] else "drop")
    raise AssertionError(key)


def ids(p):
    return [s.activity_id for s in p.slots if s.activity_id]


def true_state(st, person):
    st = st.model_copy(deep=True)
    for key in ("visit_date", *ORDER):
        c = getattr(st.conditions, key)
        c.value = date.fromisoformat(person[key]) if key == "visit_date" else person[key]
        c.status = "confirmed"
    from app.usecases.planning.core.origin import resolve_place

    st.origin = resolve_place(person["origin"], D)
    return st


def fit(p, person):
    truth = true_state(p.plan_state, person)
    now = now_for(date.fromisoformat(person["visit_date"]))
    ctx = PlanContext.build(D, truth, now, weather_for(person))
    ev = assemble.Evaluator(ctx)
    usable = {
        a.id
        for a in D.activities.values()
        if assemble.is_usable(ev.all(assemble.mode_for(ctx, D.site_of(a).area))[a.id], ctx)
    }
    acts = ids(p)
    blocked = [a for a in acts if a not in usable]
    minutes = lambda s: int(s.split(":")[0]) * 60 + int(s.split(":")[1])
    outside = [
        s.activity_id
        for s in p.slots
        if s.activity_id and (minutes(s.start) < person["start_time"] or minutes(s.end) > ctx.end)
    ]
    # 出発地を聞かない A/C も、実際の出発地からの往復で判定する。
    from app.usecases.planning.core.travel import origin_minutes, round5

    def site_id(slot):
        if slot.activity_id:
            return D.site_of(D.activities[slot.activity_id]).id
        if slot.point:
            return next(
                (site.id for site in D.sites.values() if site.lat == slot.point.lat and site.lon == slot.point.lon),
                None,
            )
        return None

    located = [s for s in p.slots if site_id(s)]
    travel_outside = []
    if located:
        first, last = located[0], located[-1]
        outward = round5(origin_minutes(D, truth.origin, site_id(first))[0])
        inward = round5(origin_minutes(D, truth.origin, site_id(last))[0])
        if minutes(first.start) - outward < person["start_time"]:
            travel_outside.append("departure")
        if truth.origin.return_trip and minutes(last.end) + inward > ctx.end:
            travel_outside.append("return")
    if p.departure and minutes(p.departure.time) < person["start_time"] and "departure" not in travel_outside:
        travel_outside.append("departure")
    if (
        p.return_leg
        and truth.origin.return_trip
        and minutes(p.return_leg.time) > ctx.end
        and "return" not in travel_outside
    ):
        travel_outside.append("return")
    missing_plan = False
    if p.status == "no_plan":
        probe = plan(truth, now, weather_for(person), data=D, lang="ja")
        missing_plan = probe.status == "ok" and bool(ids(probe))
    hits = [any(D.value_tags.get(a, {}).get(v) == 2 for a in acts) for v in person["values"]]
    ceiling = [any(D.value_tags.get(a, {}).get(v) == 2 for a in usable) for v in person["values"]]
    violations = len(blocked) + len(outside) + len(travel_outside) + int(missing_plan)
    from app.usecases.planning.core.gates import bear_notices
    from app.usecases.planning.core.scoring import season_fit
    from app.usecases.planning.core.verify import assemble_day

    mismatch = []
    if person.get("rainy"):
        if not person["rain_ok"] and any(
            D.activities[a].weather >= 3 and D.activities[a].indoor_outdoor == "outdoor" for a in acts
        ):
            mismatch.append("rain")
        if person["rain_ok"] and getattr(p, "mode", "fair") == "rain":
            alt = p.plan_state.model_copy(deep=True)
            alt.weather_mode = "fair"
            _, result = assemble_day(alt, now, weather_for(person), D)
            if result.plan and any(it.act and it.act.indoor_outdoor == "outdoor" for it in result.plan.items):
                mismatch.append("rain_outdoor")
    if (
        person.get("prefers_peak")
        and not any(season_fit(D.activities[a], ctx.day)[0] == 1 for a in acts)
        and any(season_fit(D.activities[a], ctx.day)[0] == 1 for a in usable)
    ):
        mismatch.append("peak")
    if person.get("avoid_previous") and set(acts) & set(person.get("previous_activities", [])):
        mismatch.append("repeat")
    focus = p.plan_state.focus or next(iter(p.plan_state.pinned.values()), None)
    if focus in acts:
        act = D.activities[focus]
        if not person.get("booking_ok", True) and (act.raw.get("booking") or {}).get("required"):
            mismatch.append("booking")
            violations += 1
        if not person.get("bear_ok", True) and bear_notices(act, ctx, act.indoor_outdoor != "indoor")[1]:
            mismatch.append("bear")
    satisfied = not violations and (any(hits) or not any(ceiling))
    return dict(
        situational_mismatch=mismatch,
        fit_all=satisfied and not mismatch,
        violations=violations,
        blocked=blocked,
        outside=outside,
        travel_outside=travel_outside,
        missing_plan=missing_plan,
        coverage_any=any(hits),
        coverage_all=all(hits),
        ceiling_any=any(ceiling),
        ceiling_all=all(ceiling),
        coverage_relative_any=any(h and c for h, c in zip(hits, ceiling)),
        coverage_relative_all=all(h for h, c in zip(hits, ceiling) if c),
        interest_match=sum(
            bool({D.activities[a].primary_tag, D.activities[a].secondary_tag} & set(person["interests"])) for a in acts
        )
        / len(acts)
        if acts
        else 0,
        satisfied=not violations and (any(hits) or not any(ceiling)),
    )


def premise_mismatch(p, person, questions, now):
    """Compare unasked conditions, using effective UI time limits on both sides."""
    asked = set()
    for q in questions:
        act = q["action"]
        if act.get("kind") == "set_condition":
            asked.add(act.get("key"))
        for item in act.get("items") or []:
            asked.add(item["key"])
    ctx = PlanContext.build(D, p.plan_state, now, weather_for(person))
    truth = PlanContext.build(D, true_state(p.plan_state, person), now, weather_for(person))
    wrong = {}
    for k in ORDER:
        used, actual = getattr(p.plan_state.conditions, k).value, person[k]
        if k in ("start_time", "end_time"):
            attr = "start" if k == "start_time" else "end"
            used, actual = getattr(ctx, attr), getattr(truth, attr)
        if k not in asked and used != actual:
            wrong[k] = dict(used=used, truth=actual)
    shown_keys = set()
    if "voi" in p.plan_state.asked and intake_cards.premise_line(p.plan_state, D, "ja"):
        for marker, keys in [
            ("party_count", ("party_size", "youngest", "has_75plus", "wheelchair")),
            ("has_car", ("has_car",)),
            ("effort", ("effort",)),
        ]:
            if "premise:" + marker in p.plan_state.asked:
                # party wording shows the count and only its selected qualifier.
                shown_keys.update(keys[:1])
                if marker == "party_count":
                    c = p.plan_state.conditions
                    qualifier = (
                        "wheelchair" if c.wheelchair.value else "has_75plus" if c.has_75plus.value else "youngest"
                    )
                    if qualifier != "youngest" or c.youngest.value != "none":
                        shown_keys.add(qualifier)
    return dict(
        wrong=wrong, shown=[k for k in wrong if k in shown_keys], silent=[k for k in wrong if k not in shown_keys]
    )


def correct(p, person, now):
    corrections = []
    current = fit(p, person)
    restated = False
    for _ in range(4):
        if current["satisfied"]:
            break
        differing = [
            k
            for k in ORDER
            if getattr(p.plan_state.conditions, k).value != person[k]
            and not (k == "start_time" and (getattr(p.plan_state.conditions, k).value or 540) == max(540, person[k]))
            and not (
                k == "end_time"
                and person[k] is not None
                and getattr(p.plan_state.conditions, k).value
                == min(person[k], PlanContext.build(D, p.plan_state, now, weather_for(person)).day_end)
            )
        ]
        # A condition explains a violation if restoring its assumed value in
        # the true context makes a blocked activity usable (or fixes time).
        explaining = []
        for k in differing:
            if k in ("start_time", "end_time") and current["outside"]:
                explaining.append(k)
            elif current["blocked"]:
                probe = true_state(p.plan_state, person)
                getattr(probe.conditions, k).value = getattr(p.plan_state.conditions, k).value
                ctx = PlanContext.build(D, probe, now, weather_for(person))
                ev = assemble.Evaluator(ctx)
                if any(
                    assemble.is_usable(ev.all(assemble.mode_for(ctx, D.site_of(D.activities[a]).area))[a], ctx)
                    for a in current["blocked"]
                ):
                    explaining.append(k)
        if current["travel_outside"] and p.plan_state.origin is None:
            k, act = "origin", action("origin", person["origin"])
        elif differing:
            k = (explaining or differing)[0]
            act = action(k, person[k])
        elif not current["coverage_any"] and not restated:
            k, restated = "values", True
            act = action(k, ",".join(person["values"]))
        else:
            break
        before = ids(p)
        p = plan(p.plan_state, now, weather_for(person), act, data=D, lang="ja")
        assert p.status in ("ok", "no_plan"), p.status
        current = fit(p, person)
        corrections.append(
            dict(key=k, action=act.storage_fields(), replaced=len(set(before) - set(ids(p))), ids=ids(p), fit=current)
        )
    for key in list(current["situational_mismatch"]):
        before = ids(p)
        p = plan(p.plan_state, now, weather_for(person), situational_action(key, person), data=D, lang="ja")
        current = fit(p, person)
        corrections.append(
            dict(
                key=key,
                action=situational_action(key, person).storage_fields(),
                replaced=len(set(before) - set(ids(p))),
                ids=ids(p),
                fit=current,
            )
        )
    return corrections, current


def job(args):
    person, flow = args
    original = voi.VOI_MODE, voi.VOI_MIN_CHANGED
    try:
        voi.RESULT_CACHE.clear()
        st = PlanState(
            intake=True,
            asked=["voi", "agentq"] if flow == "B41" else ["voi"] if flow == "B40" else [],
            previous_activities=person.get("previous_activities", []),
        )
        if flow == "C":
            st.prompted_time = True
            # visit_date actions reset prompted_time; confirm the default
            # start (None = 09:00) so this reference never asks time.
            st.conditions.start_time.status = "confirmed"
            st.asked += ["start_time", "party", "has_car", "effort", "interest"]
        now = now_for(date.fromisoformat(person["visit_date"]))
        p = plan(st, now, weather_for(person), data=D, lang="ja")
        questions = []
        for _ in range(30):
            if not p.status.startswith("need_"):
                break
            act = answer(p, person, flow)
            questions.append(
                dict(
                    key=p.question.key if p.question else "visit_date" if p.status == "need_date" else "start_time",
                    text=p.question.text if p.question else p.notes,
                    action=act.storage_fields(),
                )
            )
            p = plan(p.plan_state, now, weather_for(person), act, data=D, lang="ja")
        assert p.status in ("ok", "no_plan"), p.status
        first = fit(p, person)
        truth = PlanContext.build(D, true_state(p.plan_state, person), now, weather_for(person))
        long_day = person["start_time"] <= 600 and person["end_time"] is None
        rows = [s for s in p.slots if s.activity_id or s.kind == "lunch"]
        end = p.return_leg.time if p.return_leg else rows[-1].end if rows else None

        def minutes(text):
            h, m = map(int, text.split(":"))
            return h * 60 + m

        first["spare_minutes"] = truth.end - minutes(end) if long_day and end else None
        first["addon_offered"] = bool(getattr(p, "addon_offer", None))
        # 窓のうち体験・お昼・移動（往復を含む）で埋まっていない分（朝の空きも数える）
        if long_day and rows:
            window = truth.end - max(person["start_time"], 540)
            used = sum(minutes(s.end) - minutes(s.start) for s in rows) + sum(s.travel_minutes or 0 for s in rows)
            used += (p.return_leg.travel_minutes or 0) if p.return_leg else 0
            first["idle_minutes"] = window - used
        first_ids, first_status = ids(p), p.status
        markers = list(p.plan_state.asked)
        mismatch = premise_mismatch(p, person, questions, now)
        corrections, current = correct(p, person, now)
        fixed = p
        assumption_fix = None
        if mismatch["wrong"]:
            fix_action = PlanAction(
                kind="set_conditions",
                items=[
                    dict(key=k, value="sunset" if k == "end_time" and person[k] is None else person[k])
                    for k in mismatch["wrong"]
                ],
            )
            fixed = plan(p.plan_state.model_copy(deep=True), now, weather_for(person), fix_action, data=D, lang="ja")
            assert fixed.status in ("ok", "no_plan"), fixed.status
            assumption_fix = dict(
                action=fix_action.storage_fields(),
                replaced=len(set(first_ids) - set(ids(fixed))),
                ids=ids(fixed),
                fit=fit(fixed, person),
            )
        realistic_corrections, realistic_fit = correct(fixed, person, now)
        return dict(
            persona=person["id"],
            flow=flow,
            questions=questions,
            question_count=len(questions),
            first_status=first_status,
            first_ids=first_ids,
            first_titles=[D.activities[a].title for a in first_ids],
            first=first,
            markers=markers,
            corrections=corrections,
            premise_mismatch=mismatch,
            assumption_fix=assumption_fix,
            realistic_corrections=realistic_corrections,
            realistic_gave_up=not realistic_fit["satisfied"],
            realistic_turns=len(questions) + bool(mismatch["wrong"]) + len(realistic_corrections),
            gave_up=not current["satisfied"],
            total_turns=len(questions) + len(corrections),
        )
    finally:
        voi.VOI_MODE, voi.VOI_MIN_CHANGED = original
        voi.RESULT_CACHE.clear()


def summarize(rows):
    mean = lambda vals: statistics.mean(vals) if vals else None
    m = dict(
        n=len(rows),
        questions_mean=mean([r["question_count"] for r in rows]),
        questions_median=statistics.median(r["question_count"] for r in rows),
        violation_rate=mean([r["first"]["violations"] > 0 for r in rows]),
        violations_mean=mean([r["first"]["violations"] for r in rows]),
        corrections_mean=mean([len(r["corrections"]) for r in rows]),
        replaced_mean=mean([sum(c["replaced"] for c in r["corrections"]) for r in rows]),
        replacement_per_correction=mean([c["replaced"] for r in rows for c in r["corrections"]]),
        gave_up=mean([r["gave_up"] for r in rows]),
        total_turns=mean([r["total_turns"] for r in rows]),
        skipped=dict(Counter(x for r in rows for x in r["markers"] if x.startswith(("skip:", "premise:")))),
        asked=dict(Counter(q["key"] for r in rows for q in r["questions"])),
    )
    spares = sorted(r["first"]["spare_minutes"] for r in rows if r["first"].get("spare_minutes") is not None)
    if spares:
        q = statistics.quantiles(spares, n=4, method="inclusive") if len(spares) > 1 else spares * 3
        m["spare_at_return"] = dict(
            n=len(spares),
            min=min(spares),
            p25=q[0],
            median=statistics.median(spares),
            p75=q[2],
            max=max(spares),
            share_ge90=mean([x >= 90 for x in spares]),
            offers=sum(
                r["first"].get("addon_offered", False) for r in rows if r["first"].get("spare_minutes") is not None
            ),
        )
    idles = sorted(r["first"]["idle_minutes"] for r in rows if r["first"].get("idle_minutes") is not None)
    if idles:
        q = statistics.quantiles(idles, n=4, method="inclusive") if len(idles) > 1 else idles * 3
        m["idle_in_window"] = dict(
            n=len(idles),
            min=min(idles),
            p25=q[0],
            median=statistics.median(idles),
            p75=q[2],
            max=max(idles),
            share_ge90=mean([x >= 90 for x in idles]),
        )
    for key in ("stay", "origin", "start_past"):
        m["asked"].setdefault(key, 0)
    m["custom_picker_count"] = sum(
        any(q["action"].get("chip_id") == "stay:custom" for q in r["questions"]) for r in rows
    )
    m["custom_picker_rate"] = mean(
        [any(q["action"].get("chip_id") == "stay:custom" for q in r["questions"]) for r in rows]
    )
    for category in ("wrong", "shown", "silent"):
        counts = [len(r["premise_mismatch"][category]) for r in rows]
        m[category + "_rate"] = mean([n > 0 for n in counts])
        m[category + "_mean"] = mean(counts)
        m[category + "_keys"] = dict(Counter(k for r in rows for k in r["premise_mismatch"][category]))
    m["realistic_turns"] = mean([r["realistic_turns"] for r in rows])
    m["realistic_corrections_mean"] = mean([len(r["realistic_corrections"]) for r in rows])
    m["assumption_fix_replaced_mean"] = mean(
        [r["assumption_fix"]["replaced"] if r["assumption_fix"] else 0 for r in rows]
    )
    m["assumption_fix_replaced_conditional"] = mean(
        [r["assumption_fix"]["replaced"] for r in rows if r["assumption_fix"]]
    )
    m["realistic_gave_up"] = mean([r["realistic_gave_up"] for r in rows])
    for k in ("coverage_any", "coverage_all", "ceiling_any", "ceiling_all", "interest_match", "satisfied"):
        m[k] = mean([r["first"][k] for r in rows])
    for level in ("any", "all"):
        eligible = [r for r in rows if r["first"]["ceiling_" + level]]
        m["coverage_relative_" + level] = mean([r["first"]["coverage_relative_" + level] for r in eligible])
    sequences = Counter(tuple(q["key"] for q in r["questions"]) for r in rows)
    m["distinct_key_sequences"] = len(sequences)
    m["distinct_text_sequences"] = len({tuple(str(q["text"]) for q in r["questions"]) for r in rows})
    m["distinct_texts"] = len({str(q["text"]) for r in rows for q in r["questions"]})
    m["most_common_sequence_share"] = max(sequences.values()) / len(rows)
    m["fit_all"] = mean([r["first"]["fit_all"] for r in rows])
    m["situational_mismatch"] = {
        k: mean([k in r["first"]["situational_mismatch"] for r in rows])
        for k in ("rain", "rain_outdoor", "peak", "repeat", "booking", "bear")
    }
    return m


def run(people=None, workers=1):
    people = personas() if people is None else people
    jobs = [(p, flow) for p in people for flow in FLOWS]
    if workers == 1:
        rows = list(map(job, jobs))
    else:
        with mp.get_context("fork").Pool(workers) as pool:
            rows = pool.map(job, jobs, chunksize=1)
    metrics = {flow: summarize([r for r in rows if r["flow"] == flow]) for flow in FLOWS}
    groups = dict(
        children=lambda p: p["youngest"] != "none",
        older=lambda p: p["has_75plus"],
        wheelchair=lambda p: p["wheelchair"],
        no_car=lambda p: not p["has_car"],
        solo=lambda p: p["party_size"] == 1,
        winter=lambda p: date.fromisoformat(p["visit_date"]).month in (12, 1, 2),
    )
    breakdown = {}
    for group, predicate in groups.items():
        selected = {p["id"] for p in people if predicate(p)}
        breakdown[group] = {
            f: summarize(rs) for f in FLOWS if (rs := [r for r in rows if r["flow"] == f and r["persona"] in selected])
        }
    return rows, dict(seed=35, n=len(people), flows=metrics, breakdown=breakdown)


def report(m, people, rows):
    lines = [
        "# 模擬利用者",
        "",
        "seed=35、天気 seed=4135、状況の態度 seed=4235。全流れで同じ天気・希望。ネットワーク・LLMなし。",
        "",
        "| 流れ | 問数 平均/中央値 | 違反 | 満足 | fit_all | 状況不一致 | 修正 | 現実的ターン | キー列種類 | 文列種類 | 文種類 | 最多列割合 |",
        "|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for flow, r in m["flows"].items():
        mismatches = ", ".join(f"{k}:{v:.1%}" for k, v in r["situational_mismatch"].items())
        lines.append(
            f"| {flow} | {r['questions_mean']:.2f}/{r['questions_median']:g} | {r['violation_rate']:.1%} | {r['satisfied']:.1%} | {r['fit_all']:.1%} | {mismatches} | {r['corrections_mean']:.2f} | {r['realistic_turns']:.2f} | {r['distinct_key_sequences']} | {r['distinct_text_sequences']} | {r['distinct_texts']} | {r['most_common_sequence_share']:.1%} |"
        )
    lines += [
        "",
        "問い別件数: " + json.dumps({f: r["asked"] for f, r in m["flows"].items()}, ensure_ascii=False),
        "",
        "## 状況別の問い",
        "",
    ]
    for label, pred in [
        ("雨の日", lambda p: p["rainy"]),
        (
            "子どもと見ごろ",
            lambda p: p["youngest"] != "none" and date.fromisoformat(p["visit_date"]).month in (5, 6, 7, 8, 9, 10),
        ),
        ("再訪", lambda p: bool(p["previous_activities"])),
    ]:
        person = next((p for p in people if pred(p)), None)
        if person:
            lines.append(f"### {label}（{person['id']}）")
            for r in rows:
                if r["persona"] == person["id"]:
                    lines.append(f"- {r['flow']}: " + " → ".join(str(q["text"]) for q in r["questions"]))
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--n", type=int, default=240)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    if args.n < 1 or args.workers < 1 or Path(args.run_name).name != args.run_name:
        ap.error("positive n/workers and a single-component run-name required")
    people = personas(args.n)
    start = time.monotonic()
    rows, metrics = run(people, args.workers)
    metrics["seconds"] = round(time.monotonic() - start, 2)
    out = OUT / args.run_name
    out.mkdir(parents=True, exist_ok=True)
    for name, items in [("personas", people), ("runs", rows)]:
        (out / f"{name}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in items)
        )
    (out / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n")
    (out / "report.md").write_text(report(metrics, people, rows))
    print(report(metrics, people, []).split("## Groups")[0], flush=True)
    print(out)


if __name__ == "__main__":
    main()
