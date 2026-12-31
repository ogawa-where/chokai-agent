"""体験の選択肢・コード主導の対話・focus とイベントの保存（HTTP クライアントなし）"""

import asyncio
import re
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction, PlanState
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.apply.preferences import ActionError, apply_action, push_history
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.request_kind import bare_recommendation
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.planning.write.experience import decide
from app.usecases.planning.write.plan_summary import summarize_payload
from tests.support.planning_fakes import fair, state

D = get_planning_data()
NOW = datetime(2026, 10, 24, 20, tzinfo=JST)
DAY = date(2026, 10, 25)
JA = re.compile(r"[ぁ-ゖァ-ヺ一-龯]")


def liked(*tags):
    st = state(DAY)
    st.interests = {t: Interest(mean=2, n=1, status="confirmed") for t in tags}
    return st


def decision(st=None, area=None, lang="ja"):
    return decide(st or state(DAY), NOW, None, D, lang, area=area, place_label=None)


def test_no_interests_asks_and_never_mutates_input():
    st = state(DAY)
    before = st.model_dump()
    d = decision(st)
    assert d.kind == "ask" and d.question.kind == "interest"
    assert len(d.option_ids) >= 3
    assert d.question.options[-1].action.chip_id == "omakase"
    assert before == st.model_dump()
    assert decision(st) == d


def test_mountain_in_late_october():
    d = decision(liked("mountain"))
    assert d.kind == "options" and d.season_out == ["mountain"]
    assert "鉾立ビジターセンター" in d.question.options[0].label
    assert len({o.area for o in d.question.options if o.activity_id}) >= 2


def test_food_and_onsen_options():
    d = decision(liked("food", "onsen"))
    assert d.kind == "options" and len(d.question.options) == 4
    assert any("土田牧場" in o.label for o in d.question.options)
    assert any(D.activities[i].primary_tag == "onsen" for i in d.option_ids)
    assert all(o.reason and not o.detail and o.duration and o.area for o in d.question.options if o.activity_id)


@pytest.mark.parametrize("tag", ["wetland_forest", "water"])
def test_multi_area_likes_offer_options(tag):
    assert decision(liked(tag)).kind == "options"


def test_area_options_and_clear():
    d = decision(area="kisakata_nakajimadai")
    assert d.kind == "options"
    assert all(D.site_of(D.activities[i]).area == "kisakata_nakajimadai" for i in d.option_ids)
    clear = [decision(liked(tag), area=area) for tag in D.tag_labels for area in D.areas]
    assert any(d.kind == "clear" for d in clear)


@pytest.mark.parametrize(
    "tags,area", [((), None), (("mountain",), None), (("food", "onsen"), None), ((), "kisakata_nakajimadai")]
)
def test_english_question_text(tags, area):
    d = decision(liked(*tags), area=area, lang="en")
    assert d.question and not JA.search(d.question.text)
    for o in d.question.options:
        assert not JA.search(o.reason or "")
        assert not JA.search(o.area or "")
        assert not JA.search(o.duration or "")


@pytest.mark.parametrize(
    "text,tags",
    [
        ("鳥海山に行きたい", []),
        ("鳥海山の滝を見たい", ["water"]),
        ("鳥海山に登りたい", ["mountain"]),
        ("湯ノ台に行きたい", []),
        ("I want to visit Mt. Chokai", []),
    ],
)
def test_place_names_are_not_interests(text, tags):
    out = apply_args(PlanDayArgs(), PlanState(), text, NOW.date(), D)
    assert sorted(out.state.interests) == tags


def test_llm_place_only_evidence_is_dropped():
    a = PlanDayArgs(interest_changes=[dict(tag="mountain", direction="like", strength="strong", evidence="鳥海山")])
    out = apply_args(a, PlanState(), "鳥海山に行きたい", NOW.date(), D)
    assert not out.state.interests
    assert "interest:mountain:place_name" in out.dropped


def run(text, st=None, shown=None, offer=True):
    turn = PlanTurn(plan_state=st, plan_payload=shown, offer_options=offer, user_text=text, now=NOW, weather=fair(DAY))
    return asyncio.run(run_plan_day(PlanDayArgs(), turn)), turn


def test_first_step_and_explicit_wish_bypass():
    p, turn = run("鳥海山に行きたい")
    assert p.status == "need_experience" and not p.plan_state.interests
    assert {"experience", "interest"} <= set(p.plan_state.asked)
    assert summarize_payload(p).find("need_experience") >= 0
    assert plan_answer_text(p) == p.question.text
    assert run("明日、子どもと滝を見に行きたい")[0].status != "need_experience"
    assert run("鳥海山に行きたい", offer=False)[0].status == "need_date"


