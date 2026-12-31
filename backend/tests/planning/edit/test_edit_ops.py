"""純粋な編集、返答、文脈の回帰試験。"""

import re
from time import perf_counter

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp, ops_from_text
from app.usecases.planning.run.plan_edit import plan_context_block, run_plan_edit
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import plan_answer_text, strip_change_log
from tests.planning.edit.test_planning_edit_engine import DAY, NOW, D, run, setup
from tests.support.planning_fakes import fair


def turn(shown=None, text="", lang="ja", previous=""):
    return PlanTurn(
        plan_payload=shown or run(setup(540)),
        user_text=text,
        lang=lang,
        now=NOW,
        weather=fair(DAY, now=NOW),
        prev_assistant=previous,
    )


@pytest.mark.parametrize(
    "text,op",
    [
        ("減らしてください", "fewer"),
        ("少なくして", "fewer"),
        ("fewer", "fewer"),
        ("cut a bit", "fewer"),
        ("もっといっぱい行きたいです", "more"),
        ("もっとたくさん回りたい", "more"),
        ("more places", "more"),
        ("帰りが遅くなってもいい", "extend_evening"),
        ("late is fine", "extend_evening"),
        ("昼食の場所も考えて", "set_lunch"),
        ("お昼はどこで食べる？", "set_lunch"),
        ("lunch spot please", "set_lunch"),
        ("もっと遅くに出発したい。11時とか", "set_start"),
        ("leave around 11", "set_start"),
        ("19時まで延ばして", "set_end"),
        ("back by 7 pm", "set_end"),
        ("あぽん西浜を外して", "remove"),
        ("remove Apon Nishihama", "remove"),
        ("丸池様も入れて", "add"),
        ("add Maruike Pond", "add"),
        ("あぽん西浜を午前に移して", "move"),
        ("move Apon Nishihama to morning", "move"),
        ("あぽん西浜を丸池様に替えて", "replace"),
        ("replace Apon Nishihama with Maruike Pond", "replace"),
        ("あぽん西浜は残してほかを変えて", "keep_only"),
        ("keep Apon Nishihama and change the rest", "keep_only"),
    ],
)
def test_fallback(text, op):
    assert op in [x.op for x in ops_from_text(text, turn(text=text))]


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "op,kwargs",
    [
        ("add", {"target": "ACT-0214"}),
        ("remove", {"target": "1"}),
        ("replace", {"target": "1", "with": "ACT-0214"}),
        ("move", {"target": "1", "when": "afternoon"}),
        ("set_start", {"time": "11時"}),
        ("set_end", {"time": "19:00"}),
        ("extend_evening", {}),
        ("more", {"count": 2}),
        ("fewer", {}),
        ("set_lunch", {}),
        ("keep_only", {"target": "1"}),
    ],
)
def test_explicit_ops_are_recorded_and_short(lang, op, kwargs):
    t = turn(lang=lang)
    saved = t.plan_payload.model_dump()
    p = run_plan_edit([PlanEditOp(op=op, **kwargs)], t)
    assert t.plan_payload.model_dump() == saved
    assert p.edit_result and p.plan_state.edits
    if op == "extend_evening":
        # 延長だけでは足さず、余裕は［足す］で示す。
        assert set(activities(p)) == set(activities(t.plan_payload))
        assert p.addon_offer
    elif op not in ("set_start", "set_end"):
        assert p.addon_offer is None
    assert len([x for x in re.split(r"。|\.\s|\.$", p.change_note) if x.strip()]) <= (
        6 if op in ("set_start", "set_end") else 3
    )
    assert plan_answer_text(p, lang=lang) == p.change_note
    assert "\n1 " not in p.change_note
    if lang == "en":
        assert not re.search(r"[ぁ-んァ-ヶ一-龥]", p.change_note)


