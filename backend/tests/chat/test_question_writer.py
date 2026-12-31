"""問いの生成はモデルを使わず、候補と偽応答で検証する。"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.settings import Settings, get_settings
from app.schemas.plan import (
    PlanAction,
    PlanPayload,
    PlanState,
    PlanTraceRow,
    Question,
    QuestionCandidate,
    QuestionOption,
)
from app.usecases.answers.thought import plan_thought
from app.usecases.dialogue.question_writer import choose_and_phrase, finalize_question, verify, writer_prompt
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.request_kind import stop_questions_requested
from app.usecases.planning.run.pending_answers import pending_intake_action
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day


def candidate(lang="ja", **updates):
    c = QuestionCandidate(
        id="rain",
        key="rain",
        why="雨の予報です" if lang == "ja" else "rain is forecast",
        topic="屋内中心にするか" if lang == "ja" else "whether to stay indoors",
        facts=["雨" if lang == "ja" else "rain"],
        text="雨の予報なので、屋内中心にしますか？"
        if lang == "ja"
        else "Rain is forecast, so would you prefer indoors?",
        options=[
            QuestionOption(label=x, action=PlanAction(kind="set_condition", key="weather_mode", value=v))
            for x, v in [("屋内", "rain"), ("外", "fair")]
        ],
    )
    return c.model_copy(update=updates)


def payload(*candidates):
    cs = list(candidates) or [candidate()]
    c = cs[0]
    return PlanPayload(
        status="need_question",
        plan_state=PlanState(intake=True),
        question_candidates=cs,
        question=Question(key=c.key, text=c.text, options=c.options, candidate_id=c.id, lead=""),
    )


class Fake:
    def __init__(self, obj=None, raw=None, delay=0):
        self.raw = raw if raw is not None else json.dumps(obj, ensure_ascii=False)
        self.delay = delay

    async def ainvoke(self, messages):
        await asyncio.sleep(self.delay)
        return SimpleNamespace(content=self.raw)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_good(lang):
    c = candidate(lang)
    assert verify(c, c.text, lang, None, []) is None


@pytest.mark.parametrize(
    "text,reason",
    [
        ("屋内中心にしますか？", "missing_fact"),
        ("雨なので3時間にしますか？", "number"),
        ("雨なので推定で組みますか？", "guessing"),
        ("雨です。屋内です。どうしますか？", "shape"),
        ("雨なので屋内と外のどちらですか？", "options"),
        ("雨なのでindoorにしますか？", "language"),
        ("雨なので屋内にします。", "shape"),
        ("", "empty"),
        ("雨" * 111 + "？", "shape"),
    ],
)
def test_rejected(text, reason):
    assert verify(candidate(), text, "ja", None, []) == reason


def test_new_name_other_fact_and_language():
    data = SimpleNamespace(activities={"a": SimpleNamespace(title="新しい体験")}, sites={}, areas={"a": "未知の地域"})
    assert verify(candidate(), "雨なので新しい体験にしますか？", "ja", data, []) == "name"
    assert verify(candidate(), "雨なので未知の地域にしますか？", "ja", data, []) == "name"
    other = candidate(id="peak", facts=["紅葉"])
    assert verify(candidate(), "雨なので紅葉を見ますか？", "ja", None, [other]) == "other_fact"
    assert verify(candidate("en"), "Rainですか?", "en", None, []) == "language"
    assert (
        verify(
            candidate(facts=["70%"], text="降水確率70%です。屋内にしますか？"),
            "降水確率７０%です。屋内にしますか？",
            "ja",
            None,
            [],
        )
        is None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "obj,raw,reason",
    [({"id": "bad", "question": "雨ですか？"}, None, "id"), (None, "broken", "json"), ({"id": "none"}, None, "id")],
)
async def test_bad_reply(obj, raw, reason):
    p = payload(candidate(kind="feasibility"))
    r = await choose_and_phrase(p, Fake(obj, raw), "ja", timeout=1, temperature=0.7)
    assert r.by == "fallback" and r.reason == reason and r.text == p.question.text


@pytest.mark.asyncio
async def test_timeout():
    r = await choose_and_phrase(payload(), Fake({}, delay=0.03), "ja", timeout=0.001, temperature=0.7)
    assert r.reason == "timeout"


@pytest.mark.asyncio
async def test_switch(monkeypatch):
    from app.usecases.planning.write import situational

    p = payload(candidate(), candidate(id="rain2"))
    called = []
    original = situational.apply_choice

    def switch(p, id):
        called.append(id)
        return original(p, id)

    monkeypatch.setattr(situational, "apply_choice", switch)

    async def replan(st):
        raise AssertionError("再計画は不要")

    result, log = await finalize_question(
        p,
        settings=Settings(question_writer=True),
        lang="ja",
        replan=replan,
        llm=Fake({"id": "rain2", "question": "雨の予報なので、屋内中心で組みますか？"}),
    )
    assert called == ["rain2"] and result.question.candidate_id == "rain2"
    assert log["chosen"] == {"id": "rain2", "by": "llm"}
    assert result.__pydantic_private__["_question_writer_log"] == log
    assert "_question_writer_log" not in result.model_dump_json()


@pytest.mark.asyncio
async def test_model_cannot_skip_questions():
    """「今組む」はモデルに選ばせない（実モデルで4割が雨の問いも飛ばした）。止めるのは利用者の「もう組んで」だけ。"""

    async def replan(st):
        raise AssertionError("再計画しない")

    p, log = await finalize_question(
        payload(), settings=Settings(question_writer=True), lang="ja", replan=replan, llm=Fake({"id": "none"})
    )
    assert (
        p.status == "need_question"
        and log["chosen"] == {"id": p.question.candidate_id, "by": "fallback"}
        and log["reason"] == "id"
    )


def test_prompt_has_no_example_and_known_words_are_allowed():
    from app.usecases.dialogue.question_writer import writer_prompt

    p = payload()
    assert p.question_candidates[0].text not in writer_prompt(p, "ja")
    c = candidate()
    known = {"chosen_experience": "元滝伏流水"}
    assert (
        verify(
            c,
            "雨なので、元滝伏流水のほかは屋内中心にしますか？",
            "ja",
            SimpleNamespace(activities={"a": SimpleNamespace(title="元滝伏流水")}, sites={}, areas={}),
            [],
            known,
        )
        is None
    )
    assert (
        verify(
            c,
            "雨なので、元滝伏流水のほかは屋内中心にしますか？",
            "ja",
            SimpleNamespace(activities={"a": SimpleNamespace(title="元滝伏流水")}, sites={}, areas={}),
            [],
        )
        == "name"
    )


@pytest.mark.parametrize(
    "text,index",
    [("はい", 0), ("お願いします", 0), ("sure", 0), ("いいえ", 1), ("no", 1), ("屋内で", 0), ("outside please", 1)],
)
def test_short_answers(text, index):
    p = payload()
    assert pending_intake_action(p, text) == p.question.options[index].action
    assert pending_intake_action(p, "別の日に行きたいです") is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("もう組んで", True),
        ("もう作ってください", True),
        ("just build it", True),
        ("stop asking", True),
        ("plan it now", True),
        ("もう少し組んでほしい", False),
        ("I like planning", False),
    ],
)
def test_stop_regex(text, expected):
    assert stop_questions_requested(text) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,key,kind",
    [
        ("need_date", None, None),
        ("need_time", None, None),
        ("need_question", "stay", None),
        ("need_question", "origin", None),
        ("need_question", "party", None),
        ("need_question", "booking", "feasibility"),
    ],
)
async def test_stop_keeps_prerequisites(monkeypatch, status, key, kind):
    p = payload(candidate(key=key or "rain", kind=kind or "preference"))
    p.status = status
    if not key:
        p.question = None
    calls = []

    async def build(st, action=None, **kwargs):
        calls.append(action)
        assert "q:stop" in st.asked
        return p.model_copy(update={"plan_state": st})

    for name in ("run.pending_answers", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.build_plan", build)
    result = await answer_pending_intake(
        PlanTurn(plan_payload=p, user_text="もう組んで"), Settings(question_writer=False)
    )
    assert result.status == status and calls == [None]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_thought(lang, monkeypatch):
    from app.usecases.planning.write import situational

    c = candidate(lang)
    p = payload(c)
    trace = [PlanTraceRow(key="plan")]
    data = SimpleNamespace(activities={}, sites={})
    question = plan_thought(p, None, trace, data, lang)
    assert c.why.removesuffix("です") in question and c.topic in question
    monkeypatch.setattr(situational, "answered_topics", lambda st: [(c.why, c.topic)])
    p.status = "ok"
    text = plan_thought(p, None, trace, data, lang)
    assert text.startswith("Since rain is forecast, I asked" if lang == "en" else "雨の予報だったので、")
    if lang == "en":
        import re

        assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text)


def test_prompt_budget():
    transformers = pytest.importorskip("transformers")
    try:
        tok = transformers.AutoTokenizer.from_pretrained(get_settings().vllm_model, local_files_only=True)
    except OSError as e:
        pytest.skip(f"tokenizer not cached: {e}")
    for lang in ("ja", "en"):
        prompt = writer_prompt(payload(*(candidate(lang, id=f"q{i}") for i in range(4))), lang)
        assert len(tok(prompt, add_special_tokens=False)["input_ids"]) <= 450


@pytest.mark.asyncio
async def test_previous_conversation_activities_and_events():
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.dialogue.question_writer import plan_event_data
    from app.usecases.records import conversations, plan_action, snapshot_store, turn_prep

    repos = MemoryRepos()
    user = await repos.create_user("writer-test", "Writer", "ja")
    other = await repos.create_conversation(user.id, "前回")
    await repos.add_snapshot(
        other.id, {"status": "ok", "slots": [{"activity_id": f"a{i}"} for i in range(15)]}, {}, None, "plan", None
    )
    current = await repos.create_conversation(user.id, "今回")
    assert await turn_prep.previous_activities(repos, user.id, current.id) == [f"a{i}" for i in range(12)]
    p = payload()

    async def replan(st):
        return p

    p, log = await finalize_question(p, settings=Settings(question_writer=False), lang="ja", replan=replan)
    data = plan_event_data(p)
    private = data.pop("_question_writer_log")
    restored = PlanPayload.model_validate(data)
    restored.__pydantic_private__ = {"_question_writer_log": private}
    await snapshot_store.save_snapshot(repos, user.id, current.id, restored, "chat", None, None)
    events = {e.kind: e.data for e in repos._events}
    assert events["question_candidates"] == {"ids": ["rain"], "kinds": ["preference"]}
    assert events["question_chosen"] == {"id": "rain", "by": "fallback"}
    assert events["question_text"] == {"text": p.question.text, "reason": "disabled"}
    assert "_question_writer_log" not in (await repos.latest_snapshot(current.id)).payload


def test_question_sequence_never_repeats(monkeypatch):
    from app.usecases.planning.write import situational

    state = PlanState(intake=True, asked=["voi", "agentq"])
    candidates = [
        candidate(id="booking:first", key="booking", kind="feasibility"),
        candidate(id="booking:second", key="booking", kind="feasibility"),
    ]
    monkeypatch.setattr(
        situational, "build_candidates", lambda st, ctx, lang: [c for c in candidates if f"q:{c.id}" not in st.asked]
    )
    seen = []
    for _ in range(3):
        result = situational.next_question(state, None)
        if result is None:
            break
        question, offered = result
        seen.append(question.candidate_id)
    assert len(seen) == len(set(seen)) == 2


@pytest.mark.asyncio
async def test_plan_action_finalizes_before_save(monkeypatch):
    from datetime import datetime

    from app.crud.repos_memory import MemoryRepos
    from app.usecases.backends import llm_pool
    from app.usecases.planning.core.dates import JST
    from app.usecases.records import plan_action

    repos = MemoryRepos()
    user = await repos.create_user("plan-writer", "Writer", "en")
    conv = await repos.create_conversation(user.id, "Trip")
    c = candidate("en")
    p = payload(c)
    calls = []

    async def build(st, action=None, **kwargs):
        calls.append(st)
        p.plan_state = st
        return p

    monkeypatch.setattr(plan_action, "build_plan", build)
    monkeypatch.setattr(
        llm_pool,
        "build_writer_llm",
        lambda s: Fake({"id": c.id, "question": "Rain is forecast, so shall we stay indoors?"}),
    )
    await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        None,
        now=datetime(2026, 10, 27, 8, tzinfo=JST),
        settings=Settings(question_writer=True),
        lang="en",
    )
    snap = await repos.latest_snapshot(conv.id)
    assert snap.payload["question"]["text"] == "Rain is forecast, so shall we stay indoors?"
    assert "agentq" in snap.payload["plan_state"]["asked"]
    assert any(e.kind == "question_chosen" and e.data["by"] == "llm" for e in repos._events)


@pytest.mark.asyncio
async def test_chat_answers_finalize_final_payload(monkeypatch):
    from app.schemas.plan import QuestionOption
    from app.usecases.backends import llm_pool

    p = payload()
    c = candidate(id="next", key="peak")
    next_payload = payload(c)

    async def build(st, action=None, **kwargs):
        return next_payload

    for name in ("run.pending_answers", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.build_plan", build)
    monkeypatch.setattr(
        llm_pool, "build_writer_llm", lambda s: Fake({"id": "next", "question": "雨の予報なので、屋内中心にしますか？"})
    )
    turn = PlanTurn(plan_payload=p, user_text="はい")
    result = await answer_pending_intake(turn, Settings(question_writer=True))
    assert result is turn.payloads[-1]
    assert result.__pydantic_private__["_question_writer_log"]["chosen"]["by"] == "llm"


@pytest.mark.asyncio
async def test_model_error_falls_back():
    class Broken:
        async def ainvoke(self, messages):
            raise RuntimeError("失敗")

    result = await choose_and_phrase(payload(), Broken(), "ja", timeout=1, temperature=0.7)
    assert result.reason == "error" and result.by == "fallback"


@pytest.mark.asyncio
async def test_lead_has_one_space():
    p = payload(candidate("en"))
    p.question.lead = "Understood. "

    async def replan(st):
        raise AssertionError("再計画は不要")

    p, log = await finalize_question(
        p,
        settings=Settings(question_writer=True),
        lang="en",
        replan=replan,
        llm=Fake({"id": "rain", "question": "Rain is forecast, so shall we stay indoors?"}),
    )
    assert p.question.text == "Understood. Rain is forecast, so shall we stay indoors?"


@pytest.mark.asyncio
async def test_run_plan_day_keeps_candidate_question_when_disabled(monkeypatch):
    from tests.support.planning_fakes import NOW, fair, state

    st = state(NOW.date(), start_time=600, end_time=1000)
    st.intake = True
    st.asked = ["voi", "agentq", "experience", "values", "party"]
    c = candidate()
    p = payload(c)
    p.plan_state = st

    def engine(state, *args, **kwargs):
        p.plan_state = state
        return p

    for name in ("run.pending_answers", "run.shown_plan_stages", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.plan", engine)
    turn = PlanTurn(plan_state=st, weather=fair(NOW.date()), now=NOW, user_text="組んでください", intake_questions=True)
    result = await run_plan_day(PlanDayArgs(), turn, Settings(question_writer=False))
    assert result.question.text.endswith(c.text)
    assert result is turn.payloads[-1]


@pytest.mark.asyncio
async def test_chat_save_records_log_without_exposing_it(monkeypatch):
    from datetime import datetime

    from app.crud.repos_memory import MemoryRepos
    from app.routers import chat as router
    from app.usecases.dialogue.question_writer import plan_event_data
    from app.usecases.planning.core.dates import JST
    from app.usecases.records import conversations, plan_action, snapshot_store, turn_prep

    repos = MemoryRepos()
    user = await repos.create_user("chat-writer", "Writer", "ja")
    prep = await turn_prep.prepare_turn(repos, user, None, "組んでください", datetime(2026, 10, 27, 8, tzinfo=JST))
    p = payload()

    async def replan(st):
        return p

    p, log = await finalize_question(p, settings=Settings(question_writer=False), lang="ja", replan=replan)

    async def stream(*args, **kwargs):
        yield {"event": "plan", "data": plan_event_data(p)}
        yield {"event": "done", "data": {"finish_reason": "stop"}}

    monkeypatch.setattr(router, "stream_chat_turn", stream)
    response = "".join([chunk async for chunk in router._sse_stream(repos, prep, Settings(question_writer=False))])
    assert "_question_writer_log" not in response
    assert "event: error" not in response
    assert any(e.kind == "question_text" and e.data["reason"] == "disabled" for e in repos._events)


@pytest.mark.parametrize(
    "key,text,index",
    [
        ("peak", "優先してください", 0),
        ("booking", "予約して行きます", 0),
        ("bear", "避けてください", 1),
        ("walk", "短くしてください", 0),
        ("repeat", "別の場所で", 0),
        ("has_car", "車なしです", 1),
        ("effort", "しっかり歩きたい", 2),
    ],
)
def test_explicit_key_words(key, text, index):
    c = candidate(key=key)
    c.options = [
        QuestionOption(label=f"Choice {i}", action=PlanAction(kind="set_condition", key="effort", value=v))
        for i, v in enumerate(("easy", "moderate", "active"))
    ]
    p = payload(c)
    assert pending_intake_action(p, text) == c.options[index].action


@pytest.mark.asyncio
async def test_stop_event_is_recorded_once():
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records.snapshot_store import save_snapshot

    repos = MemoryRepos()
    user = await repos.create_user("stop-writer", "Writer", "ja")
    conv = await repos.create_conversation(user.id, "旅")
    p = payload()
    p.plan_state.asked = ["agentq_stop_requested", "q:stop"]
    await save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
    await save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
    assert [e.data for e in repos._events if e.kind == "question_stop"] == [{}]


@pytest.mark.asyncio
async def test_stop_only_during_intake():
    p = payload()
    p.plan_state.intake = False
    assert (
        await answer_pending_intake(PlanTurn(plan_payload=p, user_text="もう組んで"), Settings(question_writer=False))
        is None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("lang", ["ja", "en"])
async def test_final_question_shape_includes_lead(enabled, lang):
    from app.usecases.dialogue.question_writer import question_shape

    c = candidate(lang)
    p = payload(c)
    p.question.lead = (
        "承知しました。大切にしたいことを確認しました。" * 4
        if lang == "ja"
        else "I understand. Thank you for sharing your preferences. " * 5
    )

    async def replan(st):
        raise AssertionError("再計画は不要")

    out, _ = await finalize_question(
        p,
        settings=Settings(question_writer=enabled),
        lang=lang,
        replan=replan,
        llm=Fake({"id": c.id, "question": c.text}),
    )
    assert out.question.text == c.text
    assert question_shape(out.question.text, lang)


@pytest.mark.asyncio
async def test_verbose_rain_question_falls_back():
    from app.usecases.dialogue.question_writer import question_shape

    c = candidate(facts=["10月31日（土）", "60%"])
    c.text = "10月31日（土）は雨の予報（降水確率60%）です。屋内中心にしますか？"
    p = payload(c)
    p.question.lead = "ありがとうございます。"
    verbose = "ご希望を踏まえると、10月31日（土）は雨の予報（降水確率60%）ですので、天候による影響を避けつつ、一人ひとりの希望や体力に合わせて、ご同行の皆さまもゆっくりと無理なく過ごせる計画を考えることが一番大切だと考えます。どちらを希望されますか？"

    async def replan(st):
        raise AssertionError("再計画は不要")

    out, log = await finalize_question(
        p,
        settings=Settings(question_writer=True),
        lang="ja",
        replan=replan,
        llm=Fake({"id": c.id, "question": verbose}),
    )
    assert question_shape(out.question.text, "ja")
    assert log["chosen"]["by"] == "fallback"
