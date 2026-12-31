"""種類の語（神社・海）は語に当たる体験だけを入れ、候補が複数ある語（カヌー・馬・farm）は聞き返す"""

import pytest

from app.usecases.planning.core.turn_args import EditSpec
from tests.support.plan_edit_support import acts, run
from tests.support.planning_fakes import D


def test_shrine_word_adds_the_shrine_not_another_history_place():
    ops, _, _ = run("神社を入れて", "ja")
    assert [(o.op, o.target) for o in ops] == [("add", "ACT-0802")]
    ops, result, _ = run("温泉を外して神社を入れて", "ja")
    assert [(o.op, o.target) for o in ops] == [("remove", "ACT-1001"), ("add", "ACT-0802")]
    assert "ACT-0809" not in acts(result)
    ops, _, _ = run("add a shrine", "en")
    assert [(o.op, o.target) for o in ops] == [("add", "ACT-0802")]


@pytest.mark.parametrize(
    "text,lang",
    [
        ("海に関するものを入れて", "ja"),
        ("温泉を外して海に関するものを入れて", "ja"),
        ("add something about the sea", "en"),
    ],
)
def test_sea_word_does_not_bring_a_river_experience(text, lang):
    """海は、種類が海水浴の体験だけが当たる（川・海洋センターは当たらない）。どれも時期外なので、聞き返さず理由を言う。"""
    ops, result, _ = run(text, lang)
    assert not any(o.op in ("more", "add") for o in ops) and "ACT-0905" not in acts(result)
    assert result.question is None
    note = result.change_note
    assert all(D.activities[a].name(lang) in note for a in ("ACT-0306", "ACT-0307", "ACT-0308"))
    assert ("入れられません" if lang == "ja" else "can be added this time") in note and D.activities["ACT-0301"].name(
        lang
    ) not in note
    assert "ACT-0306" not in acts(result) and ("ACT-1001" not in acts(result)) == text.startswith("温泉を外して")


def test_broad_words_still_pick_by_the_tag():
    for text in ("温泉を入れて", "温泉を外して水に関するものを入れて", "自然体験を入れて"):
        ops, _, _ = run(text, "ja")
        assert any(o.op == "more" for o in ops), text


@pytest.mark.parametrize(
    "text,lang,word,ids",
    [
        ("馬を入れて", "ja", "馬", ["ACT-0702", "ACT-0703"]),
        ("温泉を外して馬を入れて", "ja", "馬", ["ACT-0702", "ACT-0703"]),
    ],
)
def test_a_word_with_several_candidates_asks_which(text, lang, word, ids):
    _, result, _ = run(text, lang)
    note = result.change_note
    assert word in note and ("見つかりませんでした" not in note and "couldn't find" not in note)
    assert ("どれを入れますか" if lang == "ja" else "Which one should I add") in note
    names = [D.activities[a].name(lang) for a in ids]
    assert all(n in note for n in names)
    q = result.question
    assert q.kind == "edit" and q.key == "wish"
    assert [EditSpec.loads(o.action.value).target for o in q.options] == ids and all(
        o.action.kind == "edit" for o in q.options
    )
    assert "ACT-1001" in acts(result) if text.startswith("馬") else "ACT-1001" not in acts(result)


@pytest.mark.parametrize(
    "text,lang,only",
    [
        ("カヌーを入れて", "ja", "ACT-0301"),
        ("remove the hot spring and add a canoe", "en", "ACT-0301"),
        ("remove the hot spring and add farm", "en", "ACT-0701"),
    ],
)
def test_candidates_that_cannot_be_added_are_not_offered(text, lang, only):
    """押しても入らない候補（時期外・予約期限）は出さない。入れられるのが1つだけなら、複数あるとは言わず、それだけを出す。"""
    _, result, _ = run(text, lang)
    assert [EditSpec.loads(o.action.value).target for o in result.question.options] == [only]
    assert ("どれを入れますか" not in result.change_note) and ("Which one" not in result.change_note)
    assert D.activities[only].name(lang) in result.change_note


