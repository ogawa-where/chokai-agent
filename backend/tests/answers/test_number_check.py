"""通常の答えの数字と単位の照合（number 群。既定は無効）。LLM はフェイク。"""

from __future__ import annotations

import json

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import ANSWER_CHECK_GROUPS, Settings
from app.usecases.answer_check import TurnSources, check_turn_answer, fact_name_groups
from app.usecases.answer_check.numbers import NumberGrounding, number_violations, quantities
from app.usecases.chat_turn.answer_repair import repair_turn_answer

TOOL = json.dumps(
    {
        "hits": [
            {
                "doc": "09_年間カレンダーと運行.md",
                "chunk_text": "入山料は500円、駐車場は1,200円。展望台まで1.5km、標高は約1,500m。"
                "所要は1時間30分、受付は9:00〜17:00。気温は22.3℃の予報。",
            }
        ],
        "duration_minutes_min": 45,
    },
    ensure_ascii=False,
)


def violations(sentence: str, source: str = TOOL) -> list[str]:
    return number_violations(sentence, source)


def norm(text: str) -> set[tuple[str, float]]:
    return {(q.kind, q.value) for q in quantities(text)}


def test_units_are_normalized_to_the_same_value():
    assert norm("1時間30分") == norm("90分") == {("dur", 90.0)}
    assert norm("1.5km") == norm("1,500m") == {("m", 1500.0)}
    assert norm("１，２００円") == norm("1200円") == {("yen", 1200.0)}
    assert norm("1万2000円") == {("yen", 12000.0)}
    assert norm("9時") == norm("9:00") == norm("午前9時") == {("clock", 540.0)}
    assert norm("午後3時") == norm("15:00") == {("clock", 900.0)}
    assert norm("2時間半") == {("dur", 150.0)}


def test_ranges_share_the_unit_of_the_right_end():
    assert norm("30〜40分") == {("dur", 30.0), ("dur", 40.0)}
    assert norm("9〜17時") == {("clock", 540.0), ("clock", 1020.0)}
    assert norm("9:00〜17:00") == {("clock", 540.0), ("clock", 1020.0)}
    assert norm("500m〜1km") == {("m", 500.0), ("m", 1000.0)}


def test_grounded_numbers_pass_in_other_notations():
    assert violations("入山料は500円です。") == []
    assert violations("駐車場は1200円です。") == []
    assert violations("展望台までは1,500mです。") == []
    assert violations("所要は90分ほどです。") == []
    assert violations("受付は9時から17時までです。") == []
    assert violations("標高は約1500メートルです。") == []
    assert violations("気温は22℃の予報です。") == []
    assert violations("所要は45分です。") == []  # 項目名に単位がある値


def test_ungrounded_numbers_are_reported():
    assert violations("入山料は800円です。") == ["800円"]
    assert violations("展望台まで徒歩20分です。") == ["20分"]
    assert violations("受付は10時からです。") == ["10時"]
    assert violations("気温は30℃です。") == ["30°C"]
    assert violations("駐車場は50台です。") == ["50台"]


def test_approximate_words_allow_a_small_gap_only():
    assert violations("所要は約95分です。") == []
    assert violations("所要は約150分です。") == ["150分"]
    assert violations("所要は150分です。") == ["150分"]


def test_not_claims_about_amounts_are_ignored():
    assert violations("1時間あたり3000円ほどが目安です。", "1時間あたりの料金は3000円") == []
    assert violations("料金は300円です（出典：`05_歴史文化観光.md` 第5編 300円の節）。", "300円") == []
    assert violations("出典: 05_歴史文化観光.md > 料金 999円の表\n入山料は500円です。") == []
    assert violations("7月10日は2つの案があります。") == []


def test_combined_values_are_allowed_in_sentences_that_say_so():
    assert violations("子どもは半額（250円）です。") == []
    assert violations("子どもは250円です。") == ["250円"]
    assert violations("入山料と駐車場の合計は1700円です。") == []
    assert violations("往復で3km（片道1.5km）です。") == []
    # 同じ文の 2 つの時刻の差は所要時間として言ってよい
    assert violations("9:30発、10:45着で、約75分です。", "9:30 10:45") == []


def test_grounding_uses_all_given_texts():
    grounding = NumberGrounding("出発は9時でした")
    assert grounding.values["clock"] == {540.0}
    assert violations("10時に出発します。", "") == ["10時"]


def src(**kw) -> TurnSources:
    return TurnSources(tool_texts=[TOOL], user_text="10時に出発したい", **kw)


@pytest.fixture(scope="module")
def data():
    return get_planning_data(Settings())


def test_number_is_off_by_default_and_a_known_group():
    assert Settings().answer_check_number is False
    assert "number" in ANSWER_CHECK_GROUPS


def test_check_turn_answer_reports_number_only_when_enabled(data):
    groups = fact_name_groups(data)
    text = "入山料は800円です。"
    assert check_turn_answer(text, src(), name_groups=groups).ok
    check = check_turn_answer(text, src(), name_groups=groups, number=True)
    assert check.kinds == ["number"]
    # 発話・履歴・表示中のプランの数字は根拠にする
    assert check_turn_answer("10時出発ですね。", src(), name_groups=groups, number=True).ok
    assert check_turn_answer(
        "入山料は800円です。", src(history_text="前の答え: 800円"), name_groups=groups, number=True
    ).ok
    plan = src(plan_text='{"start": "13:30"}')
    assert check_turn_answer("13時30分に出発します。", plan, name_groups=groups, number=True).ok


def test_number_can_be_skipped_like_other_groups(data):
    groups = fact_name_groups(data)
    check = check_turn_answer("入山料は800円です。", src(), name_groups=groups, skip=frozenset({"number"}), number=True)
    assert check.ok and [v.kind for v in check.skipped] == ["number"]


@pytest.mark.asyncio
async def test_repair_drops_the_sentence_with_an_ungrounded_number(data):
    text = "入山料は800円です。展望台まで1.5kmです。"
    on = Settings(answer_check_number=True)
    assert await repair_turn_answer(text, src(), data=data, settings=on) == ("展望台まで1.5kmです。", ["number"])
    # 既定では何も起きない
    assert await repair_turn_answer(text, src(), data=data, settings=Settings()) is None