@pytest.mark.parametrize("text,target", [("おまかせで", "omakase"), ("明日", "skip"), ("温泉が好き", "onsen")])
def test_free_text_omakase_skip_interest(text, target):
    shown, _ = run("鳥海山に行きたい")
    p, _ = run(text, shown.plan_state, shown)
    assert p.status in ("need_date", "need_time")
    assert any(h.kind == "choose" and h.target == target and h.reason == "text" for h in p.plan_state.history)
    if target != "skip":
        assert "ですね。" in p.notes[0] or "おまかせで組みますね。" in p.notes[0]


def test_text_option_becomes_focus_with_warm_followup():
    shown, _ = run("鳥海山に行きたい", liked("water").model_copy(update={"conditions": PlanState().conditions}))
    assert shown.question.kind == "experience"
    option = next(o for o in shown.question.options if "元滝" in o.label)
    p, _ = run("元滝がいい", shown.plan_state, shown)
    assert p.plan_state.focus == option.activity_id and p.status == "need_date"
    assert "ですね。" in plan_answer_text(p)
    assert any(
        h.kind == "choose" and h.target == option.activity_id and h.reason == "text" for h in p.plan_state.history
    )


def action(st, a):
    return apply_action(st, a, today=NOW.date(), data=D, current_area=None, current_slots={})


def test_focus_omakase_and_invalid_action():
    aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
    st = action(PlanState(), PlanAction(kind="set_condition", key="focus", value=aid)).state
    assert st.focus == aid and st.interests["water"].mean == 2
    assert st.history[-1].kind == "choose" and st.history[-1].reason == "tap"
    res = action(st, PlanAction(kind="chip", chip_id="omakase"))
    assert res.state.focus == aid and res.state.history[-1].target == "omakase" and res.change_note is None
    with pytest.raises(ActionError):
        action(st, PlanAction(kind="set_condition", key="focus", value="invalid"))


def test_focus_pin_and_unavailable_are_pure():
    aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
    st = state(DAY, start_time=540)
    st.focus = aid
    before = st.model_dump()
    p = plan(st, NOW, fair(DAY), data=D)
    assert p.plan_state.focus is None and aid in p.plan_state.pinned.values()
    assert any(s.activity_id == aid and s.reason.code == "pinned" for s in p.slots)
    assert plan(st, NOW, fair(DAY), data=D) == p and before == st.model_dump()
    # 代表の日付で、実際に季節外れの体験を探す
    from app.usecases.planning.core.assemble import Evaluator
    from app.usecases.planning.core.plan_context import PlanContext

    ctx = PlanContext.build(D, st, NOW, None)
    bad = next(
        ev.act.id for ev in Evaluator(ctx).all("fair").values() if ev.block and ev.block.rule.id == "PLAN-SEASON"
    )
    st.focus = bad
    p = plan(st, NOW, fair(DAY), data=D)
    assert p.plan_state.focus is None
    assert p.status == "need_experience" and "この日は組めません" in p.question.text
    assert any(o.activity_id for o in p.question.options)


@pytest.mark.parametrize("text", ["おすすめは？", "何かおすすめ", "Any recommendations?", "What would you recommend?"])
def test_bare_recommendations(text):
    assert bare_recommendation(text)


@pytest.mark.parametrize("text", ["おすすめの温泉は？", "Any onsen recommendations?", "鳥海山のおすすめは？"])
def test_object_recommendations_remain_fact_questions(text):
    assert not bare_recommendation(text)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_first_ok_explains_focus_and_interest(lang):
    aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
    st = state(DAY, start_time=540)
    st = action(st, PlanAction(kind="set_condition", key="focus", value=aid)).state
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    text = plan_answer_text(p, data=D, lang=lang)
    expected = "を中心に象潟・中島台で" if lang == "ja" else "built around the experience you chose"
    assert expected in text
    assert expected not in plan_answer_text(p, data=D, lang=lang, first_ok=False)
    st = liked("water")
    st.conditions.start_time.value = 540
    st.conditions.start_time.status = "confirmed"
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    text = plan_answer_text(p, data=D, lang=lang)
    assert ("がお好きと伺ったので、" if lang == "ja" else "Since you like") not in text
    if lang == "en":
        assert not JA.search(re.sub("“[^”]*”", "", text))


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_follow_more_uses_liked_missing_tag_and_existing_chip(lang):
    from app.schemas.plan import Chip

    # 制御した返答：既存の温泉のチップ、好きな温泉、slots に温泉なし
    st = state(DAY, start_time=540)
    st.interests["onsen"] = Interest(mean=2, n=1)
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    p.slots = [
        s
        for s in p.slots
        if not s.activity_id
        or "onsen" not in (D.activities[s.activity_id].primary_tag, D.activities[s.activity_id].secondary_tag)
    ]
    assert any(s.activity_id for s in p.slots)
    p.question = None
    p.chips = [Chip(id="more:onsen", label="onsen")]
    text = plan_answer_text(p, data=D, lang=lang)
    assert text.endswith(
        "温泉も入れたいときは「温泉も入れて」と送ってください。"
        if lang == "ja"
        else "If you’d like an onsen too, just say “add an onsen”."
    )
    p.chips = []
    assert ("温泉も入れたい" if lang == "ja" else "If you’d like") not in plan_answer_text(p, data=D, lang=lang)


