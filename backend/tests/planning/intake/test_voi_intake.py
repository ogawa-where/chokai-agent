"""VOI probes and intake use pure engine calls, never TestClient."""

import asyncio
import re
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanAction, PlanState
from app.usecases.chat_turn.plan_narration import chat_plan_text
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write import voi
from app.usecases.planning.write.intake_cards import first_premise, premise_line
from app.usecases.records import conversations, plan_action, snapshot_store
from tests.support.planning_fakes import fair, rain, state

D = get_planning_data()
NOW = datetime(2026, 1, 1, 8, tzinfo=JST)
DAY = date(2026, 10, 28)
JA = re.compile(r"[ぁ-ヺ一-龯]")


def initial(day=DAY, voi_mode=True):
    st = state(day, start_time=540)
    st.intake = True
    st.asked = ["values", "experience", "origin"] + (["voi"] if voi_mode else [])
    return st


def call(st, action=None, lang="ja", weather=None):
    return plan(st, NOW, weather or rain(DAY), action, D, lang)


def finish(st, lang="ja"):
    p, keys = call(st, lang=lang), []
    for _ in range(12):
        if not p.question:
            return p, keys
        q = p.question
        keys.append(q.key)
        if lang == "en":
            assert not JA.search(q.text)
            assert all(o.answer and not JA.search(o.answer) for o in q.options)
        p = call(p.plan_state, q.options[0].action, lang)
    pytest.fail("intake did not finish")


@pytest.mark.parametrize(
    "day,key,expected",
    [
        (date(2026, 7, 1), "party_count", (False, "same_plan")),
        (date(2026, 1, 15), "party_count", (True, "blocked")),
        (date(2026, 7, 1), "effort", (True, "blocked")),
        (DAY, "has_car", (False, "same_plan")),
    ],
)
def test_real_probes_and_cache(day, key, expected):
    st = initial(day)
    weather = rain(day) if day == DAY else fair(day)
    original = st.model_copy(deep=True)
    voi.RESULT_CACHE.clear()
    assert voi.matters(st, key, NOW, weather, D) == expected
    assert voi.matters(st, key, NOW, weather, D) == expected
    assert st == original


def test_cap(monkeypatch):
    monkeypatch.setattr(voi, "VOI_MAX_CALLS", 1)
    assert voi.matters(initial(), "effort", NOW, rain(DAY), D) == (True, "cap")


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_short_flow_premises_and_purity(lang):
    st = initial()
    original = st.model_copy(deep=True)
    assert call(st, lang=lang) == call(st, lang=lang)
    assert st == original
    p, keys = finish(st, lang)
    legacy, old_keys = finish(initial(voi_mode=False), lang)
    assert p.status == legacy.status == "ok"
    assert keys == ["party"] and len(keys) < len(old_keys)
    assert "premise:party_count" not in p.plan_state.asked
    assert {"premise:has_car", "premise:effort", "intake_done"} <= set(p.plan_state.asked)
    expected = (
        "車あり・歩くのはふつうという前提で組みました。違っていれば下の条件から直せます。"
        if lang == "ja"
        else "I planned this for traveling by car and moderate walking. If any of that is wrong, you can change it in the conditions below."
    )
    assert premise_line(p.plan_state, D, lang) == expected
    assert first_premise(p, st, D, lang) == expected
    assert first_premise(p, st, D, lang) == ""


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_children_and_accessibility(lang):
    q = call(initial(), lang=lang)
    children = next(o for o in q.question.options if o.label == ("子どもも一緒" if lang == "ja" else "With children"))
    p = call(q.plan_state, children.action, lang)
    assert p.question.key == "youngest"
    assert "premise:party_count" not in p.plan_state.asked
    p = call(p.plan_state, p.question.options[0].action, lang)
    assert p.question is None or p.question.key != "effort"
    assert "skip:effort:weakest_member" in p.plan_state.asked
    assert (
        "らく（小さなお子さんに合わせて）" if lang == "ja" else "easy walking (to suit young children)"
    ) in premise_line(p.plan_state, D, lang)
    for _label, key in [("older", "has_75plus"), ("wheelchair", "wheelchair")]:
        option = next(o for o in q.question.options if any(i.key == key for i in o.action.items or []))
        p = call(q.plan_state, option.action, lang)
        cond = getattr(p.plan_state.conditions, key)
        assert cond.value is True and cond.status == "confirmed"
        assert "premise:party_count" in p.plan_state.asked
        assert p.plan_state.conditions.party_size.value == 2
        assert p.plan_state.conditions.party_size.status == "default"
        if lang == "ja":
            assert ("75歳以上の方を含めて2人" if key == "has_75plus" else "車いすを使う方を含めて2人") in premise_line(
                p.plan_state, D, lang
            )
        assert any(a.key == key for a in p.assumptions) if p.status == "ok" else True


