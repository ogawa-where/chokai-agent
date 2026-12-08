"""分けた長い関数の挙動の固定（assemble・verify_plan・build_candidates・decide・plan_thought・compute_highlights・
repair_deterministic・reason_for・contextual_reply・rebuild_preferences）。

期待値は分ける前（c51c67e8）の実際の出力。シードから入力を作る表は tests/longfn_cases.py が出力の全体をハッシュにして比べ、
文字列で書ける小さな場合（違反の一覧・直した本文・強調の範囲・考えの文）は期待値をそのまま書く。
"""
from __future__ import annotations

import copy
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from longfn_cases import (
    H,
    repeat_question_case,
    run_case,
    run_reply_case,
    run_text_case,
    thought_with_focus_case,
    three_liked_tags_case,
)
from planning_fakes import fair, state, warning_all
from test_plan52_edit_ops import turn
from test_planning_edit_engine import DAY, NOW, D, context, run, setup

from app.schemas.plan import HistoryEntry, PlanPayload, PlanTraceRow
from app.usecases import thought
from app.usecases.answer_check import (
    RegionScope,
    TurnSources,
    check_turn_answer,
    fact_name_groups,
    repair_deterministic,
)
from app.usecases.highlights import compute_highlights
from app.usecases.planning.core.assemble import assemble
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.run import preference_feedback
from app.usecases.planning.run.shown_plan_replies import contextual_reply

# --- シードから作る入力：出力の全体のハッシュ（リストは順序込み）----------------------------------------------

