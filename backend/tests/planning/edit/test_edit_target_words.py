"""編集の対象の指し方（ja/en）。「hot spring を外して」が丸池様（spring＝湧水）を外さない"""

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.read.edit_parse import EditContext, mentioned_tags, parse_edit

D = get_planning_data()
BY = {a.title: a.id for a in D.activities.values()}
MOTO, APON, MARU = (
    BY[x] for x in ("元滝伏流水 散策", "鳥海温泉保養センター あぽん西浜 日帰り入浴", "丸池様・牛渡川 周辺散策")
)
CTX = EditContext(
    shown_ids=[MOTO, APON, MARU], shown_titles={}, periods={MOTO: "morning", APON: "afternoon", MARU: "afternoon"}
)


def removed(text, lang="ja", ctx=CTX):
    spec = parse_edit(text, ctx, D, lang)
    return spec.target if spec and spec.op == "remove" else None


@pytest.mark.parametrize(
    "text,lang,expected",
    [
        ("温泉を外して", "ja", APON),
        ("温泉を外して鮭に関するものを入れて", "ja", APON),
        ("元滝を外して", "ja", MOTO),
        ("滝を外して", "ja", MOTO),
        ("最後のを外して", "ja", MARU),
        ("2番目を外して", "ja", APON),
        ("午前のを外して", "ja", MOTO),
        ("remove the hot spring", "en", APON),
        ("Please remove the hot spring and add something about salmon instead", "en", APON),
        ("remove the onsen", "en", APON),
        ("remove the last one", "en", MARU),
        ("remove the second stop", "en", APON),
        ("remove the 1st stop", "en", MOTO),
        ("remove the morning one", "en", MOTO),
        (
            "remove the waterfall",
            "en",
            MOTO,
        ),  # 英語名に waterfall は無いが、種類（湧水・滝の遊歩道）が滝で、水辺のうち1つだけ
        ("remove Apon Nishihama", "en", APON),
    ],
)
def test_target_is_the_named_one(text, lang, expected):
    assert removed(text, lang) == expected


@pytest.mark.parametrize(
    "text,lang",
    [
        ("外して", "ja"),
        ("remove it", "en"),
        ("remove the lake", "en"),  # 水辺が2つで、lake に当たる体験が無い：聞き返す
    ],
)
def test_ambiguous_target_is_not_guessed(text, lang):
    assert removed(text, lang) is None


def test_two_of_a_kind_is_not_guessed():
    ctx = EditContext(shown_ids=[APON, BY["道の駅象潟「ねむの丘」展望温泉「眺海の湯」"]], shown_titles={}, periods={})
    assert removed("温泉を外して", "ja", ctx) is None
    assert removed("remove the hot spring", "en", ctx) is None


def test_two_waterfalls_are_not_guessed():
    ctx = EditContext(
        shown_ids=[BY["一ノ滝・二ノ滝（二ノ滝渓谷）往復"], BY["法体の滝・玉田渓谷 園地散策"]],
        shown_titles={},
        periods={},
    )
    assert removed("remove the waterfall", "en", ctx) is None


def test_hot_spring_is_onsen_not_water():
    assert mentioned_tags("hot spring") == ["onsen"]
    assert mentioned_tags("a natural spring") == ["water"]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_no_room_to_add_does_not_name_the_lunch_slot(lang):
    """「元滝も入れて」で枠が無いとき、対象なし(None)が昼食の枠（activity_id が None）に当たって「昼食・休憩（地域内で）の代わりに…」と言わない"""
    from datetime import date

    from app.usecases.planning.run.edit_texts import failure_text
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import NOW, fair, state

    day = date(2026, 12, 19)
    shown = plan(state(day), NOW, fair(day), lang=lang)
    assert any(s.activity_id is None for s in shown.slots)  # 昼食の枠がある
    text = failure_text([{"op": "add", "target": None, "reason": "no_matching_place"}], shown, D, NOW, fair(day), lang)
    assert "昼食" not in text and "unch" not in text
    assert ("追加できる余地がありません" if lang == "ja" else "no room to add") in text