def test_a_candidate_already_in_the_plan_is_not_offered():
    _, result, _ = run("川を入れて", "ja")
    assert "ACT-0214" not in [EditSpec.loads(o.action.value).target for o in result.question.options]


def test_yes_is_not_an_answer_to_which_one():
    from app.usecases.planning.read.edit_parse import edit_answer

    _, result, _ = run("カヌーを入れて", "ja")
    assert edit_answer(result, "はい") is None


def test_word_with_no_match_is_still_said():
    _, result, _ = run("温泉を外してクレープ屋を入れて", "ja")
    assert "見つかりませんでした" in result.change_note and result.question is None


@pytest.mark.parametrize("word", ["酒", "島", "町", "社"])
def test_one_character_words_do_not_match_place_names_or_stray_characters(word):
    """1字の語は、種類（subcategory）に入っているときだけ候補にする。酒田・矢島・遊佐町のような地名や名前の一部では当てない。"""
    from app.usecases.planning.read.edit_parse import wish_choices
    from app.usecases.planning.read.edit_request import edit_context
    from tests.support.plan_edit_support import shown_plan, turn_for

    shown, weather = shown_plan("ja")
    ctx = edit_context(shown, turn_for(shown, weather, "x", "ja"))
    assert wish_choices(word, ctx, D) == []


@pytest.mark.parametrize("word", ["sing", "king", "spr", "a", "s", "ing"])
def test_english_endings_s_and_ing_do_not_match_other_words(word):
    """語尾の s・ing は、その語そのものの変化形にだけ当てる（sing・king・spring の語の一部には当てない）。"""
    from app.usecases.planning.read.edit_parse import wish_choices
    from app.usecases.planning.read.edit_request import edit_context
    from tests.support.plan_edit_support import shown_plan, turn_for

    shown, weather = shown_plan("en")
    ctx = edit_context(shown, turn_for(shown, weather, "x", "en"))
    assert wish_choices(word, ctx, D) == []
    from app.usecases.planning.read.edit_parse import _wish_one

    assert _wish_one(word, ctx, D) is None


@pytest.mark.parametrize("answer", ["はい", "お願いします", "それで", "yes", "ok"])
def test_a_bare_yes_to_which_one_does_not_pick_the_first_candidate(answer):
    """「どれを入れますか？」への「はい」は、どれとも決めていない。先頭を黙って入れない。"""
    from app.usecases.planning.run.shown_plan_replies import acceptance_edit_spec

    _, result, _ = run("馬を入れて", "ja")
    assert result.question.key == "wish"
    assert acceptance_edit_spec(result, answer) is None


@pytest.mark.parametrize("text,lang", [("馬を入れて", "ja"), ("カヌーを入れて", "ja"), ("add a farm", "en")])
def test_the_option_of_a_wish_question_adds_that_experience(text, lang):
    """ボタンを押したときの edit action（EditSpec）が、その体験を入れるか、入らない理由を言う（黙って別のものを入れない）。"""
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.run.plan_edit import run_edit
    from tests.support.plan_edit_support import NOW, shown_plan

    shown, weather = shown_plan(lang)
    _, asked, _ = run(text, lang, shown, weather)
    assert asked.question.key == "wish" and asked.question.options
    for option in asked.question.options:
        assert option.action.kind == "edit"
        spec = EditSpec.loads(option.action.value)
        out = run_edit(spec, asked.plan_state, asked, NOW, weather, get_planning_data(), lang).payload
        placed = acts(out)
        assert spec.target in placed or out.change_note, option.label
        assert set(placed) - set(acts(shown)) <= {spec.target}, (option.label, placed)