# plan（assemble・verify・reason_for を通る）・verify_plan（壊した組）・decide・build_candidates・plan_thought
CASES = {
    263: ["cands", "8e8ef153f5e26424"],
    271: ["verify", "6ddb706dd47947f9"],
    361: ["decide", "9c44707545b7f698"],
    763: ["decide", "8a7899baf8e47194"],
    2449: ["plan", "3ce42496c5d8f34a"],
    0: ["thought", "1e211ce97dcdc066"],
    1: ["plan", "fc97954b5dc2afbd"],
    2: ["thought", "f8db1cb55ffd939a"],
    3: ["plan", "3070a6b07090f15f"],
    4: ["plan", "3efcc5ab4f9e1c1f"],
    5: ["decide", "1ed6ebb4da288544"],
    6: ["thought", "d44da22510de9a5e"],
    7: ["plan", "53aa1854bded410d"],
    8: ["plan", "dc0de4fcf8122954"],
    9: ["verify", "227bc68636bf63b2"],
    10: ["decide", "d5c1ebd5ef625018"],
    11: ["verify", "227bc68636bf63b2"],
    12: ["verify", "dd5af38beb2f0fc9"],
    13: ["plan", "d9367f3d01c75cf0"],
    14: ["plan", "94a53388cfeffdc7"],
    15: ["plan", "594eac282745b137"],
    16: ["plan", "2ca26ff8f7ee767a"],
    17: ["decide", "5bd8edd81f77e935"],
    18: ["plan", "c2625b7af01a5fa2"],
    19: ["cands", "08afb38902a3b57e"],
    20: ["cands", "327ea3f25192f25d"],
    21: ["plan", "87ddab0a610516ca"],
    22: ["plan", "16da84c8f8a87745"],
    23: ["thought", "62933235ca746534"],
    24: ["cands", "40e4e7cb3178cb1c"],
    25: ["verify", "c296ef16d6600db3"],
    26: ["cands", "4b9f8a6068241a06"],
    27: ["cands", "872fc746abd47ae7"],
    29: ["decide", "3023ebee0c442eee"],
    30: ["decide", "91ece571c5e18b0f"],
    33: ["decide", "549c489f8c00cee9"],
    34: ["decide", "09c8d90430a44a22"],
    35: ["decide", "f4266884f30d6fea"],
    37: ["cands", "2ca047abe86ab063"],
    38: ["cands", "b7f79f0a2d45ba09"],
    40: ["verify", "227bc68636bf63b2"],
    41: ["verify", "2a72fba2def8e271"],
    42: ["cands", "ff646d8bbdd86450"],
    44: ["verify", "87d06f040d20ef38"],
    48: ["decide", "3f7c591965cb2db5"],
    50: ["verify", "9ebe468eb006c32e"],
    53: ["decide", "38dfe86c3e31a7d5"],
    56: ["thought", "d44da22510de9a5e"],
    61: ["verify", "4ebd7bd767bca2c7"],
    63: ["verify", "f82530a4ac4bc84f"],
    64: ["verify", "bf0bf19d3187d14a"],
    65: ["verify", "227bc68636bf63b2"],
    68: ["cands", "3bae9be798df9af7"],
    74: ["thought", "e9fd76454a63753c"],
    77: ["thought", "fb22b36ac9ff780d"],
    78: ["thought", "2a81dd182f14b8c0"],
    83: ["verify", "823dd80f3394bc9f"],
    86: ["thought", "d289f200e25c27fc"],
    93: ["thought", "d44da22510de9a5e"],
    122: ["decide", "d63e272aca64274f"],
    140: ["thought", "d0b0aee39c19a9dc"],
    147: ["decide", "e979be7a88911062"],
    148: ["verify", "f2433fa6d9336582"],
    204: ["verify", "05df0ed534c59726"],
    210: ["verify", "172850c08e8c9210"],
    252: ["thought", "fa3d9cfff2795d9e"],
    264: ["decide", "4eb78dce6d6d4aa5"],
    351: ["thought", "e0e3a211284236a8"],
    388: ["thought", "38286b2beeff646e"],
    529: ["cands", "21fc16dd8a80e6d4"],
    542: ["verify", "45dbcff1926fadad"],
    579: ["plan", "0cead6fd7fae3b94"],
    688: ["thought", "1948c94ccf396f19"],
    800: ["cands", "91da33b34535568b"],
    805: ["verify", "f364a3a3c921012d"],
    1029: ["decide", "f651050b10ccacb4"],
    1080: ["thought", "d44da22510de9a5e"],
    1110: ["verify", "414860689b3bf224"],
    1337: ["decide", "c296ed41bb473f54"],
    1424: ["plan", "4292ad2e71a99f95"],
    1584: ["thought", "976b870cb9e69eb9"],
    1728: ["verify", "d8c9188538c27efc"],
    1841: ["cands", "4ebab142f7d7a1a6"],
    1882: ["verify", "ebd5d1882de5280f"],
    2000: ["verify", "3665a93ccff78b7a"],
    2089: ["thought", "e517184c539db875"],
    2108: ["thought", "3ed3962a2b989ff4"],
    2279: ["verify", "a6ddbd40351bf11a"],
    2370: ["verify", "3c98b668124ede4b"],
}