def test_interest_tap_records_choice_once():
    st = PlanState()
    push_history(st, "experience", "ask", None, "water,onsen")
    a = PlanAction(kind="set_condition", key="interest", value="onsen")
    st = action(st, a).state
    assert [(h.target, h.reason) for h in st.history if h.kind == "choose"] == [("onsen", "tap")]
    st = action(st, a).state
    assert len([h for h in st.history if h.kind == "choose"]) == 1


@pytest.mark.parametrize("target,kind", [("omakase", "option_omakase"), ("skip", "option_skipped")])
def test_text_choice_events_are_saved_once(target, kind):
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("experience-user", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        p, _ = run_sync_payload()
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        push_history(p.plan_state, "choose", target, "text", None)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        evs = await repos.list_events(user.id)
        assert len([e for e in evs if e.kind == "options_shown"]) == 1
        choices = [e for e in evs if e.kind == kind]
        assert len(choices) == 1 and choices[0].data["via"] == "text"

    asyncio.run(check())


def run_sync_payload():
    from app.schemas.plan import PlanPayload

    st = PlanState()
    d = decision()
    push_history(st, "experience", "ask", None, ",".join(d.option_ids))
    st.asked = ["experience", "interest"]
    return PlanPayload(status="need_experience", question=d.question, plan_state=st), st


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_tap_events_and_answer_plan_note(monkeypatch, lang):
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def build(st, action=None, *, now=None, settings=None, lang="ja"):
        return plan(st, NOW, fair(DAY), action, data=D, lang=lang)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("tap-user", "User", lang)
        conv = await repos.create_conversation(user.id, "Trip")
        p, st = run_sync_payload()
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
        p, _ = await plan_action.apply_plan_action(
            repos,
            user,
            conv.id,
            PlanAction(kind="set_condition", key="focus", value=aid),
            NOW,
            lang=lang,
            answer="  元滝  ",
        )
        messages = await repos.list_messages(conv.id)
        note = next(m for m in messages if m.meta and m.meta.get("kind") == "plan_note")
        assert note.meta == {"kind": "plan_note", "answer": "元滝"}
        assert messages[-1].meta["kind"] == "plan_question"
        assert messages[-1].meta["trace"]
        assert note.content == ("（元滝を選びました）" if lang == "ja" else "(Chose: 元滝)")
        events = await repos.list_events(user.id)
        chosen = [e for e in events if e.kind == "option_chosen"]
        assert len(chosen) == 1
        assert chosen[0].data["choice"] == aid and chosen[0].data["via"] == "tap"
        assert p.plan_state.focus == aid
        # 変更の注記が既にあるときも、答えを残す
        await plan_action.apply_plan_action(
            repos,
            user,
            conv.id,
            PlanAction(kind="set_condition", key="party_size", value=3),
            NOW,
            lang=lang,
            answer="3人",
        )
        messages = await repos.list_messages(conv.id)
        note = next(m for m in reversed(messages) if m.meta and m.meta.get("kind") == "plan_note")
        assert note.meta["answer"] == "3人"
        assert "3" in note.content

    asyncio.run(check())


def test_unknown_date_does_not_fetch_weather(monkeypatch):
    async def unexpected(**kwargs):
        raise AssertionError("Unknown visit date must not fetch weather before offering experiences")

    for name in ("run.shown_plan_stages", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.fetch_weather_context", unexpected)
    t = PlanTurn(offer_options=True, now=NOW, user_text="鳥海山に行きたい")
    p = asyncio.run(run_plan_day(PlanDayArgs(), t))
    assert p.status == "need_experience" and p.date is None


def test_known_date_passes_fetched_weather_to_decision(monkeypatch):
    from app.usecases.planning.write import experience

    weather = fair(DAY)
    calls = []
    original = experience.decide

    async def fetch(**kwargs):
        calls.append("fetch")
        return weather

    def spy(st, now, w, *args, **kwargs):
        assert w is weather and st.conditions.visit_date.value == DAY
        return original(st, now, w, *args, **kwargs)

    for name in ("run.shown_plan_stages", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.fetch_weather_context", fetch)
    monkeypatch.setattr(experience, "decide", spy)
    p = asyncio.run(
        run_plan_day(PlanDayArgs(), PlanTurn(offer_options=True, now=NOW, user_text="明日、鳥海山に行きたい"))
    )
    assert p.status == "need_experience" and p.date == DAY and calls == ["fetch"]


@pytest.mark.parametrize("text", ["鳥海山の駐車場は？", "元滝に行きたい", "一泊して鳥海山に行きたい"])
def test_facts_named_activity_and_stay_do_not_offer_step(text):
    assert run(text)[0].status != "need_experience"


def test_selected_title_is_observed_once_not_as_words_within_its_name():
    shown, _ = run("鳥海山に行きたい", liked("water").model_copy(update={"conditions": PlanState().conditions}))
    option = next(o for o in shown.question.options if "元滝" in o.label)
    before = shown.plan_state.interests["water"].n
    p, _ = run(option.label + "がいい", shown=shown)
    assert p.plan_state.focus == option.activity_id
    assert p.plan_state.interests["water"].n == before + 1


def test_focus_is_conversation_state_and_request_has_answer_limit():
    from pydantic import ValidationError

    from app.schemas.plan import PlanRequest
    from app.usecases.records.state_merge import PREFERENCE_KEYS, merge_state, split_state

    st = PlanState(focus="ACT-0106")
    prefs, conv = split_state(st)
    assert "focus" not in PREFERENCE_KEYS and "focus" not in prefs and conv["focus"] == st.focus
    assert merge_state(conv, prefs).focus == st.focus
    with pytest.raises(ValidationError):
        PlanRequest(conversation_id=1, answer="a" * 161)
    assert PlanRequest(conversation_id=1, answer="a" * 160).answer == "a" * 160


def test_unknown_date_probes_tomorrow_after_today_is_over():
    assert decision(PlanState()) == decision(state(DAY))


def test_fewer_than_two_usable_candidates_skips_step():
    from app.schemas.plan import Dismissed

    st = state(DAY)
    st.dismissed = [Dismissed(id=aid) for aid in D.activities]
    assert decision(st).kind == "none"


def test_clear_and_tap_omakase_events_and_logging_failure(monkeypatch):
    from app.crud.repos_memory import MemoryRepos
    from app.schemas.plan import PlanPayload
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("clear-user", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        st = liked("onsen")
        push_history(st, "experience", "clear", None, "onsen")
        p = PlanPayload(status="need_date", plan_state=st)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        p.plan_state = action(p.plan_state, PlanAction(kind="chip", chip_id="omakase")).state
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "plan", None, None)
        evs = await repos.list_events(user.id)
        assert [e.data["liked"] for e in evs if e.kind == "experience_clear"] == [["onsen"]]
        assert [e.data["via"] for e in evs if e.kind == "option_omakase"] == ["tap"]

        async def fail(*args):
            raise RuntimeError("event store unavailable")

        monkeypatch.setattr(repos, "add_event", fail)
        push_history(p.plan_state, "choose", "skip", "text", None)
        snap = await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        assert (await repos.latest_snapshot(conv.id)).id == snap.id

    asyncio.run(check())


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_focus_and_interest_taps_warm_need_time_once(lang):
    from app.usecases.i18n import t

    aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
    st = state(DAY)
    push_history(st, "experience", "ask", None, "water,onsen")
    st.asked = ["experience", "interest"]
    for a in [
        PlanAction(kind="set_condition", key="focus", value=aid),
        PlanAction(kind="set_condition", key="interest", value="onsen"),
        PlanAction(kind="chip", chip_id="omakase"),
    ]:
        p = plan(st, NOW, fair(DAY), a, data=D, lang=lang)
        assert p.status == "need_time"
        text = plan_answer_text(p, data=D, lang=lang)
        assert text.count(t("note.ask_time", lang)) == 1
        assert text != t("note.ask_time", lang)
        if lang == "en":
            assert not JA.search(re.sub("“[^”]*”", "", text))


def test_area_only_request_offers_local_options():
    p, _ = run("象潟で過ごしたい")
    assert p.status == "need_experience" and p.question.kind == "experience"
    assert all(
        D.site_of(D.activities[o.activity_id]).area == "kisakata_nakajimadai"
        for o in p.question.options
        if o.activity_id
    )


def test_water_is_not_reported_out_of_season_when_several_remain():
    d = decision(liked("water", "onsen"))
    assert d.kind == "options" and d.season_out == []


@pytest.mark.parametrize("text", ["明日、10時から鳥海山に行きたい", "おすすめは？"])
def test_title_fragments_and_inferred_tags_do_not_skip_step(text):
    st = liked("water")
    turn = PlanTurn(plan_state=st, user_text=text, now=NOW, weather=fair(DAY), offer_options=True)
    # LLM が発話に語の無い関心（「おすすめ」→滝）を入れても、段は飛ばさない
    args = PlanDayArgs.model_validate(
        {"interest_changes": [{"tag": "water", "direction": "like", "strength": "weak", "evidence": text[:4]}]}
    )
    p = asyncio.run(run_plan_day(args, turn))
    assert p.status == "need_experience"


def test_bare_recommendation_drops_llm_interest_guesses():
    st = liked("water")
    turn = PlanTurn(plan_state=st, user_text="おすすめは？", now=NOW, weather=fair(DAY), offer_options=True)
    args = PlanDayArgs.model_validate(
        {
            "interest_changes": [
                {"tag": "wetland_forest", "direction": "like", "strength": "weak", "evidence": "おすすめは"}
            ]
        }
    )
    p = asyncio.run(run_plan_day(args, turn))
    assert p.status == "need_experience" and "wetland_forest" not in p.plan_state.interests
    assert "interest:wetland_forest:bare_recommendation" in turn.dropped


def _period_options():
    turn = PlanTurn(
        plan_state=state(None), user_text="来月上旬に行きたい", now=NOW, weather=fair(DAY), offer_options=True
    )
    p = asyncio.run(run_plan_day(PlanDayArgs.model_validate({"date_text": "来月上旬"}), turn))
    assert p.status == "need_experience" and p.notes and "上旬" in p.notes[0]
    assert p.date_chips and all(c.date.month == 11 and c.date.day <= 10 for c in p.date_chips)
    return p


def test_period_survives_text_choice():
    shown = _period_options()
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown,
        user_text="おまかせで",
        now=NOW,
        weather=fair(DAY),
        offer_options=True,
    )
    p = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert p.status == "need_date" and "上旬" in p.notes[0] and p.notes[0].startswith("おまかせ")
    assert [c.date for c in p.date_chips] == [c.date for c in shown.date_chips]


def test_period_survives_tap(monkeypatch):
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def build(st, action=None, *, now=None, settings=None, lang="ja"):
        return plan(st, NOW, fair(DAY), action, data=D, lang=lang)

    monkeypatch.setattr(plan_action, "build_plan", build)

    shown = _period_options()

    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("period-user", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        await snapshot_store.save_snapshot(repos, user.id, conv.id, shown, "chat", None, None)
        p, _ = await plan_action.apply_plan_action(
            repos, user, conv.id, PlanAction(kind="chip", chip_id="omakase"), NOW, lang="ja", answer="おまかせで組む"
        )
        assert p.status == "need_date" and "上旬" in p.notes[0]
        assert [c.date for c in p.date_chips] == [c.date for c in shown.date_chips]

    asyncio.run(check())


def test_period_survives_intake_omakase_tap():
    """聞き取りの文（句点つき）でも「来月上旬」の期間と候補日を引き継ぐ"""
    from app.usecases.planning.read.date_proposals import carry_period

    shown = _period_options()
    st = shown.plan_state.model_copy(deep=True)
    st.intake = True
    p = plan(st, NOW, fair(DAY), PlanAction(kind="chip", chip_id="omakase"), data=D)
    assert p.status == "need_date" and p.notes[0].endswith("。")
    carry_period(shown, p)
    assert "上旬" in p.notes[0] and p.notes[0].startswith("おまかせ")
    assert [c.date for c in p.date_chips] == [c.date for c in shown.date_chips]


@pytest.mark.parametrize(
    "text",
    [
        "他にないですか？",
        "他には？",
        "他にありませんか？",
        "他にはありますか？",
        "ほかには？",
        "別の候補",
        "別の",
        "それ以外",
        "もっと候補を見たい",
        "もっと見せて",
        "他の体験",
        "ほかの候補を見たい",
        "違うの",
        "anything else?",
        "other options",
        "something else",
        "more options",
        "show me more",
        "show more",
        "any others?",
        "what else?",
        "別のはありますか",
        "違うのがいい",
        "Are there any other options?",
        "What else do you have?",
        "Do you have anything else?",
        "Can you show me other options?",
        "Any other ideas?",
        "Show me more options, please.",
    ],
)
def test_more_experience_request(text):
    from app.usecases.dialogue.plan_day_routing import more_experiences

    assert more_experiences(text)


@pytest.mark.parametrize(
    "text",
    [
        "もっと歩きたい",
        "別の日",
        "他に行きたい場所は竜ヶ原",
        "他の候補なら元滝",
        "show me more about Mototaki",
        "another day",
        "anything is fine",
        "もっとゆっくり",
        "他に行きたい場所はない",
        "I want to walk more",
        "Anything else I should bring?",
        "I do not want other options.",
        "I don’t want more options.",
        "No other options.",
        "Something else to eat",
        "Anything else about Chokai",
        "他に持っていくものは？",
        "他の候補はいらない",
    ],
)
def test_not_more_experience_request(text):
    from app.usecases.dialogue.plan_day_routing import more_experiences

    assert not more_experiences(text)


def test_more_cards_until_exhausted_and_single_remaining():
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.write.experience import more_payload

    st = liked("water")
    st.intake = True
    st.asked = ["values", "experience"]
    initial = decision(st)
    p = PlanPayload(status="need_experience", plan_state=st, question=initial.question)
    seen = set(initial.option_ids)
    push_history(st, "experience", "options", None, ",".join(initial.option_ids))
    for _ in range(60):
        old = p.model_copy(deep=True)
        p = more_payload(p, NOW, None, D)
        ids = {o.activity_id for o in p.question.options if o.activity_id}
        if p.question.text.startswith("今の条件で合うのはここまで"):
            assert ids == {o.activity_id for o in old.question.options if o.activity_id}
            assert not any(o.action.chip_id == "experience_more" for o in p.question.options)
            for lang in ("ja", "en"):
                from app.usecases.i18n import t

                text = t("experience.exhausted", lang)
                assert "自由に書く" not in text and "Write my own" not in text
                assert ("入力欄" if lang == "ja" else "message box") in text
            break
        assert p.question.text.startswith("こんなのはどうですか？")
        assert not ids & seen
        assert 1 <= len(ids) <= 3
        assert p.plan_state.focus == st.focus and p.plan_state.pinned == st.pinned
        assert p.plan_state.asked == st.asked
        seen |= ids
    else:
        pytest.fail("候補が尽きない")
    all_ids = set(D.activities)
    one = decide(st, NOW, None, D, "ja", area=None, place_label=None, exclude=all_ids - {initial.option_ids[0]})
    assert one.kind == "options" and len(one.question.options) == 2


@pytest.mark.parametrize(
    "text,aid",
    [
        ("龍が原湿原を入れましょう", "ACT-0407"),
        ("竜ヶ原湿原", "ACT-0407"),
        ("獅子ケ鼻湿原", "ACT-0203"),
        ("獅子が鼻湿原", "ACT-0203"),
    ],
)
def test_variant_mentions(text, aid):
    from app.usecases.planning.read.edit_parse import mentioned_activities

    assert mentioned_activities(text, D) == [aid]


@pytest.mark.asyncio
async def test_unshown_name_focus_and_rain_explanation():
    from app.schemas.plan import PlanPayload
    from tests.support.planning_fakes import rain

    st = PlanState(intake=True, asked=["values", "experience"])
    st.chosen_values = ["rest"]
    d = decision(st)
    d.question.options = [o for o in d.question.options if o.activity_id != "ACT-0407"]
    shown = PlanPayload(status="need_experience", plan_state=st, question=d.question)
    turn = PlanTurn(user_text="龍が原湿原を入れましょう．", plan_payload=shown, now=NOW, weather=fair(DAY))
    p = await run_plan_day(PlanDayArgs(), turn)
    assert p.plan_state.focus == "ACT-0407"
    assert "竜ヶ原湿原 木道周回（祓川）ですね。" in plan_answer_text(p)
    assert any(h.kind == "choose" and h.target == "ACT-0407" for h in p.plan_state.history)
    ready = state(DAY, start_time=540)
    ready.focus = p.plan_state.focus
    blocked = plan(ready, NOW, rain(DAY), data=D)
    assert blocked.status == "need_experience" and "雨の予報" in blocked.question.text
    after = plan(blocked.plan_state, NOW, rain(DAY), data=D)
    assert "竜ヶ原湿原" in plan_answer_text(after, data=D)
    assert "雨の予報のため" in plan_answer_text(after, data=D)


@pytest.mark.asyncio
async def test_date_answer_also_remembers_named_experience():
    from app.schemas.plan import PlanPayload

    st = PlanState(intake=True, asked=["values", "experience"])
    shown = PlanPayload(status="need_date", plan_state=st)
    turn = PlanTurn(user_text="10月25日、竜ヶ原湿原も入れたい", plan_payload=shown, now=NOW, weather=fair(DAY))
    p = await run_plan_day(PlanDayArgs(), turn)
    assert p.plan_state.conditions.visit_date.value == DAY
    assert p.plan_state.focus == "ACT-0407"
    assert "竜ヶ原湿原 木道周回（祓川）も入れますね。" in plan_answer_text(p)


def test_named_add_while_date_pending_routes_to_plan():
    from app.schemas.plan import PlanPayload
    from app.usecases.dialogue.plan_day_routing import pending_plan_allowed

    p = PlanPayload(status="need_date", plan_state=PlanState(intake=True))
    assert pending_plan_allowed(p, "竜ヶ原湿原も入れたい", data=D)


@pytest.mark.parametrize("fixed", [False, True])
def test_second_named_experience_preserves_focus_and_explains_exclusion(fixed):
    from app.usecases.planning.run.pending_answers import remember_intake_names
    from tests.support.planning_fakes import rain

    st = state(DAY, start_time=540)
    st.focus = "ACT-0106"
    remember_intake_names(st, "竜ヶ原湿原も入れたい", D)
    assert st.focus == "ACT-0106"
    assert st.day.include["ACT-0407"] == "any"
    if fixed:
        st.day.include.pop("ACT-0407")
        st.pinned["afternoon"] = "ACT-0407"
    p = plan(st, NOW, rain(DAY), data=D)
    text = plan_answer_text(p, data=D)
    assert "竜ヶ原湿原" in text
    assert "入れていません" in text or "固定を外しました" in text


@pytest.mark.asyncio
async def test_more_cards_snapshot_restores_same_options():
    from app.crud.repos_memory import MemoryRepos
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.write.experience import more_payload
    from app.usecases.records import conversations, plan_action, snapshot_store

    repos = MemoryRepos()
    user = await repos.create_user("options_user", "User", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    st = liked("water")
    initial = decision(st)
    shown = PlanPayload(status="need_experience", plan_state=st, question=initial.question)
    p = more_payload(shown, NOW, None, D)
    await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
    restored = await snapshot_store.latest_payload(repos, conv.id)
    assert restored.question == p.question
    assert restored.plan_state.history == p.plan_state.history
    again = more_payload(restored, NOW, None, D)
    assert not {o.activity_id for o in p.question.options if o.activity_id} & {
        o.activity_id for o in again.question.options if o.activity_id
    }


@pytest.mark.asyncio
async def test_named_add_during_origin_question_is_not_an_origin():
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.core.origin import origin_question

    st = state(DAY, start_time=540)
    st.intake = True
    st.asked = ["values", "experience", "voi"]
    shown = PlanPayload(status="need_question", plan_state=st, question=origin_question(st, D))
    turn = PlanTurn(user_text="竜ヶ原湿原も入れたい", plan_payload=shown, now=NOW, weather=fair(DAY))
    p = await run_plan_day(PlanDayArgs(), turn)
    assert p.plan_state.focus == "ACT-0407"
    assert p.plan_state.origin is None
    assert "竜ヶ原湿原 木道周回（祓川）も入れますね。" in plan_answer_text(p)


@pytest.mark.parametrize(
    "text",
    [
        "竜ヶ原湿原は外して、元滝伏流水を入れて",
        "Remove Ryugahara Marsh and include Mototaki Spring Water.",
        "竜ヶ原湿原は入れないで、元滝伏流水を入れて",
        "Do not include Ryugahara Marsh and include Mototaki Spring Water.",
        "Without Ryugahara Marsh and include Mototaki Spring Water.",
    ],
)
def test_remember_only_positive_addition_clause(text):
    from app.usecases.planning.run.pending_answers import remember_intake_names

    st = PlanState(intake=True)
    remember_intake_names(st, text, D)
    assert st.focus == "ACT-0106"
    assert st.day.include == {}
    assert [h.target for h in st.history if h.kind == "named"] == ["ACT-0106"]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_remembered_exclusion_only_when_changed_or_named_again(lang):
    from app.usecases.planning.run.pending_answers import remember_intake_names
    from app.usecases.planning.write.answer_text import named_excluded
    from tests.support.planning_fakes import rain

    st = state(DAY, start_time=540)
    st.focus = "ACT-0106"
    mention = "獅子ヶ鼻湿原も入れたい" if lang == "ja" else "Include " + D.activities["ACT-0203"].name("en")
    remember_intake_names(st, mention, D)
    first = plan(st, NOW, rain(DAY), data=D, lang=lang)
    aid = "ACT-0203"
    assert aid in [e.activity_id for e in named_excluded(first, "", D)]
    text = plan_answer_text(first, data=D, lang=lang)
    from app.usecases.i18n import t

    assert (
        t("note.pin_dropped", lang, title=D.activities[aid].name(lang), reason=t("experience.reason.conditions", lang))
        not in text
    )
    again = plan(first.plan_state, NOW, rain(DAY), data=D, lang=lang)
    assert aid not in [e.activity_id for e in named_excluded(again, "", D)]
    assert aid in [e.activity_id for e in named_excluded(again, mention, D)]
    different_reason = plan(again.plan_state, NOW, fair(DAY), data=D, lang=lang)
    assert aid in different_reason.named_exclusion_mentions
    assert next(e.reason for e in different_reason.excluded if e.activity_id == aid) != next(
        e.reason for e in again.excluded if e.activity_id == aid
    )
    assert plan_answer_text(different_reason, data=D, lang=lang, previous=again) == plan_answer_text(
        different_reason, data=D, lang=lang
    )
    assert plan_answer_text(again, data=D, lang=lang, previous=first) == plan_answer_text(again, data=D, lang=lang)
    changed = again.plan_state.model_copy(deep=True)
    changed.focus = "ACT-0106"
    remember_intake_names(changed, mention, D)
    changed.day.include.clear()
    renewed = plan(changed, NOW, rain(DAY), data=D, lang=lang)
    assert aid in renewed.named_exclusion_mentions
    assert t("answer.excluded", lang, names=D.activities[aid].name(lang), text="")[:8] in plan_answer_text(
        renewed, data=D, lang=lang, previous=again
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_chosen_exclusion_explained_again_after_being_in_plan(lang):
    from app.usecases.planning.write.answer_text import named_excluded
    from tests.support.planning_fakes import rain

    day = date(2026, 7, 15)
    now = datetime(2026, 7, 1, 12, tzinfo=JST)
    aid = "ACT-0203"
    st = state(day, start_time=540)
    st.focus = aid
    st.interests = {D.activities[aid].primary_tag: Interest(mean=2, n=1, status="confirmed")}
    push_history(st, "choose", aid, None, None)
    included = plan(st, now, fair(day), data=D, lang=lang)
    assert aid in [s.activity_id for s in included.slots]
    excluded = plan(included.plan_state, now, rain(day), data=D, lang=lang)
    assert aid in [e.activity_id for e in named_excluded(excluded, "", D)]
    assert plan_answer_text(excluded, data=D, lang=lang, previous=included) == plan_answer_text(
        excluded, data=D, lang=lang
    )
    repeated = plan(excluded.plan_state, now, rain(day), data=D, lang=lang)
    assert aid not in [e.activity_id for e in named_excluded(repeated, "", D)]
    restored = plan(repeated.plan_state, now, fair(day), data=D, lang=lang)
    assert aid in [s.activity_id for s in restored.slots]
    excluded_again = plan(restored.plan_state, now, rain(day), data=D, lang=lang)
    assert aid in [e.activity_id for e in named_excluded(excluded_again, "", D)]


def test_experience_question_ends_with_single_more_chip_and_no_free_text():
    """札の下は「ほかの候補を見る」の1つだけ。おまかせと自由に書くは出さない"""
    q = decision(liked("water")).question
    assert q.kind == "experience" and q.free_text is False
    last = q.options[-1]
    assert last.action.kind == "chip" and last.action.chip_id == "experience_more"
    assert last.label == "ほかの候補を見る" and last.answer == "ほかの候補を見せてください"
    assert not any(o.action.chip_id == "omakase" for o in q.options)
    en = decision(liked("water"), lang="en").question.options[-1]
    assert (en.label, en.answer) == ("Show other options", "Show me other options")


@pytest.mark.asyncio
async def test_experience_more_chip_flips_cards_and_records_answer(monkeypatch):
    from app.clients import jma_client
    from app.crud.repos_memory import MemoryRepos
    from app.schemas.plan import PlanAction, PlanPayload
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def no_weather(settings=None):
        return None

    monkeypatch.setattr(jma_client, "fetch_weather_context", no_weather)
    repos = MemoryRepos()
    user = await repos.create_user("step_user", "User", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    st = liked("water")
    initial = decision(st)
    shown = PlanPayload(status="need_experience", plan_state=st, question=initial.question)
    await snapshot_store.save_snapshot(repos, user.id, conv.id, shown, "chat", None, None)
    chip = initial.question.options[-1]
    p, _ = await plan_action.apply_plan_action(repos, user, conv.id, chip.action, NOW, lang="ja", answer=chip.answer)
    old = {o.activity_id for o in initial.question.options if o.activity_id}
    new = {o.activity_id for o in p.question.options if o.activity_id}
    assert p.status == "need_experience" and new and not new & old
    assert p.question.options[-1].action.chip_id == "experience_more" and p.question.free_text is False
    assert any(
        m.role == "user" and (m.meta or {}).get("answer") == "ほかの候補を見せてください"
        for m in await repos.list_messages(conv.id)
    )