def test_chat_premise_before_snapshot_and_events():
    async def run():
        before = initial()
        p, _ = finish(before)
        turn = PlanTurn(plan_state=before, now=NOW, lang="en")
        text = chat_plan_text(p, turn, Settings())
        assert text.startswith("I planned this for traveling by car")
        assert "premise_shown" in p.plan_state.asked
        repos = MemoryRepos()
        user = await repos.create_user("voi", "User", "en")
        conv = await repos.create_conversation(user.id, "Trip")
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        events = [e for e in repos._events if e.kind == "premise_shown"]
        assert len(events) == 1 and events[0].data["keys"] == ["has_car", "effort"]
        skips = [e.data for e in repos._events if e.kind == "question_skipped"]
        assert {"key": "has_car", "reason": "same_plan"} in skips
        assert len(skips) == len({(x["key"], x["reason"]) for x in skips})

    asyncio.run(run())


def test_car_only_default_and_winter_solo_gate():
    # 長い日は空き時間の少ない組を先にするので、1/15 の既定（スキー場 9〜15時＋自由時間）は3件の組に変わった。
    # 同じ形（車でしか行けないスキー場だけの日）の 12/31 で確かめる
    st = initial(date(2026, 12, 31))
    weather = fair(date(2026, 12, 31))
    ctx, res = voi.verify.assemble_day(st, NOW, weather, D)
    assert any(set(it.act.access_modes) <= {"car", "rental_car"} for it in res.plan.items if it.act)
    assert voi.matters(st, "has_car", NOW, weather, D) == (True, "count")
    solo = st.model_copy(deep=True)
    solo.conditions.party_size.value = 1
    solo.conditions.youngest.value = "none"
    from app.usecases.planning.core.assemble import Evaluator, mode_for

    alt_ctx, _ = voi.verify.assemble_day(solo, NOW, weather, D)
    assert any(
        (ev := Evaluator(alt_ctx).all(mode_for(alt_ctx, D.site_of(it.act).area))[it.act.id]).block
        and ev.block.rule.family == "GATE-SOLO"
        for it in res.plan.items
        if it.act
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_complete_flow_from_values(lang):
    st = PlanState(intake=True, asked=["voi"])
    p = call(st, lang=lang)
    assert p.question.key == "values"
    if lang == "en":
        assert not JA.search(p.question.text)
        assert all(o.answer and not JA.search(o.answer) for o in p.question.options)
    p = call(p.plan_state, p.question.options[-1].action, lang)
    assert p.status == "need_experience"
    if lang == "en":
        assert not JA.search(p.question.text)
        assert all(o.answer and not JA.search(o.answer) for o in p.question.options)
    p = call(p.plan_state, p.question.options[0].action, lang)
    assert p.status == "need_date"
    p = call(p.plan_state, PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang)
    assert p.status == "need_question" and p.question.key == "stay"
    p = call(p.plan_state, PlanAction(kind="chip", chip_id="stay:full"), lang)
    assert p.question.key == "origin"
    p = call(p.plan_state, PlanAction(kind="chip", chip_id="origin:ORG-0001"), lang)
    assert p.question.key == "party"
    p = call(p.plan_state, p.question.options[0].action, lang)
    assert p.status == "ok"


def test_interest_skip_has_no_premise(monkeypatch):
    st = initial()
    st.asked.remove("experience")
    monkeypatch.setattr(voi, "matters", lambda *args: (False, "same_plan"))
    p, _ = finish(st)
    assert "skip:interest:same_plan" in p.plan_state.asked
    assert "premise:interest" not in p.plan_state.asked


def test_no_plan_does_not_claim_premises():
    from app.schemas.plan import PlanPayload

    st = initial()
    after = st.model_copy(deep=True)
    after.asked += ["intake_done", "premise:has_car"]
    after.conditions.party_size.status = "confirmed"  # 「誰と」で答えた（人数は前提に出さない）
    after.conditions.effort.status = "confirmed"  # 体力も答えた
    p = PlanPayload(status="no_plan", plan_state=after)
    assert first_premise(p, st, D) == ""  # 組めていないので前置きは出さない


@pytest.mark.parametrize("enabled", [False, True])
def test_production_switch_and_first_reply(monkeypatch, enabled):
    async def build(st, action=None, **kwargs):
        return call(st, action, kwargs.get("lang", "ja"))

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("production", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        settings = Settings(intake_questions=True, intake_voi=enabled)
        result = await plan_action.apply_plan_action(repos, user, conv.id, None, NOW, settings)
        assert ("voi" in result.payload.plan_state.asked) is enabled
        if not enabled:
            return
        # Complete the real /plan action path, including its snapshot events.
        p = result.payload
        for _ in range(12):
            if p.status == "ok":
                break
            if p.question:
                option = next(
                    (
                        o
                        for o in p.question.options
                        if o.action.value == "omakase" or o.action.chip_id in ("omakase", "origin:ORG-0001")
                    ),
                    p.question.options[0],
                )
                action, answer = option.action, option.answer
            elif p.status == "need_date":
                action, answer = (
                    PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()),
                    "10月28日に行きます",
                )
            else:
                action, answer = PlanAction(kind="set_condition", key="start_time", value=540), "9時から行きます"
            result = await plan_action.apply_plan_action(repos, user, conv.id, action, NOW, settings, answer=answer)
            p = result.payload
        assert p.status == "ok"
        assert result.reply_message.startswith(premise_line(p.plan_state, D))
        assert result.snapshot.payload["plan_state"]["asked"].count("premise_shown") == 1
        assert sum(e.kind == "premise_shown" for e in repos._events) == 1

    asyncio.run(run())


def test_chat_switch_off():
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    turn = PlanTurn(user_text="おまかせで", now=NOW, weather=rain(DAY), intake_questions=True, intake_voi=False)
    p = asyncio.run(run_plan_day(PlanDayArgs(), turn, Settings(intake_voi=False)))
    assert p.plan_state.intake and "voi" not in p.plan_state.asked


def test_cache_avoids_assembly_and_feasibility_variant(monkeypatch):
    st = initial(date(2026, 1, 15))
    weather = fair(date(2026, 1, 15))
    original = voi.verify.assemble_day
    calls = []

    def assemble(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(voi.verify, "assemble_day", assemble)
    voi.RESULT_CACHE.clear()
    expected = voi.matters(st, "has_car", NOW, weather, D)
    count = len(calls)
    assert 2 <= count <= voi.VOI_MAX_CALLS
    assert voi.matters(st, "has_car", NOW, weather, D) == expected
    assert len(calls) == count
    monkeypatch.setattr(voi, "VOI_MODE", "feasibility")
    assert voi.matters(st, "has_car", NOW, weather, D) == (False, "same_plan")
    monkeypatch.setattr(voi, "VOI_MODE", "any")
    monkeypatch.setattr(voi, "VOI_MAX_CALLS", 1)
    count = len(calls)
    assert voi.matters(st, "has_car", NOW, weather, D) == (True, "cap")
    assert len(calls) == count


def test_environment_switch(monkeypatch):
    monkeypatch.setenv("INTAKE_VOI", "false")
    assert Settings().intake_voi is False


def test_always_offers_counts_and_accessibility_still_explains_count():
    day = DAY
    p = call(initial(day), weather=fair(day))
    assert [o.label for o in p.question.options] == [
        "ひとり",
        "大人2人",
        "大人3人以上",
        "子どもも一緒",
        "75歳以上の方も一緒",
        "車いすの方も一緒",
    ]
    for option in p.question.options[-2:]:
        result = call(p.plan_state, option.action, weather=fair(day))
        assert "premise:party_count" in result.plan_state.asked
        assert result.plan_state.conditions.youngest.status == "confirmed"


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("index", range(4))
def test_explicit_counts_have_no_party_premise(lang, index, monkeypatch):
    original = voi.matters

    def probe(st, key, *args):
        assert key != "party_count"
        return original(st, key, *args)

    monkeypatch.setattr(voi, "matters", probe)
    p = call(initial(), lang=lang)
    assert len(p.question.options) == 6
    assert all(o.answer for o in p.question.options)
    result = call(p.plan_state, p.question.options[index].action, lang)
    assert result.plan_state.conditions.party_size.value == (1, 2, 3, 2)[index]
    assert "premise:party_count" not in result.plan_state.asked


def test_premise_names_default_party_size_when_companions_came_from_words():
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases.planning.write.intake_cards import first_premise

    st = PlanState(intake=True, asked=["voi", "intake_done"])
    st.conditions.youngest.value, st.conditions.youngest.status = "elementary_low", "confirmed"
    st.conditions.effort.status = "default"
    p = PlanPayload(status="ok", plan_state=st)
    before = PlanState(intake=True, asked=["voi"])
    line = first_premise(p, before, None, "ja")
    assert line.startswith("子どもを含めて2人")
    assert "premise_shown" in st.asked
    st2 = PlanState(intake=True, asked=["voi", "intake_done"])
    st2.conditions.party_size.status = "confirmed"
    st2.conditions.has_car.status = st2.conditions.effort.status = "confirmed"
    assert first_premise(PlanPayload(status="ok", plan_state=st2), before, None, "ja") == ""


def test_premise_names_inferred_party_size():
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases.planning.write.intake_cards import first_premise

    st = PlanState(intake=True, asked=["voi", "intake_done"])
    st.conditions.party_size.status = "inferred"
    st.conditions.youngest.value, st.conditions.youngest.status = "elementary_low", "confirmed"
    assert first_premise(
        PlanPayload(status="ok", plan_state=st), PlanState(intake=True, asked=["voi"]), None, "en"
    ).startswith("I planned this for two people including children")