# compute_highlights（強調の範囲）・repair_deterministic（直した本文と残った違反）
TEXT_CASES = {
    0: ["hl", "a9e5ab2b7faed30b"],
    1: ["hl", "a9e5ab2b7faed30b"],
    2: ["hl", "a9e5ab2b7faed30b"],
    3: ["hl", "a9e5ab2b7faed30b"],
    4: ["rp", "47321b630d2c0013"],
    5: ["rp", "6020793b39e36ae4"],
    6: ["hl", "a9e5ab2b7faed30b"],
    7: ["hl", "a9e5ab2b7faed30b"],
    8: ["hl", "a9e5ab2b7faed30b"],
    9: ["rp", "f001453deabd58a1"],
    10: ["rp", "47acaf60fc8b16d2"],
    11: ["rp", "f81a05ca977074bb"],
    12: ["rp", "c3e8ba0b510e8a12"],
    13: ["hl", "a9e5ab2b7faed30b"],
    14: ["hl", "a9e5ab2b7faed30b"],
    15: ["hl", "a9e5ab2b7faed30b"],
    16: ["hl", "a9e5ab2b7faed30b"],
    17: ["rp", "4d7404a1e6adbdb6"],
    18: ["rp", "89a5b46ee95ca882"],
    19: ["hl", "a9e5ab2b7faed30b"],
    20: ["hl", "a9e5ab2b7faed30b"],
    21: ["rp", "aa1d95eacd902cbf"],
    22: ["rp", "2364cdfa94a8891c"],
    24: ["hl", "a9e5ab2b7faed30b"],
    25: ["hl", "a9e5ab2b7faed30b"],
    26: ["hl", "a9e5ab2b7faed30b"],
    44: ["rp", "d272953f5a5181a9"],
    153: ["rp", "a190c4f33b26792a"],
    198: ["hl", "a9e5ab2b7faed30b"],
    377: ["hl", "a9e5ab2b7faed30b"],
    549: ["hl", "5c6d0100d079c397"],
    694: ["hl", "7ef2ecb4aaf8a59c"],
    700: ["hl", "69694861deaf5a03"],
    974: ["rp", "11ea770bd9762576"],
    1055: ["rp", "fd0bd947e9852516"],
    1961: ["hl", "3e902646b351bd3d"],
    2018: ["hl", "e3456b5fc1010f5a"],
    2393: ["hl", "4879152d25a75311"],
    3090: ["rp", "61baebc47573a37f"],
    4120: ["hl", "a9e5ab2b7faed30b"],
    4146: ["hl", "497c409108eb82f0"],
    4926: ["hl", "34ec4a3c2c0532a4"],
    5994: ["hl", "a9e5ab2b7faed30b"],
}

# contextual_reply（お昼・雨と子ども・早く帰る）・rebuild_preferences（好みで組み直す）
REPLY_CASES = {
    301: ["ctx", "7575491fe3fe7c8e"],
    1: ["ctx", "33f386efb078f64d"],
    4: ["pref", "43a79d14c0431105"],
    5: ["pref", "444c329f8bb54744"],
    8: ["pref", "fa8cb99e5c3f4950"],
    11: ["ctx", "2d040daa5052844c"],
    13: ["ctx", "2be88ca4242c76e8"],
    14: ["ctx", "06729926178ceaf6"],
    15: ["ctx", "591ddad0560f62ad"],
    19: ["ctx", "af7591d9fb571026"],
    20: ["pref", "4427e195e4141fb3"],
    22: ["ctx", "627a5f2ff08c3310"],
    23: ["ctx", "2be88ca4242c76e8"],
    24: ["ctx", "e904cb6cb6a3c1ce"],
    26: ["ctx", "2be88ca4242c76e8"],
    29: ["pref", "478da1f27d379794"],
    30: ["ctx", "c7d4a2133cf54be4"],
    44: ["pref", "1b0c737314fd38d1"],
    47: ["pref", "c6d91197e6b91e27"],
    56: ["pref", "efec105adfa68918"],
    57: ["pref", "cbb99a4c649d96f2"],
    97: ["ctx", "05cc404c13123beb"],
    262: ["pref", "8ce3dafa536ea429"],
    408: ["ctx", "91818a2d81315b4c"],
    960: ["pref", "e5843f05aadc3bf3"],
    1366: ["pref", "94cc057a1cdc04a4"],
    1410: ["ctx", "8b40a84a20930875"],
    1811: ["pref", "edd99d6590c572ed"],
    1822: ["ctx", "0a28a6b8f73690cd"],
    2064: ["pref", "3c41e751268060cc"],
    3179: ["pref", "83bba272e4c81ea9"],
    3626: ["pref", "a77c6e9a624f9acd"],
    3692: ["ctx", "f8f996302dc43fb6"],
    4435: ["ctx", "ddaf6884a2a38cbb"],
    4510: ["pref", "d0269a10bce45475"],
}


