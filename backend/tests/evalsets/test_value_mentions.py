"""Offline phrase regressions and the no-model pending-values intake path."""

import json
from pathlib import Path

import pytest

from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.apply.preferences import apply_value_words
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.value_mentions import value_mentions
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.pending_answers import pending_values_action
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.records import conversations, snapshot_store, turn_prep
from tests.planning.intake.test_values_flow import DAY, NOW, D, chat
from tests.support.planning_fakes import fair

ITEMS = [
    json.loads(line)
    for line in (Path(__file__).resolve().parents[3] / "eval/stage2/extraction_set.jsonl").read_text().splitlines()
    if line.strip()
]


@pytest.mark.parametrize(
    "item", [i for i in ITEMS if i["id"].startswith("V") and int(i["id"][1:]) < 65], ids=lambda i: i["id"]
)
def test_annotated_phrases(item):
    likes, dislikes = value_mentions(item["text"], item.get("lang", "ja"), broad=True)
    got = {(v, p) for p, vs in [("like", likes), ("dislike", dislikes)] for v in vs}
    gold = {tuple(x) for x in item["gold"]["values"]}
    optional = {tuple(x) for x in item.get("optional", {}).get("values", [])}
    # The literal pace wish is deliberately excluded from value_mentions.
    if item["id"] == "V003":
        gold.remove(("move", "like"))
    assert gold <= got <= gold | optional


@pytest.mark.parametrize(
    "text,expected",
    [
        ("ゆっくり歩きたい", ([], [])),
        ("しっかり歩きたい", ([], [])),
        ("体を動かしたい", ([], [])),
        ("景色を眺めたくない", ([], ["view"])),
        ("学ぶのは苦手", ([], ["learn"])),
        ("Don't relax; learn instead", (["learn"], ["rest"])),
        ("I hate relaxing, but I want stunning views", (["view"], ["rest"])),
    ],
)
def test_polarity_and_pace(text, expected):
    assert value_mentions(text) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text,choice",
    [
        ("ja", "ぼーっとして写真を撮りたい", "rest,view"),
        ("en", "Stunning views and chill", "view,rest"),
        ("ja", "おまかせで", "omakase"),
        ("en", "Surprise me", "omakase"),
        ("ja", "のんびりは嫌、歴史を学びたい", "learn"),
    ],
)
async def test_typed_answer_no_llm_and_transcript(monkeypatch, lang, text, choice):
    from app.usecases import chat_turn
    from app.usecases.chat_turn import agent_graph, llm_factory

    def forbidden(*args, **kwargs):
        raise AssertionError("Recognized answer must not construct or call an LLM")

    monkeypatch.setattr(agent_graph, "build_graph", forbidden)
    monkeypatch.setattr(llm_factory, "build_llm", forbidden)
    repos = MemoryRepos()
    user = await repos.create_user("typed-values", "Test", lang)
    conv = await repos.create_conversation(user.id, "Test")
    shown = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            user_text="鳥海山に行きたい",
            now=NOW,
            weather=fair(DAY),
            intake_questions=True,
            offer_options=True,
            lang=lang,
        ),
    )
    await snapshot_store.save_snapshot(repos, user.id, conv.id, shown, "chat", None, None)
    prep = await turn_prep.prepare_turn(repos, user, conv.id, text, NOW)
    turn = PlanTurn(
        plan_payload=prep.plan_payload,
        plan_state=prep.plan_state,
        user_text=text,
        lang=lang,
        now=NOW,
        weather=fair(DAY),
    )
    expected_state = prep.plan_state.model_copy(deep=True)
    apply_value_words(expected_state, [], value_mentions(text, lang, broad=True)[1], source="text")
    expected = plan(
        expected_state, NOW, fair(DAY), PlanAction(kind="set_condition", key="values", value=choice), data=D, lang=lang
    )
    events = [e async for e in stream_chat_turn(prep.messages, plan_turn=turn)]
    assert [e["event"] for e in events] == ["plan", "token", "done"]
    payload = PlanPayload.model_validate(events[0]["data"])
    assert payload.status == expected.status == "need_experience"
    assert payload.question == expected.question
    assert payload.plan_state.chosen_values == expected.plan_state.chosen_values
    if "嫌" in text:
        assert payload.plan_state.values["rest"].mean < 0
    await turn_prep.record_plan(repos, prep, payload, "chat")
    await turn_prep.record_answer(repos, prep, events[1]["data"]["text"], {})
    messages = await repos.list_messages(conv.id)
    assert [m.role for m in messages] == ["assistant", "user", "assistant"]
    assert messages[1].content == text
    assert messages[2].content == payload.question.text


