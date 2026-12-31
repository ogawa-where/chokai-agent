"""Deterministic preference reasons and grounded evidence, both languages."""

from dataclasses import replace
from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.assemble import Item
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import InterestChange, PlanDayArgs
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.render_reason import reason_for
from tests.support.planning_fakes import NOW, fair, rain, state

D = get_planning_data()
DAY = date(2026, 10, 18)
MAX = {"ja": 40, "en": 60}  # 主句の長さ（カードの 1 行）


def render(lang="ja", *, cond=None, interests=None, start=2, pinned=False, mode="fair", **changes):
    st = state(DAY, **(cond or {}))
    st.interests = interests or {}
    # この会話で言った語句（理由文が引いてよいのは、ここにある語句だけ）
    st.said = [i.evidence for i in st.interests.values() if i.evidence]
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    base = replace(
        D.activities["ACT-0214"],
        primary_tag="water",
        secondary_tag=None,
        season_tags=(),
        indoor_outdoor="indoor",
        difficulty=2,
        weather=3,
        band=1,
        access_modes=(),
        raw={},
    )
    a = replace(base, **changes)
    return reason_for(Item(act=a, start=start, span=1, pinned=pinned), ctx, mode, lang=lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_main_priority_and_evidence(lang):
    said = "もっと滝を" if lang == "ja" else "more waterfalls"
    likes = {"water": Interest(mean=2, status="confirmed", evidence=said)}
    r = render(lang, interests=likes, mode="rain", weather=1, season_tags=("autumn_leaves",))
    assert r.codes == ["interest", "rain"] and said in r.clauses[0]
    assert len(r.clauses) == 2 and r.fits[0].key == "water"  # 主句＋副句1つ（別々の文）
    assert render(lang, interests=likes, pinned=True).codes == ["pinned"]
    likes["water"].evidence = "あ" * 40 if lang == "ja" else "I love waterfalls and quiet forest walks and more"
    r = render(lang, interests=likes)  # 依頼文を丸ごと引かない（長い語句は引用にせず、関心の言い方にする）
    assert len(r.clauses[0]) <= MAX[lang] and ("あ" * 10 if lang == "ja" else "I love") not in r.clauses[0]
    likes["water"].evidence = "あ" * 15 if lang == "ja" else "I love waterfalls and quiet"
    assert len(render(lang, interests=likes).clauses[0]) <= MAX[lang]
    likes["water"].status = "inferred"
    r = render(lang, interests=likes)  # 推定でも発話にある言葉は引く（code は推定のまま）
    assert r.code == "interest_inferred" and ("あ" * 10 if lang == "ja" else "I love") in r.clauses[0]
    likes["water"].evidence = "滝" if lang == "ja" else "waterfall"  # 一語だけは引かない
    r = render(lang, interests=likes)
    assert ("ありそう" if lang == "ja" else "may") in r.text and "『" not in r.text and "“" not in r.text
    likes["water"].evidence = None
    likes["water"].status = "confirmed"
    assert render(lang, interests=likes).code == "interest"
    assert render(lang, interests={"food": Interest(mean=1)}, season_tags=("autumn_leaves",)).code == "season"
    r = render(lang, interests={"food": Interest(mean=1)})
    assert r.code == "variety" and ("食" if lang == "ja" else "food") in r.text
    assert render(lang).code == "none"


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "conditions,changes,start,mode,code",
    [
        ({}, {"weather": 0}, 2, "rain", "rain"),
        ({}, {"weather": 2, "difficulty": 1, "indoor_outdoor": "outdoor"}, 2, "rain", "rain"),
        ({"youngest": "preschool"}, {"difficulty": 1}, 2, "fair", "child"),
        ({"effort": "easy"}, {"difficulty": 1}, 2, "fair", "effort"),
        ({"effort": "hard"}, {"difficulty": 3}, 2, "fair", "effort"),
        ({"has_car": False}, {"access_modes": ("route_bus",)}, 2, "fair", "transit"),
        ({}, {}, 1, "fair", "lunch"),
        ({}, {"primary_tag": "onsen"}, 2, "fair", "afternoon"),
        ({}, {"indoor_outdoor": "outdoor"}, 0, "fair", "morning"),
        ({"has_75plus": True}, {"raw": {"accessibility": {"wheelchair": "accessible"}}}, 2, "fair", "accessibility"),
        ({"wheelchair": True}, {"raw": {"accessibility": {"wheelchair": "accessible"}}}, 2, "fair", "accessibility"),
        ({}, {}, 2, "fair", "duration"),
    ],
)
def test_secondary_table(lang, conditions, changes, start, mode, code):
    r = render(lang, cond=conditions, start=start, mode=mode, **changes)
    assert r.codes == [code]
    expected = {
        "rain": ("雨でも楽しめます", "Enjoyable even in the rain"),
        "child": ("お子さん連れでも30〜45分で回れます", "Manageable with children in 30–45 min"),
        "effort": ("体力『らく』に合わせて平らな道です", "A flat route for your easy effort setting")
        if conditions.get("effort") == "easy"
        else ("体力『しっかり』に合わせて歩きごたえのある道です", "A substantial walk for your hard effort setting"),
        "transit": ("車なしでも公共交通で行けます", "Reachable by public transport without a car"),
        "lunch": ("昼の休憩をかねられます", "Doubles as a lunch break"),
        "afternoon": ("歩いたあとの午後の締めにぴったりです", "A good afternoon finish after walking"),
        "morning": ("午前の明るいうちに回れます", "Best done in the morning daylight"),
        "accessibility": ("段差が少ない道です", "A route with few steps"),
        "duration": ("所要30〜45分で、行程に収まるので選びました", "Fits the itinerary in 30–45 min"),
    }
    if code == "rain" and changes.get("weather") == 2:
        expected["rain"] = ("雨でも短い散策で済みます", "Only a short walk in the rain")
    assert r.clauses == [expected[code][lang == "en"]]
    assert r.code == "none"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_secondary_priority_and_negative_guards(lang):
    r = render(
        lang,
        interests={"water": Interest(mean=1, status="confirmed")},
        mode="rain",
        weather=1,
        difficulty=1,
        cond={"youngest": "preschool", "effort": "easy", "has_car": False},
        access_modes=("train",),
    )
    assert r.codes == ["interest", "rain", "child"] and len(r.clauses) == 3
    assert render(lang, cond={"wheelchair": True}).codes == ["duration"]
    assert "rain" not in render(lang, mode="rain", indoor_outdoor="outdoor").codes
    assert "effort" not in render(lang, cond={"effort": "hard"}, difficulty=1).codes
    assert "transit" not in render(lang, cond={"has_car": False}, access_modes=("taxi",)).codes
    assert render(lang, secondary_tag="food", interests={"food": Interest(mean=1)}).code == "interest_inferred"