@pytest.mark.parametrize("seed", sorted(CASES))
def test_planning_cases_keep_their_whole_output(seed):
    assert run_case(seed) == CASES[seed]


@pytest.mark.parametrize("seed", sorted(TEXT_CASES))
def test_text_cases_keep_their_whole_output(seed):
    assert run_text_case(seed) == TEXT_CASES[seed]


@pytest.mark.parametrize("seed", sorted(REPLY_CASES))
def test_reply_cases_keep_their_whole_output(seed):
    assert run_reply_case(seed) == REPLY_CASES[seed]


# --- verify_plan：表がカバーしにくい違反 ------------------------------------------------------------------


def test_verify_plan_reports_an_end_after_the_window():
    ctx = SimpleNamespace(
        day_over=False, bounds=(540, 720, 810, 1100), end=1000, start=540, day=DAY, now=NOW,
        day_shape=SimpleNamespace(addon=None, lunch_skip=False), weather=None, passed=frozenset(),
    )
    got = verify_plan(SimpleNamespace(items=[], mode="fair"), ctx)
    assert got == ["終わりが指定された窓より後", "activity count must be 1..4", "lunch required"]


def test_verify_plan_evening_check_skips_an_unreadable_last_admission(monkeypatch):
    st = setup(540)
    ctx = context(st)
    plan = copy.deepcopy(assemble(ctx, {}, [], lambda p, c: []).plan)
    item = next(it for it in plan.items if it.act)
    item.end = ctx.base_end + 60
    monkeypatch.setitem(item.act.raw, "operating_hours", [{"open": "09:00", "close": "23:00", "last_admission": "??"}])
    assert verify_plan(plan, ctx) == ["overlap or outside day", "return exceeds day", "overlap or outside day", "missing travel time", "ACT-0214: 夕方以後の条件を満たさない"]


def test_verify_plan_advisory_for_a_high_alpine_experience():
    st = setup(540)
    plan = copy.deepcopy(assemble(context(st), {}, [], lambda p, c: []).plan)
    next(it for it in plan.items if it.act).act = D.activities["ACT-0101"]
    day = date(2026, 10, 27)
    st.conditions.visit_date.value = day
    ctx = PlanContext.build(D, st, NOW, warning_all(day, level="advisory", kind="大雨", now=NOW))
    assert verify_plan(plan, ctx) == ["missing origin travel time", "missing travel time", "ACT-0101: insufficient duration", "ACT-0101: 期間外（または例年の境目）", "ACT-0101: 注意報の中の高山帯", "ACT-0101: 雨の日版に天気の影響の大きい体験", "ACT-0101: 体力の上限を超える", "ACT-0101: 山頂日帰りを9時発で", "ACT-0101: 必須の注意が無い ['CONS-01', 'CONS-02', 'CONS-07', 'GATE-DAY-4', 'GATE-DAY-7', 'GATE-VOL-1', 'GATE-VOL-5', 'GATE-WX-10', 'SAFE-04', 'SAFE-06', 'SAFE-09', 'SAFE-10', 'SAFE-12', 'SAFE-13']"]


# --- 状況の問い・体験の札・考えの文 ------------------------------------------------------------------------

REPEAT_TEXTS = {
    (True, "ja"): ("aee8d47e4d6462a9", "前回のプランでは乗馬体験（ゆり高原ホースパーク）を入れていました。前回は別の場所を選びましたが、今回も同じ方針で組みますか？"),
    (True, "en"): ("9c9f3ebba98c3416", "Last time your plan included Horse Riding Experience (Yuri Kogen Horse Park); you preferred different places. Shall I use the same preference?"),
    (False, "ja"): ("6d6ab856ba04abba", "前回のプランでは乗馬体験（ゆり高原ホースパーク）を入れていました。前回は同じ場所でもよいとのことでしたが、今回も同じ方針で組みますか？"),
    (False, "en"): ("cdb46dddc2690e1b", "Last time your plan included Horse Riding Experience (Yuri Kogen Horse Park); you were happy to revisit. Shall I use the same preference?"),
}


