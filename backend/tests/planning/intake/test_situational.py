"""候補の根拠、状態遷移、成立条件を純粋なエンジンで確かめる。"""

import re
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases.planning.apply import preferences
from app.usecases.planning.core import verify
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run import engine
from app.usecases.planning.write import situational as sq
from app.usecases.planning.write import voi
from app.usecases.planning.write.intake_cards import premise_line
from app.usecases.records.state_merge import merge_state, split_state
from tests.support.planning_fakes import fair, rain, state

D = get_planning_data()
NOW = datetime(2026, 1, 1, 8, tzinfo=JST)
DAY = date(2026, 10, 28)
JA = re.compile(r"[ぁ-ヺ一-龯]")


def initial(day=DAY, **conditions):
    st = state(day, start_time=540, party_size=2, youngest="none", **conditions)
    st.intake = True
    st.asked = ["voi", "agentq", "values", "experience", "origin", "party"]
    return st


def context(st, weather=None):
    return PlanContext.build(D, st, NOW, weather or fair(st.conditions.visit_date.value))


def offered(st, weather=None, lang="ja"):
    return sq.build_candidates(st, context(st, weather), lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("day", [date(2026, 7, 1), DAY, date(2026, 1, 15)])
@pytest.mark.parametrize("rainy", [False, True])
def test_real_candidates_grounded_pure_and_bounded(monkeypatch, lang, day, rainy):
    st = initial(day)
    before = st.model_copy(deep=True)
    calls = []
    original = verify.assemble_day

    def counted(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(verify, "assemble_day", counted)
    candidates = offered(st, rain(day) if rainy else fair(day), lang)
    assert st == before
    assert len(calls) <= 8
    for c in candidates:
        assert all(f in c.text for f in c.facts), (c.id, c.facts, c.text)
        assert c.options[-1].skip
        assert all(o.answer for o in c.options)
        if lang == "en":
            assert not JA.search(c.text + c.why + c.topic + c.effect)
            assert all(not JA.search(o.answer + o.label) for o in c.options)
        if c.key == "rain":
            assert rainy


def test_voi_same_plan_and_words_answers(monkeypatch):
    st = initial(has_car=True, effort="normal")
    monkeypatch.setattr(voi, "material", lambda *args: None)
    assert offered(st, rain(DAY)) == []
    assert sq.next_question(st, context(st, rain(DAY))) is None
    assert "premise:has_car" not in st.asked
    assert "premise:effort" not in st.asked


def test_same_plan_premises(monkeypatch):
    st = initial()
    monkeypatch.setattr(voi, "material", lambda *args: None)
    assert sq.next_question(st, context(st)) is None
    assert {"skip:has_car:same_plan", "skip:effort:same_plan", "premise:has_car", "premise:effort"} <= set(st.asked)


def test_feasibility_budget_switch_and_stop(monkeypatch):
    st = initial()
    monkeypatch.setattr(voi, "material", lambda *args: "changed")
    monkeypatch.setattr(sq, "PREF_MIN_CHANGED", 0)
    monkeypatch.setattr(sq, "BEAR_MIN_CHANGED", 0)
    q, candidates = sq.next_question(st, context(st, rain(DAY)))
    assert q.candidate_id == "rain"
    assert len(candidates) >= 2
    p = PlanPayload(status="need_question", plan_state=st, question=q, question_candidates=candidates)
    p.question.lead = "承知しました。"
    assert sq.apply_choice(p, "peak")
    assert p.question.text.startswith("承知しました。")
    assert "q:rain" not in st.asked and "qpref:rain" not in st.asked
    assert "q:peak" in st.asked and "qpref:peak" in st.asked
    assert not sq.apply_choice(p, "missing")
    assert sq.next_question(st, context(st)) is None
    assert "skip:effort:budget" in st.asked
    # 任意の問いを止めても、予約の成立確認は残る。
    booked = next(a for a in D.activities.values() if (a.raw.get("booking") or {}).get("required"))
    st = initial(date(2026, 7, 1))
    st.focus = booked.id
    sq.stop_asking(st)
    q, candidates = sq.next_question(st, context(st))
    assert q.key == "booking"
    assert all(c.kind == "feasibility" for c in candidates)
    assert sq.next_question(st, context(st)) is None


def test_booking_drop_skip_and_topics():
    booked = next(a for a in D.activities.values() if (a.raw.get("booking") or {}).get("required"))
    st = initial(date(2026, 7, 1))
    st.focus = booked.id
    q, candidates = sq.next_question(st, context(st))
    assert q.key == "booking"
    assert sq.answered_topics(st) == []
    p = engine.plan(st, NOW, fair(st.conditions.visit_date.value), q.options[1].action, D)
    assert p.plan_state.focus is None
    assert any(d.id == booked.id and d.reason == "booking" for d in p.plan_state.dismissed)
    assert sq.answered_topics(p.plan_state)
    skipped = engine.plan(st, NOW, fair(st.conditions.visit_date.value), q.options[-1].action, D)
    assert not sq.answered_topics(skipped.plan_state)
    assert not any(c.key == "booking" for c in skipped.question_candidates)


@pytest.mark.parametrize(
    "key,value,learned",
    [
        ("weather_mode", "fair", "rain_outdoor"),
        ("peak_first", True, "peak_first"),
        ("avoid_previous", True, "avoid_previous"),
    ],
)
def test_learned_round_trip(key, value, learned):
    st = initial()
    p = engine.plan(st, NOW, rain(DAY), PlanAction(kind="set_condition", key=key, value=value), D)
    prefs, conv = split_state(p.plan_state)
    assert prefs["learned"][learned] is True
    assert "learned" not in conv
    assert merge_state(conv, prefs) == p.plan_state


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_learned_confirmation(monkeypatch, lang):
    st = initial()
    st.learned = {"rain_outdoor": True, "peak_first": False}
    monkeypatch.setattr(voi, "material", lambda *args: "changed")
    monkeypatch.setattr(sq, "PREF_MIN_CHANGED", 0)
    monkeypatch.setattr(sq, "BEAR_MIN_CHANGED", 0)
    cs = offered(st, rain(DAY), lang)
    for key in ("rain", "peak"):
        c = next(c for c in cs if c.key == key)
        assert ("Last time" if lang == "en" else "前回") in c.text
        assert all(f in c.text for f in c.facts)
        if lang == "en":
            assert not JA.search(c.text)


def test_walk_normal_preserves_age_and_accessibility():
    from app.usecases.planning.core.assemble import Evaluator, mode_for

    st = initial()
    st.conditions.youngest.value = "preschool"
    st.conditions.wheelchair.value = True
    st.conditions.wheelchair.status = "confirmed"
    preferences.apply_weakest_member(st)
    easy = context(st)
    normal = st.model_copy(deep=True)
    normal.conditions.effort.value = "normal"
    normal.conditions.effort.status = "confirmed"
    normal = context(normal)
    checks = []
    for a in D.activities.values():
        first = Evaluator(easy).all(mode_for(easy, D.site_of(a).area))[a.id]
        second = Evaluator(normal).all(mode_for(normal, D.site_of(a).area))[a.id]
        if first.block and any(x in first.block.rule.id for x in ("AGE", "ACCESS", "CHILD", "WHEEL")):
            checks.append(a.id)
            assert second.block and second.block.rule.id == first.block.rule.id
    assert checks


@pytest.mark.parametrize("day", [DAY, date(2026, 7, 1)])
def test_without_agentq_legacy_path(monkeypatch, day):
    st = initial(day)
    st.asked.remove("agentq")

    def forbidden(*args, **kwargs):
        pytest.fail("旧経路で候補生成を呼んだ")

    monkeypatch.setattr(sq, "next_question", forbidden)
    p = engine.plan(st, NOW, fair(day), data=D)
    assert p == engine.plan(st, NOW, fair(day), data=D)
    assert p.question_candidates == []


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("key", ["booking", "bear", "rain", "peak", "walk", "effort", "has_car", "interest", "repeat"])
def test_catalog_context_and_facts(monkeypatch, lang, key):
    st = initial(date(2026, 7, 1))
    monkeypatch.setattr(voi, "material", lambda *args: "changed")
    monkeypatch.setattr(sq, "PREF_MIN_CHANGED", 0)
    monkeypatch.setattr(sq, "BEAR_MIN_CHANGED", 0)
    weather = fair(st.conditions.visit_date.value)
    if key == "booking":
        st.focus = next(a.id for a in D.activities.values() if (a.raw.get("booking") or {}).get("required"))
    if key == "bear":
        from app.usecases.planning.core.gates import bear_notices

        ctx = context(st)
        st.focus = next(
            a.id
            for a in D.activities.values()
            if not bear_notices(a, ctx, a.indoor_outdoor != "indoor")[0]
            and bear_notices(a, ctx, a.indoor_outdoor != "indoor")[1]
        )
    if key == "rain":
        weather = rain(st.conditions.visit_date.value)
    if key == "walk":
        st.conditions.youngest.value = "preschool"
        preferences.apply_weakest_member(st)
    if key == "interest":
        st.asked.remove("experience")
    if key == "repeat":
        _, res = verify.assemble_day(st, NOW, weather, D)
        st.previous_activities = [it.act.id for it in res.plan.items if it.act]
    candidates = offered(st, weather, lang)
    candidate = next(c for c in candidates if c.key == key)
    # ボタンに出る発話を文で送っても同じ操作になる。
    if key not in sq.LEGACY:
        from app.schemas.plan import Question
        from app.usecases.planning.run.pending_answers import pending_intake_action

        shown = PlanPayload(
            status="need_question",
            plan_state=st,
            question=Question(key=key, text=candidate.text, options=candidate.options),
            question_candidates=[candidate],
        )
        for option in candidate.options:
            for suffix in ("", "。", ".", "！"):
                for prefix in ("", " \n！", "　"):
                    assert (
                        pending_intake_action(shown, prefix + option.answer + suffix, lang, NOW.date()) == option.action
                    )
    assert all(f in candidate.text for f in candidate.facts)
    assert len(re.findall(r"[。？]|[.?](?:\s|$)", candidate.text)) <= 2
    if lang == "en":
        assert not JA.search(candidate.text + candidate.why + candidate.topic)
    st.asked.append("q:" + candidate.id)
    assert not any(c.id == candidate.id for c in offered(st, weather, lang))


def test_preference_threshold_does_not_weaken_feasibility(monkeypatch):
    st = initial(date(2026, 7, 1))
    monkeypatch.setattr(sq, "PREF_MIN_CHANGED", 100)
    q, candidates = sq.next_question(st, context(st))
    assert q.key == "effort"
    assert all(c.kind == "feasibility" for c in candidates)


def test_scoring_preferences_are_soft():
    from app.usecases.planning.core.scoring import base_score, penalty

    st = initial()
    ctx = context(st)
    act = next(a for a in D.activities.values() if a.season_tags)
    original = base_score(act, ctx)
    factor = penalty(act, ctx, [], False)
    st.peak_first = True
    st.avoid_previous = True
    st.previous_activities = [act.id]
    changed = context(st)
    assert base_score(act, changed)["season"] == 3 * original["season"]
    assert penalty(act, changed, [], False) == pytest.approx(0.3 * factor)


def test_rain_fair_keeps_weather_and_volcano_gates():
    from app.usecases.planning.core.assemble import Evaluator, mode_for
    from tests.support.planning_fakes import volcano, warning_all

    st = initial(date(2026, 7, 1))
    st.weather_mode = "fair"
    st.conditions.effort.value = "hard"
    st.conditions.effort.status = "confirmed"
    for weather in (warning_all(st.conditions.visit_date.value), volcano(st.conditions.visit_date.value)):
        ctx = PlanContext.build(D, st, NOW.replace(month=7, day=1), weather)
        blocked = [Evaluator(ctx).all(mode_for(ctx, D.site_of(a).area))[a.id].block for a in D.activities.values()]
        assert any(h and ("WX" in h.rule.id or "VOL" in h.rule.id) for h in blocked)


def activity_ids(result):
    return [it.act.id for it in result.plan.items if it.act] if result.plan else []


def test_explicit_fair_removes_only_rain_preference_penalty():
    from app.usecases.planning.core.scoring import penalty

    st = initial()
    wet = rain(DAY)
    act = next(a for a in D.activities.values() if a.weather >= 3)
    auto = context(st, wet)
    st.weather_mode = "fair"
    outside = context(st, wet)
    dry = context(st, fair(DAY))
    assert penalty(act, auto, [], False) == 0.5 * penalty(act, outside, [], False)
    assert penalty(act, outside, [], False) == penalty(act, dry, [], False)
    st.weather_mode = "rain"
    indoors = context(st, wet)
    assert penalty(act, indoors, [], True) == 0.5 * penalty(act, dry, [], False)


def test_rain_candidate_answers_change_real_plan():
    st = initial()
    wet = rain(DAY)
    candidate = next(c for c in offered(st, wet) if c.key == "rain")
    results = [engine.plan(st, NOW, wet, o.action, D) for o in candidate.options[:2]]
    assembled = [verify.assemble_day(p.plan_state, NOW, wet, D)[1] for p in results]
    assert activity_ids(assembled[0]) != activity_ids(assembled[1])
    assert [p.plan_state.weather_mode for p in results] == ["rain", "fair"]


def test_peak_prefers_usable_season_over_value_cover_and_falls_back(monkeypatch):
    from app.usecases.planning.core import assemble

    day = date(2026, 11, 5)
    st = initial(day)
    st.conditions.youngest.value = "preschool"
    preferences.apply_weakest_member(st)
    wet = rain(day)
    ctx, base = verify.assemble_day(st, NOW, wet, D)
    assert not any(assemble.in_peak(it.act, ctx) for it in base.plan.items if it.act)
    candidate = next(c for c in offered(st, wet) if c.key == "peak")
    accepted = engine.plan(st, NOW, wet, candidate.options[0].action, D).plan_state
    ctx, peak = verify.assemble_day(accepted, NOW, wet, D)
    assert any(assemble.in_peak(it.act, ctx) for it in peak.plan.items if it.act)
    assert activity_ids(peak) != activity_ids(base)
    st.peak_first = False
    assert verify.assemble_day(st, NOW, wet, D)[1] == base
    # 見ごろ入りが最終検証で成立しない場合も、通常のプランに戻る。
    original_verify = engine.verify_plan
    rejected = []

    def reject_peak(plan, ctx):
        if any(assemble.in_peak(it.act, ctx) for it in plan.items if it.act):
            rejected.append(plan)
            return ["見ごろ入りは成立しない"]
        return original_verify(plan, ctx)

    monkeypatch.setattr(engine, "verify_plan", reject_peak)
    monkeypatch.setattr(verify, "verify_plan", reject_peak)  # assemble_dayが使う側
    fallback = verify.assemble_day(accepted, NOW, wet, D)[1]
    assert rejected
    assert fallback.plan
    assert activity_ids(fallback) == activity_ids(base)


@pytest.mark.parametrize("member", ["preschool", "75plus"])
def test_walk_answer_normal_sticks_and_changes_plan(member):
    st = initial(date(2026, 7, 1))
    if member == "preschool":
        st.conditions.youngest.value = "preschool"
    else:
        st.conditions.has_75plus.value = True
    preferences.apply_weakest_member(st)
    assert (st.conditions.effort.value, st.conditions.effort.status) == ("easy", "inferred")
    weather = fair(st.conditions.visit_date.value)
    candidate = next(c for c in offered(st, weather) if c.key == "walk")
    answered = engine.plan(st, NOW, weather, candidate.options[1].action, D).plan_state
    preferences.apply_weakest_member(answered, st)
    assert (answered.conditions.effort.value, answered.conditions.effort.status) == ("normal", "confirmed")
    assert preferences.has_weak_member(answered)
    assert activity_ids(verify.assemble_day(st, NOW, weather, D)[1]) != activity_ids(
        verify.assemble_day(answered, NOW, weather, D)[1]
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_answer_to_situational_question_gets_its_own_ack(lang):
    """予約の問いに答えたあとの次の問い（雨など）が「では、そのまま進めます」で始まらない。"""
    booked = next(a for a in D.activities.values() if (a.raw.get("booking") or {}).get("required"))
    st = initial(DAY)
    st.focus = booked.id
    q, _ = sq.next_question(st, context(st, rain(DAY)), lang)
    assert q.key == "booking"
    p = engine.plan(st, NOW, rain(DAY), q.options[0].action, D, lang=lang)
    assert p.status == "need_question" and p.question.key == "rain"
    text = p.question.text
    assert not text.startswith(("では、そのまま", "OK, ")), text
    assert text.startswith("予約して行くんですね" if lang == "ja" else "Got it, you'll book it"), text


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "予約なしで行ける体験にしてください。"),
        ("ja", "予約しないで行きたい"),
        ("en", "without booking"),
        ("en", "no booking"),
    ],
)
def test_booking_negative_precedes_booking_word(monkeypatch, lang, text):
    from app.schemas.plan import Question
    from app.usecases.planning.run.pending_answers import pending_intake_action

    st = initial(date(2026, 7, 1))
    st.focus = next(a.id for a in D.activities.values() if (a.raw.get("booking") or {}).get("required"))
    monkeypatch.setattr(voi, "material", lambda *args: "changed")
    candidate = next(c for c in offered(st, fair(st.conditions.visit_date.value), lang) if c.key == "booking")
    shown = PlanPayload(
        status="need_question",
        plan_state=st,
        question=Question(key="booking", text=candidate.text, options=candidate.options),
    )
    action = pending_intake_action(shown, text, lang, NOW.date())
    assert action == candidate.options[1].action