def test_fewer_preserves_remaining_area_and_lunch():
    t = turn()
    before = t.plan_payload
    old = activities(before)
    assert len(old) > 1
    p = run_plan_edit([PlanEditOp(op="fewer")], t)
    assert len(activities(p)) == len(old) - 1
    assert set(activities(p)) < set(old)
    assert p.area == before.area
    before_lunch = next((s.lunch for s in before.slots if s.lunch and s.lunch.spot_id), None)
    if before_lunch:
        assert any(s.lunch and s.lunch.spot_id == before_lunch.spot_id for s in p.slots)
        assert before_lunch.name in p.change_note and "まま" in p.change_note
    removed = set(old) - set(activities(p))
    assert any(D.activities[a].name("ja") in p.change_note or "外し" in p.change_note for a in removed)


def test_more_consent_and_offer():
    shown = run(setup())
    no = run_plan_edit([PlanEditOp(op="more")], turn(shown))
    assert no.question and any(o.label == "延ばす" for o in no.question.options)
    yes = run_plan_edit([PlanEditOp(op="more"), PlanEditOp(op="extend_evening")], turn(shown))
    assert len(activities(yes)) > len(activities(shown))
    evening = [s for s in yes.slots if s.activity_id and s.after_sunset]
    assert evening and all(D.activities[s.activity_id].indoor_outdoor == "indoor" for s in evening)
    assert "日の入り後" in yes.change_note and "屋内" in yes.change_note


def test_repeat_has_different_reply_and_options():
    shown = run(setup())
    first = run_plan_edit([PlanEditOp(op="more")], turn(shown))
    second = run_plan_edit([PlanEditOp(op="more")], turn(first, previous=first.change_note))
    assert second.change_note != first.change_note
    assert second.question and second.question.options


@pytest.mark.asyncio
async def test_entrypoints_match():
    t = turn(text="減らしてください")
    a = run_plan_edit(ops_from_text(t.user_text, t), t)
    b = await run_plan_day(PlanDayArgs(), turn(t.plan_payload, text=t.user_text))
    assert a.slots == b.slots and a.change_note == b.change_note


def test_punctuation_regression():
    text = "出発を11:00にしました（プランは変わりませんでした）。10月31日（土）に組みました。"
    cleaned = strip_change_log(text)
    assert "しました。" in cleaned
    assert "しました10月31日" not in cleaned


@pytest.mark.parametrize("lang,cap", [("ja", 700), ("en", 1400)])
def test_context_cap_and_timing(lang, cap):
    t = turn(lang=lang)
    start = perf_counter()
    block = plan_context_block(t.plan_payload, t.current_state(), D, now=NOW, weather=t.weather, lang=lang)
    elapsed = (perf_counter() - start) * 1000
    print(f"context {lang}: {elapsed:.2f} ms, {len(block)} chars")
    assert elapsed < 150
    assert len(block) <= cap
    assert "1 " in block
    if lang == "en":
        assert not re.search(r"[ぁ-んァ-ヶ一-龥]", block)


def test_combined_fallback_and_pinned_reduction():
    t = turn(text="あぽん西浜を外して、滝を2つ追加して")
    ops = ops_from_text(t.user_text, t)
    assert ops[0].op == "remove"
    assert any(o.op in ("add", "more") and o.kind for o in ops)
    shown = t.plan_payload
    first = next(iter(activities(shown)))
    shown.plan_state.pinned["morning"] = first
    p = run_plan_edit([PlanEditOp(op="fewer")], t)
    assert first in activities(p)
    assert len(activities(p)) == len(activities(shown)) - 1


