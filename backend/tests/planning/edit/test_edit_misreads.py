"""編集の依頼ではない発話（質問・条件・感想・否定の否定）を、外す・入れる・戻すと読まない。"""

import pytest

from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.planning.read.edit_request import ops_from_text
from tests.support.plan_edit_support import acts, run, shown_plan, turn_for

NOT_AN_EDIT = [
    # 質問
    ("ja", "温泉はいらないかな？"),
    ("ja", "温泉って要らない人もいますか"),
    ("en", "Is there no hot spring nearby?"),
    ("ja", "温泉は不要かどうか教えて"),
    ("ja", "温泉に行かない人もいる？"),
    ("ja", "温泉のキャンセル料は？"),
    ("ja", "温泉の予約をキャンセルしたら？"),
    ("ja", "温泉に行かないとどうなる？"),
    ("en", "If I skip the hot spring, what happens?"),
    ("en", "What if I drop the hot spring?"),
    ("en", "Do I need a reservation for the hot spring?"),
    ("en", "Do I not need to book the hot spring?"),
    # 条件・ほかの人の話
    ("ja", "子どもは温泉が苦手"),
    ("ja", "子どもは温泉に行かない"),
    ("ja", "雨なら温泉には行かない"),
    ("en", "I won't go to the hot spring if it rains"),
    ("en", "I don't want to drive much"),
    ("en", "I don't need a guide"),
    ("en", "no hot spring crowds please"),
    # 否定の否定
    ("ja", "温泉はいらないとは言ってない"),
    ("ja", "温泉が要らないわけではない"),
    ("ja", "温泉は行かなくてもいいわけじゃない"),
    ("ja", "温泉を外したくない"),
    ("ja", "温泉は外したくないです"),
    ("ja", "温泉をやめたくない"),
    ("en", "I don't need to skip the hot spring"),
    ("en", "I don't want to drop the hot spring"),
    ("en", "I wouldn't want to skip the hot spring"),
    # 感想・別の話
    ("ja", "雨はいらないなあ"),
    ("ja", "予約はいらないですか"),
    ("ja", "駐車場代はいらない？"),
    ("en", "no problem"),
    ("en", "no rush"),
    ("en", "no walking too long"),
    ("en", "no stairs"),
    # 残す
    ("ja", "温泉の代わりはいらない"),
    ("en", "Do people skip the hot spring?"),
    ("en", "I don't want to skip the hot spring"),
    ("en", "Please don't remove anything"),
    ("ja", "温泉は残して"),
    ("ja", "温泉は残しておいて"),
    ("en", "keep the hot spring"),
    ("en", "Please keep the hot spring in"),
    ("en", "actually keep the hot spring"),
    # 戻すが別の意味
    ("ja", "時間を元に戻して"),
    ("ja", "人数は3人に戻して"),
    ("en", "get back by 5"),
    ("en", "I want to be back by 5"),
    ("ja", "戻って来るのは何時？"),
    ("en", "What time do we get back?"),
    ("ja", "17時までに戻して"),
    ("ja", "昼食を元の時間に戻して"),
    ("ja", "夕方に戻りたい"),
]


@pytest.mark.parametrize("lang,text", NOT_AN_EDIT)
def test_not_an_edit_does_not_remove_or_add(lang, text):
    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    assert not [o for o in ops_from_text(text, turn) if o.op in ("remove", "add", "more", "replace", "keep_only")]
    assert not edit_requested(turn) or not any(o.op == "remove" for o in ops_from_text(text, turn))


def test_remove_that_was_never_asked_leaves_the_plan():
    shown, weather = shown_plan("ja")
    for text in ("温泉はいらないかな？", "子どもは温泉に行かない"):
        _, result, _ = run(text, "ja", shown, weather)
        assert "ACT-1001" in acts(result)


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "やっぱり車で行く"),
        ("ja", "やっぱり早めに出たい"),
        ("ja", "昼食を元に戻して"),
        ("ja", "出発を9時に戻して"),
        ("ja", "時間を元に戻して"),
        ("ja", "戻って来るのは何時？"),
        ("ja", "やっぱり3人です"),
        ("ja", "やっぱり昼は温泉の近くで食べたい"),
        ("ja", "それは何時から？"),
        ("en", "actually, I would like to leave earlier"),
        ("en", "I changed my mind about lunch"),
        ("en", "get back by 5"),
        ("en", "put the departure back to 9"),
        ("en", "never mind"),
        ("en", "actually, keep lunch"),
        ("en", "bring me back by 5pm"),
    ],
)
def test_other_meanings_of_going_back_do_not_restore_the_removed_experience(lang, text):
    shown, weather = shown_plan(lang)
    _, removed, _ = run("温泉を外して" if lang == "ja" else "remove the hot spring", lang, shown, weather)
    assert [d.id for d in removed.plan_state.dismissed] == ["ACT-1001"]
    turn = turn_for(removed, weather, text, lang)
    assert not any(o.op == "add" for o in ops_from_text(text, turn))


