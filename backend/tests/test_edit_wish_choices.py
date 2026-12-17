"""種類の語（神社・海）は語に当たる体験だけを入れ、候補が複数ある語（カヌー・馬・farm）は聞き返す（プランの編集に残っていた粗 2・3）。"""
import pytest
from edit5_support import D, acts, run

from app.usecases.planning.core.turn_args import EditSpec

# --- 2. 種類の語は、語に当たる体験だけ -----------------------------------------------------------

def test_shrine_word_adds_the_shrine_not_another_history_place():
    ops, _, _ = run('神社を入れて', 'ja')
    assert [(o.op, o.target) for o in ops] == [('add', 'ACT-0802')]
    ops, result, _ = run('温泉を外して神社を入れて', 'ja')
    assert [(o.op, o.target) for o in ops] == [('remove', 'ACT-1001'), ('add', 'ACT-0802')]
    assert 'ACT-0809' not in acts(result)
    ops, _, _ = run('add a shrine', 'en')
    assert [(o.op, o.target) for o in ops] == [('add', 'ACT-0802')]


@pytest.mark.parametrize('text,lang', [('海に関するものを入れて', 'ja'), ('温泉を外して海に関するものを入れて', 'ja'), ('add something about the sea', 'en')])
def test_sea_word_does_not_bring_a_river_experience(text, lang):
    ops, result, _ = run(text, lang)
    assert not any(o.op in ('more', 'add') for o in ops) and 'ACT-0905' not in acts(result)
    assert [o.action.value for o in result.question.options] == [EditSpec(op='add', target=a).dumps() for a in ('ACT-0306', 'ACT-0307', 'ACT-0308')]


def test_broad_words_still_pick_by_the_tag():
    for text in ('温泉を入れて', '温泉を外して水に関するものを入れて', '自然体験を入れて'):
        ops, _, _ = run(text, 'ja')
        assert any(o.op == 'more' for o in ops), text



# --- 3. 候補が複数ある語は聞き返す ---------------------------------------------------------------

@pytest.mark.parametrize('text,lang,word,ids', [
    ('カヌーを入れて', 'ja', 'カヌー', ['ACT-0301', 'ACT-0303', 'ACT-0304']),
    ('温泉を外してカヌーを入れて', 'ja', 'カヌー', ['ACT-0301', 'ACT-0303', 'ACT-0304']),
    ('温泉を外して馬を入れて', 'ja', '馬', ['ACT-0702', 'ACT-0703']),
    ('remove the hot spring and add a canoe', 'en', 'canoe', ['ACT-0301', 'ACT-0303', 'ACT-0304']),
    ('remove the hot spring and add farm', 'en', 'farm', ['ACT-0701', 'ACT-0704', 'ACT-0705']),
])
def test_a_word_with_several_candidates_asks_which(text, lang, word, ids):
    _, result, _ = run(text, lang)
    note = result.change_note
    assert word in note and ('見つかりませんでした' not in note and "couldn't find" not in note)
    assert ('どれを入れますか' if lang == 'ja' else 'Which one should I add') in note
    names = [D.activities[a].name(lang) for a in ids]
    assert all(n in note for n in names)
    q = result.question
    assert q.kind == 'edit' and q.key == 'wish'
    assert [EditSpec.loads(o.action.value).target for o in q.options] == ids and all(o.action.kind == 'edit' for o in q.options)
    assert 'ACT-1001' in acts(result) if text.startswith('カヌー') else 'ACT-1001' not in acts(result)


def test_yes_is_not_an_answer_to_which_one():
    from app.usecases.planning.read.edit_parse import edit_answer
    _, result, _ = run('カヌーを入れて', 'ja')
    assert edit_answer(result, 'はい') is None


def test_word_with_no_match_is_still_said():
    _, result, _ = run('温泉を外してクレープ屋を入れて', 'ja')
    assert '見つかりませんでした' in result.change_note and result.question is None




@pytest.mark.parametrize('word', ['酒', '島', '町', '社'])
def test_one_character_words_do_not_match_place_names_or_stray_characters(word):
    """1字の語は、種類（subcategory）に入っているときだけ候補にする。酒田・矢島・遊佐町のような地名や名前の一部では当てない。"""
    from edit5_support import shown_plan, turn_for

    from app.usecases.planning.read.edit_parse import wish_choices
    from app.usecases.planning.read.edit_request import edit_context
    shown, weather = shown_plan('ja')
    ctx = edit_context(shown, turn_for(shown, weather, 'x', 'ja'))
    assert wish_choices(word, ctx, D) == []


@pytest.mark.parametrize('word', ['sing', 'king', 'spr', 'a', 's', 'ing'])
def test_english_endings_s_and_ing_do_not_match_other_words(word):
    """語尾の s・ing は、その語そのものの変化形にだけ当てる（sing・king・spring の語の一部には当てない）。"""
    from edit5_support import shown_plan, turn_for

    from app.usecases.planning.read.edit_parse import wish_choices
    from app.usecases.planning.read.edit_request import edit_context
    shown, weather = shown_plan('en')
    ctx = edit_context(shown, turn_for(shown, weather, 'x', 'en'))
    assert wish_choices(word, ctx, D) == []
    from app.usecases.planning.read.edit_parse import _wish_one
    assert _wish_one(word, ctx, D) is None


@pytest.mark.parametrize('answer', ['はい', 'お願いします', 'それで', 'yes', 'ok'])
def test_a_bare_yes_to_which_one_does_not_pick_the_first_candidate(answer):
    """「どれを入れますか？」への「はい」は、どれとも決めていない。先頭を黙って入れない。"""
    from app.usecases.planning.run.shown_plan_replies import acceptance_edit_spec
    _, result, _ = run('馬を入れて', 'ja')
    assert result.question.key == 'wish'
    assert acceptance_edit_spec(result, answer) is None


@pytest.mark.parametrize('text,lang', [('馬を入れて', 'ja'), ('add a farm', 'en'), ('カヌーを入れて', 'ja')])
def test_the_option_of_a_wish_question_adds_that_experience(text, lang):
    """ボタンを押したときの edit action（EditSpec）が、その体験を入れるか、入らない理由を言う（黙って別のものを入れない）。"""
    from edit5_support import NOW, shown_plan

    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.run.plan_edit import run_edit
    shown, weather = shown_plan(lang)
    _, asked, _ = run(text, lang, shown, weather)
    assert asked.question.key == 'wish' and len(asked.question.options) >= 2
    for option in asked.question.options:
        assert option.action.kind == 'edit'
        spec = EditSpec.loads(option.action.value)
        out = run_edit(spec, asked.plan_state, asked, NOW, weather, get_planning_data(), lang).payload
        placed = acts(out)
        assert spec.target in placed or out.change_note, option.label
        assert set(placed) - set(acts(shown)) <= {spec.target}, (option.label, placed)