@pytest.mark.parametrize("learned, lang", sorted(REPEAT_TEXTS))
def test_repeat_question_reuses_the_learned_answer(learned, lang):
    candidates = repeat_question_case(23, learned, lang)
    digest, text = REPEAT_TEXTS[learned, lang]
    assert H(candidates) == digest
    assert [c["text"] for c in candidates if c["id"] == "repeat"] == [text]


@pytest.mark.parametrize("lang, digest, text", [
    ("ja", "2132217929ab1b9b", "ここだけの体験を大事にした過ごし方を選びました。どれが気になりますか？"),
    ("en", "f024f89ed24c600e", "Here are ways to spend the day with only-here moments in mind. Which appeals to you?"),
])
def test_decide_fills_three_cards_from_liked_tags_before_values(lang, digest, text):
    got = three_liked_tags_case(25, lang)
    assert H(got) == digest
    assert got["kind"] == "options" and got["option_ids"] == ["ACT-0601", "ACT-0205", "ACT-0802"]
    assert got["liked"] == ["drive_cycle", "wetland_forest", "faith_history", "food"]
    assert got["question"]["text"] == text


def test_thought_names_the_focus_experience():
    assert thought_with_focus_case(2, "ja") == (
        "雨の予報に合わせ、6月28日は屋内と短い散策を軸に組みました。経産牛畜産プログラム（株式会社ロンド）を軸に、希望に合う行程を考えました。"
        "昼食には道の駅象潟「ねむの丘」を選びました。矢島口（祓川・5合目）からの移動を車で約40分として組みました。")
    assert thought_with_focus_case(2, "en") == (
        "With rain forecast for Jun 28, I built the day around indoor visits and short walks. "
        "I used Breeding Cow Farming Program (Rondo) as the focus of the itinerary.")


def test_thought_mentions_at_most_two_answered_questions():
    shown = run(setup(540)).model_copy(deep=True)
    shown.first_ok = True
    shown.plan_state.history = [
        HistoryEntry(seq=1, kind="question", target="has_car", reason="車の有無で行ける場所が変わるため", change="車で移動するか"),
        HistoryEntry(seq=2, kind="question", target="party_size", reason="人数で入る体験が変わるため", change="人数"),
        HistoryEntry(seq=3, kind="question", target="start_time", reason="出発の時刻で行ける所が変わるため", change="出発の時刻"),
    ]
    trace = [PlanTraceRow(key="plan")]
    assert thought.plan_thought(shown, None, trace, D, "ja") == (
        "車の有無で行ける場所が変わるためので、車で移動するかを伺いました。人数で入る体験が変わるためので、人数を伺いました。"
        "10月29日は晴れの予報なので、その天気に合わせて行程を考えました。"
        "この時期は湯ノ台口と鳥海登山プログラム（株式会社ロンド）が季節外なので外しました。")
    shown.plan_state.history = [
        HistoryEntry(seq=1, kind="question", target="has_car", reason="whether you drive changes which places you can reach", change="whether to drive"),
        HistoryEntry(seq=2, kind="question", target="party_size", reason="group size changes the experiences", change="your group size"),
        HistoryEntry(seq=3, kind="question", target="start_time", reason="the start time changes what fits", change="the start time"),
    ]
    assert thought.plan_thought(shown, None, trace, D, "en") == (
        "Since whether you drive changes which places you can reach, I asked whether to drive. "
        "Since group size changes the experiences, I asked your group size. "
        "I planned the itinerary around the forecast of clear skies for Oct 29. "
        "I left out Mount Chokai Outer Rim Day Hike from Yunodai, Mount Chokai Hiking Program (Rondo) because they were out of season.")