def test_restore_ignores_dismissals_the_user_did_not_make():
    from app.schemas.plan import Dismissed
    from app.usecases.planning.read.edit_restore import restore_request
    from tests.support.plan_edit_support import D

    shown, _ = shown_plan("ja")
    shown.plan_state.dismissed = [Dismissed(id="ACT-1001", automatic=True)]
    assert restore_request("温泉を戻して", shown, D) is None
    assert restore_request("やっぱり入れて", shown, D) is None


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "温泉は残して"),
        ("ja", "温泉は残しておいて"),
        ("ja", "あぽん西浜は残してね"),
        ("en", "keep the hot spring"),
        ("en", "Please keep the hot spring in"),
        ("en", "keep Apon Nishihama"),
    ],
)
def test_keeping_something_is_not_an_edit_request(lang, text):
    """「残して」「keep」は直しの依頼ではない（edit_plan を強制して、LLM が足す案を作らない）。"""
    from app.usecases.planning.read.edit_parse import is_edit_request

    shown, weather = shown_plan(lang)
    assert not is_edit_request(text, lang)
    assert not edit_requested(turn_for(shown, weather, text, lang))


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "温泉だけ残して"),
        ("ja", "温泉以外を外して"),
        ("ja", "温泉は残して、ほかは外して"),
        ("ja", "温泉は残して滝を入れて"),
        ("en", "keep only the hot spring"),
        ("en", "keep the hot spring and remove the rest"),
        ("en", "keep the hot spring and add a waterfall"),
    ],
)
def test_keeping_with_another_operation_is_still_an_edit_request(lang, text):
    from app.usecases.planning.read.edit_parse import is_edit_request

    assert is_edit_request(text, lang)


@pytest.mark.parametrize(
    "lang,text",
    [("en", "I don't need a guide"), ("ja", "ガイドはいらないです"), ("en", "no problem"), ("ja", "雨はいらないなあ")],
)
def test_an_llm_remove_without_support_in_the_text_is_not_run(lang, text):
    """文が直しの依頼と読めないとき、LLM が作った「外す」は実行しない（forced tool call が関係ない体験を外した）。"""
    from app.usecases.plan_edit_tool import supported_ops
    from app.usecases.planning.read.edit_request import PlanEditOp

    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    assert supported_ops([PlanEditOp(op="remove", target="3")], [], turn) == []
    assert supported_ops([PlanEditOp(op="fewer")], [], turn) == [PlanEditOp(op="fewer")]


@pytest.mark.parametrize(
    "lang,text", [("ja", "温泉を外して"), ("en", "remove the hot spring"), ("ja", "温泉はいらない")]
)
def test_an_llm_remove_is_kept_when_the_text_asks_for_a_removal(lang, text):
    from app.usecases.plan_edit_tool import supported_ops
    from app.usecases.planning.read.edit_request import PlanEditOp

    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    ops = [PlanEditOp(op="remove", target="3")]
    assert supported_ops(ops, ops_from_text(text, turn), turn) == ops
    assert supported_ops(ops, [], turn) == ops  # 文から操作が読めなくても、直しの依頼と読めるなら LLM の操作を使う


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I don't want to drive much", [("drive_cycle", "avoid")]),
        ("I don't want to hike", [("mountain", "avoid")]),
        ("I don't want to miss the hot spring", []),
        ("I don't want to skip the hot spring", []),
        ("I don't need a guide", []),
    ],
)
def test_dont_want_is_not_a_like(text, expected):
    """「I don't want to drive」を、運転が好きという好みにしない（More driving & cycling になった）。"""
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions

    assert explicit_interest_mentions(text, "en") == expected


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "温泉は要らない"),
        ("ja", "温泉はいらない"),
        ("ja", "あぽん西浜はいらない"),
        ("en", "no hot spring please"),
        ("en", "I don't want the hot spring"),
    ],
)
def test_a_weak_removal_goes_to_the_edit_route_not_the_preference_route(lang, text):
    """「温泉は要らない」は好みの経路（嫌いな種類にして組み直す）ではなく、その体験を外す直し（外した一覧に入り、戻せる）へ行く。"""
    from app.usecases.planning.run.plan_readers import normal_plan_readers

    shown, weather = shown_plan(lang)
    assert not normal_plan_readers(turn_for(shown, weather, text, lang))


@pytest.mark.parametrize(
    "lang,text",
    [("ja", "温泉は苦手です"), ("ja", "雨はいらないなあ"), ("en", "I am not into hot springs"), ("en", "no problem")],
)
def test_preference_statements_still_go_to_the_preference_route(lang, text):
    from app.usecases.planning.run.plan_readers import normal_plan_readers

    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    assert not any(o.op == "remove" for o in ops_from_text(text, turn))


@pytest.mark.parametrize("text", ["温泉ってやめた方がいいかな", "温泉はやめたほうがいい？"])
def test_a_suggestion_to_stop_is_not_a_like(text):
    """「やめた方がいいかな」を、温泉を多めにする好みにしない（逆の意味にしない）。"""
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions

    assert ("onsen", "like") not in explicit_interest_mentions(text, "ja")