def test_evidence_saved_only_from_speech_latest_and_chip_has_no_new_quote():
    st = state(DAY)
    args = PlanDayArgs(
        interest_changes=[InterestChange(tag="water", direction="like", strength="strong", evidence="滝が好き")]
    )
    out = apply_args(args, st, "滝が好き。", DAY, D)
    assert out.state.interests["water"].evidence == "滝が好き"
    out = apply_args(args, st, "温泉へ行きたい", DAY, D)
    assert "water" not in out.state.interests
    out = apply_args(PlanDayArgs(), st, "もっと滝を", DAY, D)
    assert out.state.interests["water"].evidence == "もっと滝を"
    p = plan(st, NOW, fair(DAY), PlanAction(kind="chip", chip_id="more:water"))
    assert p.plan_state.interests["water"].evidence is None
    out = apply_args(PlanDayArgs(), out.state, "滝が好き", DAY, D)
    assert out.state.interests["water"].evidence == "滝が好き"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_main_clause_fits_one_card_line_in_both_languages(lang):
    long_tag = Interest(mean=2, status="confirmed", evidence="x" * 40)
    for r in (
        render(lang, interests={"water": long_tag}),
        render(lang, interests={"water": Interest(mean=2, status="confirmed")}),
        render(lang, interests={"water": Interest(mean=1)}),
        render(lang, interests={"food": Interest(mean=1)}, season_tags=("autumn_leaves",)),
        render(lang, interests={"drive_cycle": Interest(mean=1)}),
        render(lang, pinned=True),
    ):
        assert len(r.clauses[0]) <= MAX[lang], r.clauses[0]


