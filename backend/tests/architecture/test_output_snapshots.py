"""関数の出力の固定。シードから入力を作る表は tests/architecture/snapshot_cases.py が出力の全体をハッシュにして比べ、文字列で書ける小さな場合（違反の一覧・直した本文・強調の範囲・考えの文）は期待値をそのまま書く"""

from __future__ import annotations

import copy
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.schemas.plan import HistoryEntry, PlanPayload, PlanTraceRow
from app.usecases.answer_check import (
    RegionScope,
    TurnSources,
    check_turn_answer,
    fact_name_groups,
    repair_deterministic,
)
from app.usecases.answers import thought
from app.usecases.answers.highlights import compute_highlights
from app.usecases.planning.core.assemble import assemble
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.run import preference_feedback
from app.usecases.planning.run.shown_plan_replies import contextual_reply
from tests.architecture.snapshot_cases import (
    check_snapshot,
    repeat_question_case,
    run_case,
    run_reply_case,
    run_text_case,
    thought_with_focus_case,
    three_liked_tags_case,
)
from tests.planning.edit.test_edit_ops import turn
from tests.planning.edit.test_planning_edit_engine import DAY, NOW, D, context, run, setup
from tests.support.planning_fakes import fair, state, warning_all

# シードから作る入力：出力の全体を tests/snapshots/output_<種類>.json と比べる（UPDATE_SNAPSHOT=1 で書き直す）

# plan（assemble・verify・reason_for を通る）・verify_plan（壊した組）・decide・build_candidates・plan_thought
SEEDS = [
    0,
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    23,
    24,
    25,
    26,
    27,
    29,
    30,
    33,
    34,
    35,
    37,
    38,
    40,
    41,
    42,
    44,
    48,
    50,
    53,
    56,
    61,
    63,
    64,
    65,
    68,
    74,
    77,
    78,
    83,
    86,
    93,
    122,
    140,
    147,
    148,
    204,
    210,
    252,
    263,
    264,
    271,
    351,
    361,
    388,
    529,
    542,
    579,
    688,
    763,
    800,
    805,
    1029,
    1080,
    1110,
    1337,
    1424,
    1584,
    1728,
    1841,
    1882,
    2000,
    2089,
    2108,
    2279,
    2370,
    2449,
]

# compute_highlights（強調の範囲）・repair_deterministic（直した本文と残った違反）
TEXT_SEEDS = [
    0,
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    24,
    25,
    26,
    44,
    153,
    198,
    377,
    549,
    694,
    700,
    974,
    1055,
    1961,
    2018,
    2393,
    3090,
    4120,
    4146,
    4926,
    5994,
]

# contextual_reply（お昼・雨と子ども・早く帰る）・rebuild_preferences（好みで組み直す）
REPLY_SEEDS = [
    1,
    4,
    5,
    8,
    11,
    13,
    14,
    15,
    19,
    20,
    22,
    23,
    24,
    26,
    29,
    30,
    44,
    47,
    56,
    57,
    97,
    262,
    301,
    408,
    960,
    1366,
    1410,
    1811,
    1822,
    2064,
    3179,
    3626,
    3692,
    4435,
    4510,
]


@pytest.mark.parametrize("seed", SEEDS)
def test_planning_cases_keep_their_whole_output(seed):
    kind, val = run_case(seed)
    check_snapshot(kind, seed, val)


@pytest.mark.parametrize("seed", TEXT_SEEDS)
def test_text_cases_keep_their_whole_output(seed):
    kind, val = run_text_case(seed)
    check_snapshot(kind, seed, val)


@pytest.mark.parametrize("seed", REPLY_SEEDS)
def test_reply_cases_keep_their_whole_output(seed):
    kind, val = run_reply_case(seed)
    check_snapshot(kind, seed, val)


# verify_plan：表がカバーしにくい違反