@pytest.mark.parametrize("text", ["混んでいるのは嫌", "景色という言葉の意味は何ですか？", "のんびりしたくない"])
def test_unrecognized_or_dislike_only_does_not_skip_question(text):
    assert pending_values_action(PlanTurn(plan_payload=chat(), user_text=text)) is None


@pytest.mark.parametrize(
    "text",
    [
        "景色を楽しみたい。明日行きます",
        "景色と写真、午前中で",
        "景色を楽しみたい、二人で",
        "景色が好き。子どもも一緒",
        "景色と犬連れ",
        "景色と車椅子",
        "写真を撮りたい。元滝伏流水へ",
        "のんびり、標高は？",
        "Scenery and relaxation tomorrow",
        "Views at ten in the morning",
        "Views for two adults",
        "Views with my parents",
        "Views with children",
        "Views, no car",
        "Views with a pet",
        "Views with a wheelchair",
        "Views; what are the opening hours?",
        "Views at 10",
        "Surprise me tomorrow",
        "景色" * 81,  # 「のんびり、由来を知りたい」は価値の答え（知りたい は問いではない）として近道へ
    ],
)
@pytest.mark.asyncio
async def test_mixed_value_answer_reaches_llm_path(monkeypatch, text):
    from app.usecases import chat_turn
    from app.usecases.chat_turn import agent_graph, llm_factory

    class ReachedGraph(Exception):
        pass

    def reached(*args, **kwargs):
        raise ReachedGraph

    monkeypatch.setattr(agent_graph, "build_graph", reached)
    shown = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(user_text="鳥海山に行きたい", now=NOW, weather=fair(DAY), intake_questions=True, offer_options=True),
    )
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW)
    assert pending_values_action(turn) is None
    with pytest.raises(ReachedGraph):
        async for _ in stream_chat_turn([], plan_turn=turn):
            pass


def test_named_activity_blocks_shortcut():
    title = next(a.title for a in D.activities.values() if len(a.title) >= 2)
    assert pending_values_action(PlanTurn(plan_payload=chat(), user_text=f"景色と{title}", now=NOW)) is None


@pytest.mark.parametrize(
    "text,noun,value",
    [
        ("来週の土曜、本荘のほうで神社を見たい", "神社", "local"),
        ("今度の土曜、紅葉を見ながら森の中を歩きたい", "紅葉", "view"),
        ("10月25日、彼女と2人でカヌーに乗りたい", "カヌー", "move"),
        ("花を見たい", "花", "view"),
        ("登山に行きたい", "登山", "move"),
        ("自転車で行く", "自転車", "move"),
        ("歴史のある場所に行きたい", "歴史", "learn"),
        ("I want to visit a shrine", "shrine", "local"),
        ("I want to take photos", "photos", "view"),
        ("I want to go hiking", "hiking", "move"),
        ("A quiet place", "quiet", "rest"),
    ],
)
def test_topics_require_values_answer_context(text, noun, value):
    assert value_mentions(text) == ([], [])
    assert value_mentions(noun, broad=True) == ([value], [])
    action = pending_values_action(PlanTurn(plan_payload=chat(), user_text=noun))
    assert action is not None and action.value == value  # 自転車 の「車」は車の条件ではない


@pytest.mark.parametrize("broad", [False, True])
@pytest.mark.parametrize(
    "text,expected",
    [
        ("のんびりしたくない", ([], ["rest"])),
        ("景色を眺めたくない", ([], ["view"])),
        ("疲れるのは嫌", ([], ["move"])),
        ("nothing too strenuous", ([], ["move"])),
    ],
)
def test_both_tiers_preserve_negation_and_strain(broad, text, expected):
    assert value_mentions(text, broad=broad) == expected


@pytest.mark.parametrize(
    "text,value",
    [
        ("神社は嫌", "local"),
        ("写真は苦手", "view"),
        ("I hate hiking", "move"),
        ("history is not for me", "learn"),
    ],
)
def test_broad_topic_negation(text, value):
    assert value_mentions(text) == ([], [])
    assert value_mentions(text, broad=True) == ([], [value])


@pytest.mark.parametrize(
    "text,ok",
    [
        ("神社の由来を知りたい", True),
        ("のどかな時間を過ごしたいです", True),
        ("鳥海山の歴史を知りたいです", True),
        ("鳥海山でしかできないことをやりたい", True),
        ("鳥海山の標高を教えてください", False),
        ("山頂の標高は？", False),
        ("元滝伏流水に行きたい", False),
        ("明日2人で", False),
        ("What does scenery mean?", False),
    ],
)
def test_values_answer_guard_treats_wishes_as_answers(text, ok):
    from app.usecases.planning.run.pending_answers import pending_values_answer_guard

    assert pending_values_answer_guard(PlanTurn(plan_payload=chat(), user_text=text)) is ok