def test_lunch_search_and_alternative_replay():
    from app.usecases.planning.core.turn_args import EditSpec
    from app.usecases.planning.run.plan_edit import run_edit

    t = turn()
    for s in t.plan_payload.slots:
        if s.lunch:
            s.lunch.spot_id = None
            s.lunch.name = None
    p = run_plan_edit([PlanEditOp(op="set_lunch")], t)
    assert any(s.lunch and s.lunch.spot_id for s in p.slots)
    assert "お昼を" in p.change_note
    assert p.question
    current = next(s.lunch.spot_id for s in p.slots if s.lunch and s.lunch.spot_id)
    specs = [EditSpec.loads(o.action.value) for o in p.question.options]
    assert all(len(spec.dumps()) <= 200 for spec in specs)
    alternative = next(spec for spec in specs if spec.target != current)
    replay = run_edit(alternative, p.plan_state, p, NOW, t.weather, D)
    assert replay.payload.question
    # いまのお昼と同じ場所の案を押しても、組み直さず「もうその予定です」と言う
    same = run_edit(next(spec for spec in specs if spec.target == current), p.plan_state, p, NOW, t.weather, D)
    assert "もう" in same.payload.change_note and not same.payload.question


def test_no_lunch_and_repeat(monkeypatch):
    from dataclasses import replace

    import app.catalog.activity_store as store

    data = replace(D, lunch_spots={})
    monkeypatch.setattr(store, "get_planning_data", lambda *args: data)
    t = turn()
    for s in t.plan_payload.slots:
        if s.lunch:
            s.lunch.spot_id = None
            s.lunch.name = None
    p = run_plan_edit([PlanEditOp(op="set_lunch")], t)
    assert p.change_note.count("お昼の場所がない") == 1
    assert any("お弁当" in o.label for o in p.question.options)
    second = run_plan_edit([PlanEditOp(op="set_lunch")], turn(p, previous=p.change_note))
    assert p.change_note != second.change_note
    assert second.question


def test_lunch_sentence_deduplication():
    from app.usecases.i18n import t as tr

    t = turn()
    p = t.plan_payload
    p.notes.extend(["この近くに体験と結びついたお昼の場所は見つかりませんでした。"] * 2)
    answer = plan_answer_text(p, data=D)
    assert answer.count("この近くに体験と結びついたお昼の場所は見つかりませんでした") == 1


def test_researcher_rainy_saturday_keeps_shrine_horse_and_farm_lunch():
    from datetime import date

    from app.schemas.plan import Origin
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    day = date(2026, 10, 31)
    st = state(day, start_time=540)
    st.weather_mode = "fair"
    st.pinned = {"morning": "ACT-0802"}
    st.day.include = dict.fromkeys(("ACT-0802", "ACT-0703", "ACT-1002"), "any")
    st.day.edit_area = D.site_of(D.activities["ACT-0802"]).area
    st.day.lunch_spot = "LUNCH-0002"
    st.day.pace = "full"
    site = D.sites[D.activities["ACT-0802"].first_site]
    st.origin = Origin(kind="here", label="現在地", lat=site.lat, lon=site.lon)
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, data=D)
    assert shown.status == "ok" and len(activities(shown)) == 3
    # 最初に本人が選んだのは森子。ほかの二件はエンジンの提案。
    shown.plan_state.day.include = {"ACT-0802": "any"}
    t = PlanTurn(plan_payload=shown, user_text="行く場所をちょっと減らしてください", now=NOW, weather=weather)
    p = run_plan_edit(ops_from_text(t.user_text, t), t)
    assert set(activities(p)) == {"ACT-0802", "ACT-0703"}
    assert p.area == shown.area
    assert any(s.lunch and s.lunch.spot_id == "LUNCH-0002" for s in p.slots)
    assert "土田牧場のまま" in p.change_note and "眺海の湯" in p.change_note
    assert p.addon_offer is None


def test_no_usable_ops_do_not_rebuild_or_change_the_plan():
    t = turn(text="こんにちは")
    before = t.plan_payload
    p = run_plan_edit([], t)
    assert p.slots == before.slots
    assert p.plan_state.conditions == before.plan_state.conditions
    assert (
        not p.edit_result["changed"] and not p.question and "どこを変えたいですか" in p.change_note
    )  # 無関係な体験を外す案は出さず、どこを変えたいかを聞く