def test_verify_plan_reports_an_end_after_the_window():
    ctx = SimpleNamespace(
        day_over=False,
        bounds=(540, 720, 810, 1100),
        end=1000,
        start=540,
        day=DAY,
        now=NOW,
        day_shape=SimpleNamespace(addon=None, lunch_skip=False),
        weather=None,
        passed=frozenset(),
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
    assert verify_plan(plan, ctx) == [
        "overlap or outside day",
        "return exceeds day",
        "overlap or outside day",
        "missing travel time",
        "ACT-0214: 夕方以後の条件を満たさない",
    ]


def test_verify_plan_advisory_for_a_high_alpine_experience():
    st = setup(540)
    plan = copy.deepcopy(assemble(context(st), {}, [], lambda p, c: []).plan)
    next(it for it in plan.items if it.act).act = D.activities["ACT-0101"]
    day = date(2026, 10, 27)
    st.conditions.visit_date.value = day
    ctx = PlanContext.build(D, st, NOW, warning_all(day, level="advisory", kind="大雨", now=NOW))
    assert verify_plan(plan, ctx) == [
        "missing origin travel time",
        "missing travel time",
        "ACT-0101: insufficient duration",
        "ACT-0101: 期間外（または例年の境目）",
        "ACT-0101: 注意報の中の高山帯",
        "ACT-0101: 雨の日版に天気の影響の大きい体験",
        "ACT-0101: 体力の上限を超える",
        "ACT-0101: 山頂日帰りを9時発で",
        "ACT-0101: 必須の注意が無い ['CONS-01', 'CONS-02', 'CONS-07', 'GATE-DAY-4', 'GATE-DAY-7', 'GATE-VOL-1', 'GATE-VOL-5', 'GATE-WX-10', 'SAFE-04', 'SAFE-06', 'SAFE-09', 'SAFE-10', 'SAFE-12', 'SAFE-13']",
    ]


# 状況の問い・体験の札・考えの文

REPEAT_TEXTS = {
    (True, "ja"): (
        "前回のプランでは乗馬体験（ゆり高原ホースパーク）を入れていました。前回は別の場所を選びましたが、今回も同じ方針で組みますか？"
    ),
    (True, "en"): (
        "Last time your plan included Horse Riding Experience (Yuri Kogen Horse Park); you preferred different places. Shall I use the same preference?"
    ),
    (False, "ja"): (
        "前回のプランでは乗馬体験（ゆり高原ホースパーク）を入れていました。前回は同じ場所でもよいとのことでしたが、今回も同じ方針で組みますか？"
    ),
    (False, "en"): (
        "Last time your plan included Horse Riding Experience (Yuri Kogen Horse Park); you were happy to revisit. Shall I use the same preference?"
    ),
}


@pytest.mark.parametrize("learned, lang", sorted(REPEAT_TEXTS))
def test_repeat_question_reuses_the_learned_answer(learned, lang):
    candidates = repeat_question_case(23, learned, lang)
    check_snapshot("cands", f"repeat:{learned}:{lang}", candidates)
    text = REPEAT_TEXTS[learned, lang]
    assert [c["text"] for c in candidates if c["id"] == "repeat"] == [text]


@pytest.mark.parametrize(
    "lang, text",
    [
        ("ja", "ここだけの体験を大事にした過ごし方を選びました。どれが気になりますか？"),
        ("en", "Here are ways to spend the day with only-here moments in mind. Which appeals to you?"),
    ],
)
def test_decide_fills_three_cards_from_liked_tags_before_values(lang, text):
    got = three_liked_tags_case(25, lang)
    check_snapshot("decide", f"three_liked_tags:{lang}", got)
    assert got["kind"] == "options" and got["option_ids"] == ["ACT-0601", "ACT-0205", "ACT-0802"]
    assert got["liked"] == ["drive_cycle", "wetland_forest", "faith_history", "food"]
    assert got["question"]["text"] == text


def test_thought_names_the_focus_experience():
    assert thought_with_focus_case(2, "ja") == (
        "雨の予報に合わせ、6月28日は屋内と短い散策を軸に組みました。経産牛畜産プログラム（株式会社ロンド）を軸に、希望に合う行程を考えました。"
        "昼食には道の駅象潟「ねむの丘」を選びました。矢島口（祓川・5合目）からの移動を車で約40分として組みました。"
    )
    assert thought_with_focus_case(2, "en") == (
        "With rain forecast for Jun 28, I built the day around indoor visits and short walks. "
        "I used Breeding Cow Farming Program (Rondo) as the focus of the itinerary. "
        "For lunch, I selected Roadside Station Kisakata Nemu-no-Oka."
    )


def test_thought_mentions_at_most_two_answered_questions():
    shown = run(setup(540)).model_copy(deep=True)
    shown.first_ok = True
    shown.plan_state.history = [
        HistoryEntry(
            seq=1, kind="question", target="has_car", reason="車の有無で行ける場所が変わるため", change="車で移動するか"
        ),
        HistoryEntry(seq=2, kind="question", target="party_size", reason="人数で入る体験が変わるため", change="人数"),
        HistoryEntry(
            seq=3, kind="question", target="start_time", reason="出発の時刻で行ける所が変わるため", change="出発の時刻"
        ),
    ]
    trace = [PlanTraceRow(key="plan")]
    assert thought.plan_thought(shown, None, trace, D, "ja") == (
        "車の有無で行ける場所が変わるためので、車で移動するかを伺いました。人数で入る体験が変わるためので、人数を伺いました。"
        "10月29日は晴れの予報なので、その天気に合わせて行程を考えました。"
        "この時期は湯ノ台口と鳥海登山プログラム（株式会社ロンド）が季節外なので外しました。"
    )
    shown.plan_state.history = [
        HistoryEntry(
            seq=1,
            kind="question",
            target="has_car",
            reason="whether you drive changes which places you can reach",
            change="whether to drive",
        ),
        HistoryEntry(
            seq=2,
            kind="question",
            target="party_size",
            reason="group size changes the experiences",
            change="your group size",
        ),
        HistoryEntry(
            seq=3,
            kind="question",
            target="start_time",
            reason="the start time changes what fits",
            change="the start time",
        ),
    ]
    assert thought.plan_thought(shown, None, trace, D, "en") == (
        "Since whether you drive changes which places you can reach, I asked whether to drive. "
        "Since group size changes the experiences, I asked your group size. "
        "I planned the itinerary around the forecast of clear skies for Oct 29. "
        "I left out Mount Chokai Outer Rim Day Hike from Yunodai, Mount Chokai Hiking Program (Rondo) because they were out of season."
    )


# compute_highlights：長い節・括弧・直接の答え

TOOLS = ["入場料 大人500円 営業時間 9:00〜17:00"]


@pytest.mark.parametrize(
    "text, user, lang, expected",
    [
        (
            "料金について" + "あ" * 70 + "500円です。",
            "料金は？",
            "ja",
            [{"start": 76, "end": 80, "kind": "fact", "text": "500円"}],
        ),
        (
            "料金について" + "あ" * 70 + "500円（大人]です。",
            "料金は？",
            "ja",
            [{"start": 76, "end": 80, "kind": "fact", "text": "500円"}],
        ),
        ("はい、あります" + "あ" * 70 + "。", "ありますか？", "ja", []),
        (
            "The admission fee is " + "very " * 30 + "500 yen for adults.",
            "How much is it?",
            "en",
            [{"start": 171, "end": 178, "kind": "fact", "text": "500 yen"}],
        ),
        (
            "The admission fee for adults visiting this facility on a weekday is 500 yen including tax and all fees.",
            "How much is it?",
            "en",
            [
                {
                    "start": 0,
                    "end": 102,
                    "kind": "fact",
                    "text": "The admission fee for adults visiting this facility on a weekday is 500 yen including tax and all fees",
                }
            ],
        ),
        ("営業時間は9:00〜17:00です※詳細は不明", "営業時間は？", "ja", []),
        (
            "鳥海山は有名です、" + "あ" * 70 + "。",
            "どんなところ？",
            "ja",
            [{"start": 0, "end": 8, "kind": "answer", "text": "鳥海山は有名です"}],
        ),
        (
            "料金" + "あ" * 54 + "500円をお支払いください。",
            "料金は？",
            "ja",
            [{"start": 0, "end": 60, "kind": "fact", "text": "料金" + "あ" * 54 + "500円"}],
        ),
    ],
)
def test_highlights_for_long_clauses(text, user, lang, expected):
    assert compute_highlights(text, user, lang=lang, tool_texts=TOOLS) == expected


# repair_deterministic：箇条書きの改行・直せない言い切り・重ねた通報先

_TOOL = '{"hits":[{"chunk_text":"| 滝の小屋 | 定員30名 | 予約 0234-72-5886 | 湯ノ台口 |"}]}'
_OOS_TOOL = '{"hits": [{"chunk_text": "鳥海山は秋田県と山形県にまたがる"}]}'
_REGION_TOOL = "| 山形県 | 酒田警察署 0234-72-5882 | 119番 酒田地区消防本部 | 秋田県 | にかほ 090-8202-2787 |"


@pytest.mark.parametrize(
    "text, user, tools, region, fixed, unresolved",
    [
        (
            "滝の小屋の定員は30名です。近くの大平山荘も便利\n最後の文です。",
            "滝の小屋に泊まりたい",
            _TOOL,
            None,
            "滝の小屋の定員は30名です。\n最後の文です。",
            [],
        ),
        (
            "岩木山はナレッジの対象外です。岩木山（秋田県北西部）は名峰\n鳥海山なら案内できます。",
            "岩木山に登るプランを作って",
            _OOS_TOOL,
            None,
            "岩木山はナレッジの対象外です。\n鳥海山なら案内できます。",
            [],
        ),
        (
            "最初の文です。岩木山（秋田県北西部）はナレッジの対象外\n鳥海山なら案内できます。",
            "岩木山に登るプランを作って",
            _OOS_TOOL,
            None,
            "岩木山は、鳥海国定公園のナレッジの対象外のため、お答えできません。\n\n最初の文です。\n鳥海山なら案内できます。",
            [],
        ),
        (
            "行けます、登れます、泊まれます、入れます、利用できます、予約できます、通行できます、空いています、開いています。",
            "滝の小屋に泊まりたい",
            _TOOL,
            None,
            "行けます、登れます、泊まれます、入れます、利用できます、予約できます、通行できます、空いています、開いています。",
            [("assertion", "行けます", 0)],
        ),
        (
            "遭難したら酒田警察署（0234-72-5882）へ連絡してください。山形県では110番、119番どちらでも通報できます。",
            "鳥海山で遭難したら？",
            _REGION_TOOL,
            RegionScope("秋田県"),
            "山形県では110番、119番どちらでも通報できます。",
            [],
        ),
        (
            "緊急時は酒田警察署へ連絡してください。\n110番や119番にも通報できます。",
            "園内で怪我をしたら？秋田県",
            _REGION_TOOL,
            RegionScope("秋田県"),
            "110番や119番にも通報できます。",
            [],
        ),
        (
            "遭難したら酒田警察署（0234-72-5882）へ連絡してください。山形県では110番に通報できます。",
            "鳥海山で遭難したら？",
            _REGION_TOOL,
            RegionScope("秋田県"),
            "緊急時は110番・119番へ通報してください。山形県では110番に通報できます。",
            [],
        ),
        (
            "滝の小屋の定員は30名です。例年11月末まで営業しています。",
            "滝の小屋に泊まりたい",
            _TOOL + "紅葉の見ごろは10月下旬。花は7〜9月。",
            None,
            "滝の小屋の定員は30名です。",
            [],
        ),
    ],
)
def test_repair_deterministic_edge_cases(text, user, tools, region, fixed, unresolved):
    groups = fact_name_groups(D)
    sources = TurnSources(tool_texts=[tools], user_text=user, region=region)
    got, left = repair_deterministic(
        text, check_turn_answer(text, sources, name_groups=groups), sources, name_groups=groups
    )
    assert got == fixed
    assert [(v.kind, v.span, v.sentence) for v in left] == unresolved


# contextual_reply・rebuild_preferences：データに無い分岐を、差し替えで通す


@pytest.mark.parametrize(
    "lang, text, note, labels",
    [
        (
            "ja",
            "雨でも子どもが飽きないとこにしたい",
            "雨でも子どもが楽しめるよう、屋内で子ども連れ可の旧青山本邸の見学に替えますか？",
            ["替える", "このままで"],
        ),
        (
            "en",
            "somewhere kids can play even in the rain",
            "For rain and children, replace Maruike-sama Pond and Ushiwatari River Walk with Kyu-Aoyama Hontei Visit?",
            ["Replace", "Keep as is"],
        ),
    ],
)
def test_rain_child_offer_replaces_an_indoor_child_friendly_experience(monkeypatch, lang, text, note, labels):
    shown = run(setup(540))
    for act in D.activities.values():
        if act.indoor_outdoor == "indoor" and act.id not in activities(shown):
            monkeypatch.setitem(act.raw, "age_policy", {"note": "子ども連れ可"})
    got = contextual_reply(turn(shown=shown, text=text, lang=lang))
    check_snapshot("ctx", f"rain_child:{lang}", got.model_dump())
    assert got.change_note == note
    assert [o.label for o in got.question.options] == labels
    assert got.plan_state.weather_mode == "rain"


LIVE = Path(__file__).parents[1] / "fixtures/preference_live.json"


@pytest.mark.parametrize(
    "lang, note",
    [
        (
            "en",
            "Got it — you prefer less walking. X. I removed Geoguide Waterfall Walk (Mototaki and Naso no Shirataki) because it is a walk of about 2 hours. Back at 14:30.",
        ),
        (
            "ja",
            "歩く量は少なめがよいのですね。X.Geoguide Waterfall Walk (Mototaki and Naso no Shirataki)は約2時間歩く体験なので外しました。帰着は14:30です。",
        ),
    ],
)
def test_rebuild_preferences_adds_the_return_time_when_the_description_lacks_it(monkeypatch, lang, note):
    import json

    shown = PlanPayload.model_validate(json.loads(LIVE.read_text())["en1"][6]["plan"])
    monkeypatch.setattr(preference_feedback, "describe_change", lambda *a, **k: "X.")
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    t = PlanTurn(plan_payload=shown, user_text="x", lang=lang, now=now, weather=fair(shown.date, now=now))
    got = preference_feedback.rebuild_preferences(t, ["less_walking"], D)
    assert got.change_note == note
    check_snapshot("pref", f"back_at:{lang}", got.model_dump())