@pytest.mark.parametrize(
    "answer,target",
    [
        ("ポニー乗馬", "ACT-0702"),
        ("ポニー乗馬で", "ACT-0702"),
        ("乗馬体験", "ACT-0703"),
        ("ゆり高原ホースパークの方", "ACT-0703"),
        ("ポニー乗馬を入れて", "ACT-0702"),
    ],
)
def test_typing_a_candidate_name_picks_that_candidate(answer, target):
    """聞き返しのあと、候補の名前だけを打ったら、その候補を入れる選択として読む。"""
    from app.usecases.dialogue.edit_requested import edit_requested
    from app.usecases.planning.read.edit_parse import edit_answer
    from tests.support.plan_edit_support import shown_plan, turn_for

    shown, weather = shown_plan("ja")
    _, asked, _ = run("馬を入れて", "ja", shown, weather)
    spec = edit_answer(asked, answer)
    assert spec is not None and spec.op == "add" and spec.target == target
    assert edit_requested(turn_for(asked, weather, answer, "ja"))


@pytest.mark.parametrize(
    "text",
    [
        "お昼はどこ？",
        "ありがとう",
        "ポニー乗馬は何時から？",
        "温泉を外して",
        "丸池様の場所を教えて",
        "もう少し減らして",
    ],
)
def test_something_else_after_the_question_is_not_taken_as_an_answer(text):
    """候補名に当たらない発話・候補の名前を挙げた問いは、聞き返しの答えにしない（聞き返しを引きずらない）。"""
    from app.usecases.planning.read.edit_parse import edit_answer
    from tests.support.plan_edit_support import shown_plan

    shown, weather = shown_plan("ja")
    _, asked, _ = run("馬を入れて", "ja", shown, weather)
    assert edit_answer(asked, text) is None
    _, after, _ = run(text, "ja", asked, weather)
    assert after.question is None or after.question.key != "wish"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,answer", [("add a farm", "en", "Tsuchida Farm"), ("馬を入れて", "ja", "ポニー乗馬")]
)
async def test_the_intent_judge_does_not_turn_a_candidate_answer_into_a_question(monkeypatch, text, lang, answer):
    """聞き返しへの候補名の答えを、LLM の意図判定が「質問」に変えない。"""
    from types import SimpleNamespace

    from app.usecases.chat_turn.intent_stage import judge_intent
    from app.usecases.dialogue import intent_router
    from tests.support.plan_edit_support import shown_plan, turn_for

    shown, weather = shown_plan(lang)
    _, asked, _ = run(text, lang, shown, weather)

    async def fake(*a, **k):
        return intent_router.Intent(intent="question", confidence=0.95, preference="none")

    monkeypatch.setattr(intent_router, "classify_intent", fake)
    turn = turn_for(asked, weather, answer, lang)
    ctx = SimpleNamespace(
        turn=turn, settings=SimpleNamespace(intent_llm_enabled=True), preference_keys=[], llm_question=None
    )
    async for _ in judge_intent(ctx):
        pass
    assert ctx.llm_question is False


@pytest.mark.parametrize(
    "text,lang,answer,target",
    [
        ("馬を入れて", "ja", "乗馬体験", "ACT-0703"),
        ("馬を入れて", "ja", "ポニー乗馬", "ACT-0702"),
        ("add a farm", "en", "Tsuchida Farm", "ACT-0701"),
    ],
)
def test_the_edit_tool_runs_the_named_candidate_even_if_the_llm_wrote_another_operation(text, lang, answer, target):
    """edit_plan の強制呼び出しで LLM が別の操作を書いても、聞き返しへの候補名の答えはその候補を入れる操作にする。"""
    from app.usecases.plan_edit_tool import answered_candidate_ops
    from tests.support.plan_edit_support import shown_plan, turn_for

    shown, weather = shown_plan(lang)
    _, asked, _ = run(text, lang, shown, weather)
    ops = answered_candidate_ops(turn_for(asked, weather, answer, lang))
    assert [(o.op, o.target) for o in ops] == [("add", target)]
    assert answered_candidate_ops(turn_for(asked, weather, "ありがとう", lang)) == []