def test_repeated_reduction_does_not_pin_automatically_retained_stops():
    t = turn()
    first = run_plan_edit([PlanEditOp(op="fewer")], t)
    second = run_plan_edit([PlanEditOp(op="fewer")], turn(first))
    assert len(activities(second)) == len(activities(first)) - 1


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_real_placeholder_and_lunch_note_are_emitted_once(lang):
    from app.usecases.i18n import t as tr

    p = turn(lang=lang).plan_payload
    row = next(s for s in p.slots if s.lunch)
    row.lunch.spot_id = None
    row.lunch.name = None
    row.kind = "lunch_placeholder"
    p.notes = [tr("lunch.none_near", lang)]
    answer = plan_answer_text(p, data=D, lang=lang)
    assert tr("lunch.none_near", lang) not in answer
    assert answer.count("見つかりませんでした" if lang == "ja" else "was found") == 1


def test_combined_remove_and_add_validate_against_retained_stops():
    t = turn()
    p = run_plan_edit([PlanEditOp(op="remove", target="ACT-0905"), PlanEditOp(op="add", target="ACT-0809")], t)
    assert "ACT-0905" not in activities(p)
    assert "ACT-0809" in activities(p)
    assert "add" in p.edit_result["applied"]
    assert p.edit_result["status"] == "applied"


@pytest.mark.parametrize(
    "text",
    [
        "Could you cut the number of places a bit?",
        "cut down the number of stops",
        "fewer places",
        "fewer stops",
        "cut back",
        "a bit less",
        "drop one",
        "trim the plan",
        "make it lighter",
        "make it less packed",
        "too many places",
        "scale back",
        "減らして",
        "少なくして",
        "絞って",
        "多すぎる",
        "ゆとりを持たせて",
        "詰め込みすぎ",
    ],
)
def test_count_reduction_readers_and_entry(text):
    t = turn(text=text, lang="en" if text.isascii() else "ja")
    assert ops_from_text(text, t)[0].op == "fewer"
    p = run_plan_edit([], t)
    assert len(activities(p)) == len(activities(t.plan_payload)) - 1
    lunch = [s.lunch.spot_id for s in t.plan_payload.slots if s.lunch]
    assert [s.lunch.spot_id for s in p.slots if s.lunch] == lunch