# --- compute_highlights：長い節・括弧・直接の答え ---------------------------------------------------------------

TOOLS = ["入場料 大人500円 営業時間 9:00〜17:00"]


@pytest.mark.parametrize("text, user, lang, expected", [
    ("料金について" + "あ" * 70 + "500円です。", "料金は？", "ja", [{"start": 76, "end": 80, "kind": "fact", "text": "500円"}]),
    ("料金について" + "あ" * 70 + "500円（大人]です。", "料金は？", "ja", [{"start": 76, "end": 80, "kind": "fact", "text": "500円"}]),
    ("はい、あります" + "あ" * 70 + "。", "ありますか？", "ja", []),
    ("The admission fee is " + "very " * 30 + "500 yen for adults.", "How much is it?", "en",
     [{"start": 171, "end": 178, "kind": "fact", "text": "500 yen"}]),
    ("The admission fee for adults visiting this facility on a weekday is 500 yen including tax and all fees.", "How much is it?", "en",
     [{"start": 0, "end": 102, "kind": "fact", "text": "The admission fee for adults visiting this facility on a weekday is 500 yen including tax and all fees"}]),
    ("営業時間は9:00〜17:00です※詳細は不明", "営業時間は？", "ja", []),
    ("鳥海山は有名です、" + "あ" * 70 + "。", "どんなところ？", "ja", [{"start": 0, "end": 8, "kind": "answer", "text": "鳥海山は有名です"}]),
    ("料金" + "あ" * 54 + "500円をお支払いください。", "料金は？", "ja",
     [{"start": 0, "end": 60, "kind": "fact", "text": "料金" + "あ" * 54 + "500円"}]),
])
def test_highlights_for_long_clauses(text, user, lang, expected):
    assert compute_highlights(text, user, lang=lang, tool_texts=TOOLS) == expected


# --- repair_deterministic：箇条書きの改行・直せない言い切り・重ねた通報先 ---------------------------------------------------

_TOOL = '{"hits":[{"chunk_text":"| 滝の小屋 | 定員30名 | 予約 0234-72-5886 | 湯ノ台口 |"}]}'
_OOS_TOOL = '{"hits": [{"chunk_text": "鳥海山は秋田県と山形県にまたがる"}]}'
_REGION_TOOL = "| 山形県 | 酒田警察署 0234-72-5882 | 119番 酒田地区消防本部 | 秋田県 | にかほ 090-8202-2787 |"


@pytest.mark.parametrize("text, user, tools, region, fixed, unresolved", [
    ("滝の小屋の定員は30名です。近くの大平山荘も便利\n最後の文です。", "滝の小屋に泊まりたい", _TOOL, None,
     "滝の小屋の定員は30名です。\n最後の文です。", []),
    ("岩木山はナレッジの対象外です。岩木山（秋田県北西部）は名峰\n鳥海山なら案内できます。", "岩木山に登るプランを作って", _OOS_TOOL, None,
     "岩木山はナレッジの対象外です。\n鳥海山なら案内できます。", []),
    ("最初の文です。岩木山（秋田県北西部）はナレッジの対象外\n鳥海山なら案内できます。", "岩木山に登るプランを作って", _OOS_TOOL, None,
     "岩木山は、鳥海国定公園のナレッジの対象外のため、お答えできません。\n\n最初の文です。\n鳥海山なら案内できます。", []),
    ("行けます、登れます、泊まれます、入れます、利用できます、予約できます、通行できます、空いています、開いています。",
     "滝の小屋に泊まりたい", _TOOL, None,
     "行けます、登れます、泊まれます、入れます、利用できます、予約できます、通行できます、空いています、開いています。",
     [("assertion", "行けます", 0)]),
    ("遭難したら酒田警察署（0234-72-5882）へ連絡してください。山形県では110番、119番どちらでも通報できます。", "鳥海山で遭難したら？",
     _REGION_TOOL, RegionScope("秋田県"), "山形県では110番、119番どちらでも通報できます。", []),
    ("緊急時は酒田警察署へ連絡してください。\n110番や119番にも通報できます。", "園内で怪我をしたら？秋田県", _REGION_TOOL,
     RegionScope("秋田県"), "110番や119番にも通報できます。", []),
    ("遭難したら酒田警察署（0234-72-5882）へ連絡してください。山形県では110番に通報できます。", "鳥海山で遭難したら？",
     _REGION_TOOL, RegionScope("秋田県"), "緊急時は110番・119番へ通報してください。山形県では110番に通報できます。", []),
    ("滝の小屋の定員は30名です。例年11月末まで営業しています。", "滝の小屋に泊まりたい", _TOOL + "紅葉の見ごろは10月下旬。花は7〜9月。", None,
     "滝の小屋の定員は30名です。", []),
])
def test_repair_deterministic_edge_cases(text, user, tools, region, fixed, unresolved):
    groups = fact_name_groups(D)
    sources = TurnSources(tool_texts=[tools], user_text=user, region=region)
    got, left = repair_deterministic(text, check_turn_answer(text, sources, name_groups=groups), sources, name_groups=groups)
    assert got == fixed
    assert [(v.kind, v.span, v.sentence) for v in left] == unresolved