@pytest.mark.parametrize(
    "lang,text,quoted",
    [
        ("ja", "滝は昨日見た。もっと滝を", "もっと滝を"),
        ("ja", "温泉は昨日行った、温泉が好き", "温泉が好き"),
        ("en", "We saw a waterfall yesterday. We prefer waterfall hikes", "We prefer waterfall hikes"),
        ("en", "Next Saturday from 10 am, by car. I love waterfalls", "I love waterfalls"),  # 複数形
    ],
)
def test_explicit_preference_quotes_the_preference_sentence_not_the_first_mention(lang, text, quoted):
    out = apply_args(PlanDayArgs(), state(DAY), text, DAY, D, lang=lang)
    tag = "onsen" if "温泉" in text else "water"
    assert out.state.interests[tag].evidence == quoted


def test_explicit_preference_without_a_preference_sentence_keeps_no_quote():
    out = apply_args(PlanDayArgs(), state(DAY), "滝は昨日見た。もっと歩きたい", DAY, D)
    assert out.state.interests.get("water") is None or out.state.interests["water"].evidence is None


def test_once_per_plan_secondary_clauses_and_order_independence():
    st = state(DAY, youngest="preschool", effort="easy", has_car=False)
    st.interests = {"water": Interest(mean=1, status="confirmed"), "food": Interest(mean=2, status="confirmed")}
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    a = replace(
        D.activities["ACT-0214"],
        season_tags=(),
        difficulty=1,
        indoor_outdoor="indoor",
        access_modes=("route_bus",),
        raw={},
    )
    used = set()
    first = reason_for(Item(act=a, start=0, span=1), ctx, "fair", used=used)
    assert first.codes == ["interest", "child", "effort"] and used == {"child", "effort"}  # 副句は 2 つまで
    second = reason_for(Item(act=a, start=2, span=1), ctx, "fair", used=used)
    assert second.codes == ["interest", "transit"] and used == {"child", "effort", "transit"}  # 言い残した交通だけ
    pinned = reason_for(Item(act=a, start=1, span=1, pinned=True), ctx, "fair", used=used)
    assert pinned.codes == ["pinned"] and used == {"child", "effort", "transit"}
    # 関心の辞書の順を逆にしても同じ文（決定的）
    st2 = st.model_copy(deep=True)
    st2.interests = dict(reversed(list(st.interests.items())))
    ctx2 = PlanContext.build(D, st2, NOW, fair(DAY))
    assert reason_for(Item(act=a, start=0, span=1), ctx2, "fair", used=set()) == first
    assert (
        st.model_dump()
        == state(DAY, youngest="preschool", effort="easy", has_car=False)
        .model_copy(update={"interests": st.interests})
        .model_dump()
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("cond", ["wheelchair", "has_75plus"])
def test_inferred_accessibility_has_hedged_reason_and_plain_labels_and_needs_data(lang, cond):
    st = state(DAY, **{cond: True})
    getattr(st.conditions, cond).status = "inferred"
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    base = replace(D.activities["ACT-0214"], season_tags=(), indoor_outdoor="indoor", difficulty=2)
    r = reason_for(
        Item(act=replace(base, raw={"accessibility": {"wheelchair": "accessible"}}), start=2, span=1),
        ctx,
        "fair",
        lang=lang,
    )
    assert r.codes == ["accessibility"] and ("よさそう" if lang == "ja" else "may suit") in r.text
    assert r.fits
    assert all(word not in fit.label.lower() for fit in r.fits for word in ("推定", "inferred", "estimated"))
    assert (
        "accessibility"
        not in reason_for(Item(act=replace(base, raw={}), start=2, span=1), ctx, "fair", lang=lang).codes
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_inferred_effort_has_hedged_reason_and_plain_labels_and_is_skipped_on_baths(lang):
    st = state(DAY, effort="easy")
    st.conditions.effort.status = "inferred"
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    base = replace(
        D.activities["ACT-0214"],
        primary_tag="water",
        secondary_tag=None,
        season_tags=(),
        indoor_outdoor="indoor",
        difficulty=1,
        raw={},
        access_modes=(),
    )
    r = reason_for(Item(act=base, start=2, span=1), ctx, "fair", lang=lang)
    assert r.codes == ["effort"] and ("よさそう" if lang == "ja" else "seems") in r.text
    assert r.fits
    assert all(word not in fit.label.lower() for fit in r.fits for word in ("推定", "inferred", "estimated"))
    for bath in (replace(base, primary_tag="onsen"), replace(base, category="rest")):
        assert "effort" not in reason_for(Item(act=bath, start=2, span=1), ctx, "fair", lang=lang).codes
    st.conditions.effort.status = "confirmed"
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    r = reason_for(Item(act=base, start=2, span=1), ctx, "fair", lang=lang)
    assert r.clauses == [
        ("体力『らく』に合わせて平らな道です", "A flat route for your easy effort setting")[lang == "en"]
    ]


def test_llm_inferred_change_plus_explicit_cue_is_confirmed_and_quoted():
    args = PlanDayArgs(
        interest_changes=[InterestChange(tag="onsen", direction="like", strength="strong", evidence="温泉が好き")]
    )
    out = apply_args(args, state(DAY), "温泉が好き", DAY, D)
    i = out.state.interests["onsen"]
    assert i.status == "confirmed" and i.evidence == "温泉が好き" and i.n == 0.5
    ctx = PlanContext.build(D, out.state, NOW, fair(DAY))
    a = replace(D.activities["ACT-0214"], primary_tag="onsen", secondary_tag=None, season_tags=())
    assert reason_for(Item(act=a, start=2, span=1), ctx, "fair").clauses[0] == "『温泉が好き』と伺いました"
    args = PlanDayArgs(
        interest_changes=[InterestChange(tag="onsen", direction="like", strength="strong", evidence="温泉")]
    )
    out = apply_args(args, state(DAY), "温泉も候補に", DAY, D)  # 合図が無ければ推定のまま
    assert out.state.interests["onsen"].status == "inferred"
    args = PlanDayArgs(
        interest_changes=[InterestChange(tag="water", direction="like", strength="strong", evidence="滝")]
    )
    out = apply_args(args, state(DAY), "明日、滝の近くで", DAY, D)
    ctx = PlanContext.build(D, out.state, NOW, fair(DAY))
    a = replace(D.activities["ACT-0214"], primary_tag="water", secondary_tag=None, season_tags=())
    assert (
        reason_for(Item(act=a, start=2, span=1), ctx, "fair").clauses[0] == "滝・湧水・海に関心がありそうです"
    )  # 一語は引かない
    out = apply_args(
        PlanDayArgs(), state(DAY), "明日、子どもと滝を見たい", DAY, D
    )  # 「見たい」は願望：推定の重みで観測し、言葉は残す
    w = out.state.interests["water"]
    assert w.status == "inferred" and w.n == 0.5 and w.mean == 2 and w.evidence == "子どもと滝を見たい"
    ctx = PlanContext.build(D, out.state, NOW, fair(DAY))
    r = reason_for(Item(act=a, start=2, span=1), ctx, "fair")
    assert r.code == "interest_inferred" and r.clauses[0] == "『子どもと滝を見たい』と伺いました"
    out = apply_args(
        PlanDayArgs(), state(DAY), "Next Saturday, we'd like to see a waterfall with the kids", DAY, D, lang="en"
    )
    w = out.state.interests["water"]
    assert w.status == "inferred" and w.n == 0.5 and "like to see a waterfall" in w.evidence
    # LLM が同じ関心を入れた回は二重に観測しない（言葉だけ足す）
    args = PlanDayArgs(
        interest_changes=[InterestChange(tag="water", direction="like", strength="strong", evidence="滝")]
    )
    out = apply_args(args, state(DAY), "明日、子どもと滝を見たい", DAY, D)
    w = out.state.interests["water"]
    assert w.status == "inferred" and w.n == 0.5 and w.evidence == "滝"  # LLM の言葉があればそのまま
    assert apply_args(PlanDayArgs(), state(DAY), "滝は見たくない", DAY, D).state.interests.get("water") is None


def test_rain_plan_keeps_preference_main_clause():
    st = state(DAY)
    st.interests["food"] = Interest(mean=2, status="confirmed")
    p = plan(st, NOW, rain(DAY))
    reasons = [s.reason for s in p.slots if s.reason]
    assert any(r.code == "interest" for r in reasons)
    assert all("rain" in r.codes for r in reasons)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_inferred_party_has_hedged_reason_and_plain_labels(lang):
    st = state(DAY, youngest="preschool")
    st.conditions.youngest.status = "inferred"
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    a = replace(D.activities["ACT-0214"], season_tags=(), difficulty=1, indoor_outdoor="indoor")
    r = reason_for(Item(act=a, start=2, span=1), ctx, "fair", lang=lang)
    assert ("ようなので" if lang == "ja" else "seem") in r.text
    assert r.fits
    assert all(word not in fit.label.lower() for fit in r.fits for word in ("推定", "inferred", "estimated"))
    assert "rain" not in render(lang, mode="rain", weather=2, difficulty=1, band=3, indoor_outdoor="outdoor").codes
    assert (
        "rain"
        not in render(
            lang, mode="rain", weather=2, difficulty=1, raw={"subcategory": "レンタサイクル"}, indoor_outdoor="outdoor"
        ).codes
    )


def test_evidence_keeps_original_english_and_removes_punctuation():
    args = PlanDayArgs(
        interest_changes=[
            InterestChange(tag="water", direction="like", strength="strong", evidence="i LOVE waterfalls!")
        ]
    )
    out = apply_args(args, state(DAY), "I love waterfalls!", DAY, D, lang="en")
    assert out.state.interests["water"].evidence == "I love waterfalls"
    args.interest_changes[0].evidence = "滝" * 50
    out = apply_args(args, state(DAY), "滝" * 50, DAY, D)
    assert out.state.interests["water"].evidence == "滝" * 40


@pytest.mark.parametrize("lang,expected", [("ja", "雨でも楽しめます"), ("en", "Enjoyable even in the rain")])
def test_exact_rain_clause_and_text_join(lang, expected):
    r = render(
        lang,
        mode="rain",
        weather=1,
        cond={"youngest": "preschool"},
        difficulty=1,
        interests={"water": Interest(mean=2, status="confirmed")},
    )
    assert r.clauses[1].startswith(expected)
    from app.usecases.planning.write.render_reason import join_clauses

    assert r.text == join_clauses(r.clauses, lang)
    if lang == "ja":  # 主句は言い切りの形（「…と伺いました」）。次の句とは句点で分ける
        assert r.text.startswith(r.clauses[0] + "。" + r.clauses[1])
    assert len(r.codes) == 3


def test_english_evidence_is_clipped_at_a_word_boundary():
    text = "Next Saturday, rainy day, we would like to see a waterfall with the kids, we have a car"
    out = apply_args(PlanDayArgs(), state(DAY), text, DAY, D, lang="en")
    ev = out.state.interests["water"].evidence
    assert ev == "we would like to see a waterfall with" and len(ev) <= 40
    assert out.state.interests["water"].status == "inferred"
    from app.usecases.text import clip_words

    assert (
        clip_words("I really love the waterfalls and the quiet forest walks", 40)
        == "I really love the waterfalls and the"
    )
    assert clip_words("あ" * 45, 40) == "あ" * 40  # 分かち書きの無い言語はそのまま 40 字