@pytest.mark.parametrize(
    "text",
    [
        "more places",
        "more stops",
        "more destinations",
        "add more destinations",
        "add more places",
        "add more stops",
        "squeeze in more",
        "see more places",
        "visit more",
        "もっといっぱい",
        "もっとたくさん",
        "もっと色々",
        "行き先を増やして",
        "回りたい",
    ],
)
def test_count_increase_readers(text):
    assert any(o.op == "more" for o in ops_from_text(text, turn(text=text)))


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "Getting back late is okay, so please add more destinations."),
        ("ja", "帰りが遅くなってもいいので、行き先を増やして"),
    ],
)
@pytest.mark.asyncio
async def test_more_with_consent_repeated_preserves_plan(lang, text):
    shown = run(setup(), lang=lang)
    p = run_plan_edit([], turn(shown, text, lang))
    assert p.status == "ok"
    assert len(activities(p)) > len(activities(shown))
    q = await run_plan_day(PlanDayArgs(), turn(p, text, lang, p.change_note))
    r = await run_plan_day(PlanDayArgs(), turn(q, text, lang, q.change_note))
    assert q.status == r.status == "ok"
    assert q.slots == r.slots
    assert q.change_note != r.change_note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_change_description_period_and_order(lang):
    from app.usecases.planning.core.plan_view import describe_change

    before = run(setup(540), lang=lang)
    after = before.model_copy(deep=True)
    for s in after.slots:
        if s.activity_id:
            s.start = "10:59" if s.slot == "morning" else "15:59"
    # 同じ時間帯で時刻がずれるだけなら移動として説明しない。
    note = describe_change(before, after, D, lang)
    assert "Moved" not in note and "moved" not in note and "移し" not in note
    rows = [s for s in after.slots if s.activity_id]
    rows[0].start = "17:00"
    assert ("evening" if lang == "en" else "夕方") in describe_change(before, after, D, lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("failure", ["no_plan", "day_over", "unpinned"])
def test_failed_rebuild_guard_keeps_shown_and_verified_options(monkeypatch, lang, failure):
    from app.usecases.planning.run.plan_edit import guard_rebuild, run_edit

    before = run(setup(540), lang=lang)
    aid = next(iter(activities(before)))
    before.plan_state.pinned["morning"] = aid
    before.plan_state.day.include = dict.fromkeys(activities(before), "any")
    before.plan_state.day.evening_until = 1070
    broken = before.model_copy(deep=True)
    if failure == "unpinned":
        broken.slots = [s for s in broken.slots if s.activity_id != aid]
        broken.plan_state.pinned = {}
    else:
        broken.status = failure
        broken.slots = []
    saved = before.model_dump()
    outcome = guard_rebuild(before, broken, before.plan_state, NOW, fair(DAY, now=NOW), D, lang)
    assert outcome.payload.status == "ok"
    assert outcome.payload.slots == before.slots
    assert outcome.payload.plan_state.pinned == before.plan_state.pinned
    assert before.model_dump() == saved
    assert (
        "chosen"
        if failure == "unpinned" and lang == "en"
        else "選んだ"
        if failure == "unpinned"
        else "time"
        if lang == "en"
        else "時間"
    ) in outcome.text
    for _, spec in outcome.options:
        if spec:
            verified = run_edit(spec, before.plan_state, before, NOW, fair(DAY, now=NOW), D, lang)
            assert verified.status == "applied"
    assert guard_rebuild(before, broken, before.plan_state, NOW, fair(DAY, now=NOW), D, lang, allow_reset=True) is None


def replay_shown(lang):
    """英語t9と同じ、地域をまたぐ必須3件・11時出発・夕方延長。"""
    from datetime import date

    from app.schemas.plan import Origin

    st = setup(660)
    st.conditions.visit_date.value = date(2026, 10, 31)
    st.conditions.end_time.value = 1070
    st.origin = Origin(kind="here", label="your current location", lat=39.39, lon=140.05)
    st.day.include = dict.fromkeys(["ACT-0802", "ACT-0703", "ACT-1002"], "any")
    st.day.edit_protected = ["ACT-0802"]
    st.pinned = {"morning": "ACT-0802"}
    st.day.lunch_spot = "LUNCH-0002"
    st.day.evening_until = 1070
    st.day.edit_area = "honjo_yurihara"
    from app.usecases.planning.run.engine import plan

    p = plan(st, NOW, fair(st.conditions.visit_date.value, now=NOW), data=D, lang=lang)
    assert p.status == "ok"
    p.plan_state.day.edit_area = None
    p.plan_state.day.cross_area = False  # 地域をまたぐ印が無い、それ以前に保存された状態の形
    return p


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "Getting back late is okay, so please add more destinations."),
        ("ja", "帰りが遅くなってもいいので、行き先を増やして"),
    ],
)
@pytest.mark.asyncio
async def test_exact_cross_area_replay_is_edit_not_broken_rebuild(lang, text):
    from app.usecases.planning.run.engine import plan

    shown = replay_shown(lang)
    wx = fair(shown.date, now=NOW)
    # 旧経路は同一の状態でも、地域をまたぐincludeを満たせず固定を外す。
    broken = plan(shown.plan_state, NOW, wx, data=D, lang=lang)
    assert broken.status == "no_plan" and not broken.plan_state.pinned
    t = turn(shown, text, lang)
    t.weather = wx
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.status == "ok" and p.slots == shown.slots
    assert p.plan_state.pinned == shown.plan_state.pinned
    assert "11:00" in p.change_note and "17:50" in p.change_note
    q = await run_plan_day(PlanDayArgs(), turn(p, text, lang, p.change_note))
    assert q.status == "ok" and q.change_note != p.change_note