# --- contextual_reply・rebuild_preferences：データに無い分岐を、差し替えで通す -----------------------------------------------


@pytest.mark.parametrize("lang, text, digest, note, labels", [
    ("ja", "雨でも子どもが飽きないとこにしたい", "24b40036d47f6e0f",
     "雨でも子どもが楽しめるよう、屋内で子ども連れ可の旧青山本邸の見学に替えますか？", ["替える", "このままで"]),
    ("en", "somewhere kids can play even in the rain", "bb0de2167bd91438",
     "For rain and children, replace Maruike-sama Pond and Ushiwatari River Walk with Kyu-Aoyama Hontei Visit?",
     ["Replace", "Keep as is"]),
])
def test_rain_child_offer_replaces_an_indoor_child_friendly_experience(monkeypatch, lang, text, digest, note, labels):
    shown = run(setup(540))
    for act in D.activities.values():
        if act.indoor_outdoor == "indoor" and act.id not in activities(shown):
            monkeypatch.setitem(act.raw, "age_policy", {"note": "子ども連れ可"})
    got = contextual_reply(turn(shown=shown, text=text, lang=lang))
    assert H(got.model_dump()) == digest
    assert got.change_note == note
    assert [o.label for o in got.question.options] == labels
    assert got.plan_state.weather_mode == "rain"


LIVE = Path(__file__).parent / "fixtures/preference_live.json"


@pytest.mark.parametrize("lang, digest, note", [
    ("en", "c30e650bb954ab53",
     "Got it — you prefer less walking. X. I removed Geoguide Waterfall Walk (Mototaki and Naso no Shirataki) because it is a walk of about 2 hours. Back at 14:30."),
    ("ja", "68974253d4b32d9f",
     "歩く量は少なめがよいのですね。X.Geoguide Waterfall Walk (Mototaki and Naso no Shirataki)は約2時間歩く体験なので外しました。帰着は14:30です。"),
])
def test_rebuild_preferences_adds_the_return_time_when_the_description_lacks_it(monkeypatch, lang, digest, note):
    import json

    shown = PlanPayload.model_validate(json.loads(LIVE.read_text())["en1"][6]["plan"])
    monkeypatch.setattr(preference_feedback, "describe_change", lambda *a, **k: "X.")
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    t = PlanTurn(plan_payload=shown, user_text="x", lang=lang, now=now, weather=fair(shown.date, now=now))
    got = preference_feedback.rebuild_preferences(t, ["less_walking"], D)
    assert got.change_note == note
    assert H(got.model_dump()) == digest
