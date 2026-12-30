"""Small real-engine regression for the seeded offline intake evaluator."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval" / "stage2"))
import sim_intake as si


def test_seeded_intake_deterministic():
    people = si.personas(6)
    assert people == si.personas(6)
    rows, metrics = si.run(people)
    parallel_rows, parallel_metrics = si.run(people, workers=2)
    assert metrics == parallel_metrics
    assert rows == parallel_rows
    assert len(rows) == 6 * len(si.FLOWS)
    assert all(r["first_status"] in ("ok", "no_plan") for r in rows)
    for r in rows:
        assert r["questions"][0]["key"] == ("values" if r["flow"].startswith("B") else "visit_date")
        mismatch = r["premise_mismatch"]
        assert set(mismatch["wrong"]) == set(mismatch["shown"]) | set(mismatch["silent"])
        assert not set(mismatch["shown"]) & set(mismatch["silent"])
        assert r["realistic_turns"] == (r["question_count"] + bool(mismatch["wrong"]) + len(r["realistic_corrections"]))
        assert (r["assumption_fix"] is not None) == bool(mismatch["wrong"])
    for p in people:
        by_flow = {r["flow"]: r for r in rows if r["persona"] == p["id"]}
        assert not any(q["key"] == "start_time" for q in by_flow["C"]["questions"])
        assert {"stay", "origin"} <= {q["key"] for q in by_flow["B40"]["questions"]}
        assert {"stay", "origin"} <= {q["key"] for q in by_flow["B41"]["questions"]}
        assert all(q["key"] != "start_past" for r in by_flow.values() for q in r["questions"])
        assert by_flow["C"]["question_count"] <= by_flow["A"]["question_count"]


def test_mismatch_counts_usable_defaults_and_batch_fix():
    from types import SimpleNamespace

    person = si.personas(1)[0]
    person.update(
        start_time=480,
        end_time=None,
        party_size=3,
        youngest="none",
        has_car=False,
        has_75plus=True,
        wheelchair=True,
        effort="hard",
    )
    state = si.PlanState(asked=["voi", "premise:party_count", "premise:has_car", "premise:effort"])
    state.conditions.visit_date.value = si.date.fromisoformat(person["visit_date"])
    p = SimpleNamespace(plan_state=state)
    mismatch = si.premise_mismatch(p, person, [], si.now_for(state.conditions.visit_date.value))
    assert set(mismatch["shown"]) == {"party_size", "has_car", "effort"}
    assert set(mismatch["silent"]) == {"has_75plus", "wheelchair", "start_time"}
    # 08:00の希望と既定の09:00は別の時間窓。
    assert "start_time" in mismatch["wrong"]
    row = si.job((person, "C"))
    fixed_keys = {i["key"] for i in row["assumption_fix"]["action"]["items"]}
    assert fixed_keys == set(row["premise_mismatch"]["wrong"])
    assert not row["assumption_fix"]["fit"]["blocked"]
    assert row["assumption_fix"]["fit"]["violations"] == len(row["assumption_fix"]["fit"]["travel_outside"]) + int(
        "booking" in row["assumption_fix"]["fit"]["situational_mismatch"]
    )


def test_stay_chips_custom_and_today():
    from app.usecases.planning.apply.stay import stay_question

    person = si.personas(1)[0]
    state = si.true_state(si.PlanState(), person)
    now = si.now_for(si.date.fromisoformat(person["visit_date"]))
    ctx = si.PlanContext.build(si.D, state, now, None)
    from types import SimpleNamespace

    # 札を出す時点の状態は、答え（出発時刻）をまだ持たない
    card_state = state.model_copy(deep=True)
    card_state.conditions.start_time = type(card_state.conditions.start_time)()
    card_state.conditions.end_time = type(card_state.conditions.end_time)()
    payload = SimpleNamespace(question=stay_question(card_state, ctx), plan_state=card_state)
    person.update(start_time=780, end_time=None)
    assert si.stay_answer(payload, person, now).chip_id == "stay:pm"
    person.update(start_time=600, end_time=900)
    assert si.stay_answer(payload, person, now).chip_id == "stay:custom"
    picker = SimpleNamespace(question=None, status="need_time")
    assert [(i.key, i.value) for i in si.answer(picker, person, "B40").items] == [
        ("start_time", 600),
        ("end_time", 900),
    ]
    now = now.replace(day=state.conditions.visit_date.value.day, hour=10, minute=0)
    state.conditions.visit_date.value = now.date()
    ctx = si.PlanContext.build(si.D, state, now, None)
    payload.question = stay_question(state, ctx)
    person.update(start_time=600, end_time=780)
    assert si.stay_answer(payload, person, now).chip_id == "stay:180"


def test_true_origin_travel_counts_even_without_payload_rows():
    from types import SimpleNamespace

    person = si.personas(1)[0]
    person.update(start_time=540, end_time=960)
    state = si.true_state(si.PlanState(), person)
    payload = si.plan(state, si.now_for(state.conditions.visit_date.value), None, data=si.D)
    assert payload.status == "ok"
    # A plan starting at the preferred departure leaves no time to reach a remote first activity.
    slots = [s.model_copy(deep=True) for s in payload.slots]
    first = next(s for s in slots if s.activity_id)
    first.start = "09:00"
    site = si.D.site_of(si.D.activities[first.activity_id])
    person["origin"] = f"here:{site.lat + 0.2:.2f},{site.lon:.2f}"
    probe = SimpleNamespace(plan_state=state, slots=slots, status="ok", departure=None, return_leg=None)
    assert "departure" in si.fit(probe, person)["travel_outside"]


def test_first_long_window_spare_metric():
    person = si.personas(1)[0]
    person.update(start_time=540, end_time=None)
    row = si.job((person, "B40"))
    metric = si.summarize([row])["spare_at_return"]
    spare = row["first"]["spare_minutes"]
    assert metric == dict(
        n=1,
        min=spare,
        p25=spare,
        median=spare,
        p75=spare,
        max=spare,
        share_ge90=int(spare >= 90),
        offers=int(row["first"]["addon_offered"]),
    )
    person["end_time"] = 900
    assert si.job((person, "B40"))["first"]["spare_minutes"] is None