@pytest.mark.parametrize("lang,text", [("en", "More history please"), ("ja", "もっと歴史のある所がいい")])
@pytest.mark.asyncio
async def test_condition_change_guard_on_exact_cross_area_shape(monkeypatch, lang, text):
    from app.usecases.planning.run.engine import plan

    shown = replay_shown(lang)
    wx = fair(shown.date, now=NOW)
    broken = plan(shown.plan_state, NOW, wx, data=D, lang=lang)
    for name in ("run.pending_answers", "run.shown_plan_stages", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.plan", lambda *a, **kw: broken.model_copy(deep=True))
    t = turn(shown, text, lang)
    t.weather = wx
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.status == "ok" and p.slots == shown.slots
    assert p.plan_state.pinned == shown.plan_state.pinned
    assert t.edit.reason == "infeasible_rebuild"
    assert ("conditions" if lang == "en" else "条件") in p.change_note
    assert p.question


@pytest.mark.parametrize("lang,text", [("en", "I'd like to leave later, around 11."), ("ja", "出発を11時にして")])
def test_later_departure_reply_focuses_on_stop_that_no_longer_fits(lang, text):
    from app.usecases.planning.run.engine import plan

    shown = replay_shown(lang)
    st = shown.plan_state.model_copy(deep=True)
    st.conditions.start_time.value = 540
    st.conditions.end_time.value = None
    st.day.evening_until = None
    st.day.edit_area = shown.area.id
    shown = plan(st, NOW, fair(shown.date, now=NOW), data=D, lang=lang)
    assert shown.status == "ok" and len(activities(shown)) == 3
    t = turn(shown, text, lang)
    t.weather = fair(shown.date, now=NOW)
    p = run_plan_edit([], t)
    assert p.status == "ok" and len(activities(p)) == 2
    note = p.change_note
    assert ("no longer fits" if lang == "en" else "入らないので外しました") in note
    assert not __import__("re").search(r"\bmoved\b", note.lower()) and "移し" not in note
    assert note.count(p.return_leg.time) == 1
    assert len([s for s in re.split(r"。|\.\s+", note) if s.strip()]) <= 4
    if lang == "en":
        assert not re.search(r"[ぁ-んァ-ヶ一-龥]", note)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_move_description_only_for_period_or_order_change(lang):
    from app.usecases.planning.core.plan_view import describe_change

    before = replay_shown(lang)
    after = before.model_copy(deep=True)
    rows = [s for s in after.slots if s.activity_id]
    # 共通する体験の順番が変わった場合は同じ時間帯でも説明する。
    after.slots = [rows[1], rows[0], *[s for s in after.slots if s not in rows[:2]]]
    note = describe_change(before, after, D, lang)
    assert ("moved" in note.lower()) if lang == "en" else "移し" in note
    assert note.lower().count(" and moved ") == 1 if lang == "en" else note.count("て、") == 0


def test_partial_reason_stays_a_sentence():
    from app.usecases.planning.run.edit_texts import compact_edit_reply

    assert (
        compact_edit_reply(
            "帰りを19:10ごろまで延ばしました。夕方に眺海の湯（屋内・日の入り後）を入れました。日の入り（16:42）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。",
            "ja",
        )
        == "帰りを19:10ごろまで延ばして、夕方に眺海の湯（屋内・日の入り後）を入れました。日の入り（16:42）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。"
    )
    assert (
        compact_edit_reply(
            "Extended your return to around 19:10. Added Chokai no Yu (indoors, after sunset) in the evening. Only 1 stop could be added: no other nearby indoor venue is open after sunset (16:42).",
            "en",
        )
        == "Extended your return to around 19:10 and added Chokai no Yu (indoors, after sunset) in the evening. Only 1 stop could be added: no other nearby indoor venue is open after sunset (16:42)."
    )
    assert (
        compact_edit_reply("Updated the plan. Lunch stays. Only 1 stop could be added.", "en")
        == "Updated the plan. Lunch stays. Only 1 stop could be added."
    )
