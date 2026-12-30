"""plan_day: evidence の照合・日付・関心の検査・要約の大きさ。LLM は使わない。"""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.date_proposals import resolve_date
from app.usecases.planning.read.matching import evidence_ok
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.plan_summary import SUMMARY_MAX_CHARS, plan_block_text, summarize_payload
from app.usecases.tools import ToolContext, plan_day, use_tool_context
from tests.planning_fakes import NOW, fair, state

TODAY = NOW.date()  # 日曜
DAY = date(2026, 10, 18)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


def args(**kw) -> PlanDayArgs:
    return PlanDayArgs.model_validate(kw)


# evidence の照合


def test_evidence_is_normalized_for_width_and_spaces():
    assert evidence_ok("小学２年の子", "家族3人で 小学2年の子と行きたい")
    assert evidence_ok("車 が ない", "車がないので")
    assert evidence_ok("ＡＢＣ", "abc")
    assert not evidence_ok("", "何でも")
    assert not evidence_ok("温泉が好き", "神社が好き")


def test_items_without_evidence_in_the_latest_message_are_dropped(data):
    st = state(DAY)
    a = args(
        party_size={"value": 3, "evidence": "家族3人で"},
        has_car={"value": False, "evidence": "車がない"},  # 発話に無い
        youngest={"value": "elementary_low", "evidence": "小学2年の子"},
        interest_changes=[{"tag": "onsen", "direction": "like", "strength": "strong", "evidence": "温泉好き"}],
    )
    out = apply_args(a, st, "家族3人で、小学2年の子と行きます", TODAY, data)
    c = out.state.conditions
    assert c.party_size.value == 3 and c.party_size.status == "confirmed"
    assert c.youngest.value == "elementary_low"
    assert c.has_car.value is True and c.has_car.status == "default"  # 変えていない
    assert "onsen" not in out.state.interests
    assert any(d.startswith("has_car") for d in out.dropped)
    assert any(d.startswith("interest:onsen") for d in out.dropped)


def test_at_most_two_interest_changes(data):
    msg = "神社と滝と温泉が好き"
    a = args(
        interest_changes=[
            {"tag": "faith_history", "direction": "like", "strength": "strong", "evidence": "神社"},
            {"tag": "water", "direction": "like", "strength": "strong", "evidence": "滝"},
            {"tag": "onsen", "direction": "like", "strength": "strong", "evidence": "温泉が好き"},
        ]
    )
    out = apply_args(a, state(DAY), msg, TODAY, data)
    assert set(out.state.interests) == {"faith_history", "water"}
    # 「〜が好き」と明示しているので確定にし、本人の言葉を残す
    assert all(i.status == "confirmed" and i.evidence == msg for i in out.state.interests.values())
    # 強い提案は w=W_STRONG、好き v=+2
    assert out.state.interests["water"].n == 0.5 and out.state.interests["water"].mean == 2.0


def test_confirmed_interest_is_not_reversed_but_becomes_a_chip(data):
    st = state(DAY)
    st.interests["water"] = Interest(mean=2.0, n=2.0, status="confirmed")
    a = args(
        interest_changes=[{"tag": "water", "direction": "dislike", "strength": "strong", "evidence": "滝はもういい"}]
    )
    out = apply_args(a, st, "滝はもういいかな", TODAY, data)
    assert out.state.interests["water"].mean == 2.0
    assert [c.id for c in out.chips] == ["avoid:water"]
    assert out.chips[0].label.endswith("を控えますか？")


def test_llm_avoid_becomes_a_chip(data):
    """LLM の苦手の指定は適用せず、確かめるチップにする。"""
    a = args(avoid=[{"tag": "mountain", "evidence": "山登りはしない"}])
    out = apply_args(a, state(DAY), "山登りはしないです", TODAY, data)
    assert "mountain" not in out.state.interests or not out.state.interests["mountain"].avoid
    assert "avoid:mountain" in [c.id for c in out.chips]


def test_lack_of_car_is_not_a_dislike(data):
    """「車がない」は事実で、ドライブ・自転車が嫌いという表明ではない。"""
    a = args(
        avoid=[{"tag": "drive_cycle", "evidence": "車がない"}],
        interest_changes=[{"tag": "drive_cycle", "direction": "dislike", "strength": "strong", "evidence": "車がない"}],
    )
    out = apply_args(a, state(DAY), "車がないので電車で行けるところにして", TODAY, data)
    i = out.state.interests.get("drive_cycle")
    assert i is None or (not i.avoid and i.mean >= 0)


def test_dislike_with_negative_cue_becomes_a_chip(data):
    a = args(
        interest_changes=[{"tag": "onsen", "direction": "dislike", "strength": "strong", "evidence": "温泉は苦手"}]
    )
    out = apply_args(a, state(DAY), "温泉は苦手です", TODAY, data)
    assert "onsen" not in out.state.interests
    assert "avoid:onsen" in [c.id for c in out.chips]


def test_area_hint_ignored_and_weather_mode_rain_only(data):
    """地域の指定は LLM の経路から外す。天気は根拠つきの「雨」だけ受ける。"""
    a = args(area_hint={"value": "tobishima", "evidence": "飛島"}, weather_mode={"value": "rain", "evidence": "雨でも"})
    out = apply_args(a, state(DAY), "飛島に行きたい", TODAY, data)
    assert out.state.weather_mode == "auto"  # 根拠「雨でも」が発話に無い
    # 地域は LLM の area_hint でなく、発話の地名「飛島」から決まる
    assert out.state.conditions.areas.value == ["tobishima"]
    a2 = args(weather_mode={"value": "fair", "evidence": "晴れ"})
    assert apply_args(a2, state(DAY), "晴れの日に行きたい", TODAY, data).state.weather_mode == "auto"
    a3 = args(weather_mode={"value": "rain", "evidence": "雨でも"})
    assert apply_args(a3, state(DAY), "雨でも楽しめるところ", TODAY, data).state.weather_mode == "rain"


def test_pet_left_at_home_is_not_a_pet(data):
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert safety_mentions("犬は留守番させます")["pets"][0] is False
    assert safety_mentions("犬を預けて行きます")["pets"][0] is False
    assert safety_mentions("犬を連れて行きたい")["pets"][0] is True


# 日付


def test_date_is_resolved_by_code_not_by_the_llm():
    assert resolve_date("今度の土曜", "今度の土曜、子どもと行きたい", TODAY) == date(2026, 10, 17)
    # 語句の書き換え（土曜→土曜日）でも、発話から解いた日付と同じなら採る
    assert resolve_date("今度の土曜日", "今度の土曜、子どもと", TODAY) == date(2026, 10, 17)
    # 発話に無い日付（LLM が計算した値）は採らない
    assert resolve_date("2026-10-24", "今度の土曜、子どもと", TODAY) == date(2026, 10, 17)
    assert resolve_date("10月24日", "子どもと行きたい", TODAY) is None
    # 語句が無くても発話から解ける
    assert resolve_date(None, "明日、雨でも楽しめるところ", TODAY) == date(2026, 10, 12)


def test_unresolved_date_without_state_gives_need_date():
    turn = PlanTurn(user_text="子どもと日帰りで行きたい", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(args(youngest={"value": "elementary_low", "evidence": "子ども"}), turn))
    assert p.status == "need_date"
    assert p.date_chips and p.slots == []
    assert turn.latest is p


def test_existing_date_in_state_is_kept_when_the_message_has_none(data):
    st = state(DAY)
    # 表示中のプラン（保存済み snapshot の payload）があるので「◯◯にしました」を出す
    turn = PlanTurn(
        plan_state=st,
        plan_payload=plan(st, NOW, fair(DAY), data=data),
        user_text="もっと楽にして",
        now=NOW,
        weather=fair(DAY),
    )
    p = asyncio.run(run_plan_day(args(effort={"value": "easy", "evidence": "もっと楽に"}), turn))
    assert p.status == "ok" and p.date == DAY
    assert p.plan_state.conditions.effort.value == "easy"
    assert p.change_note and "らく" in p.change_note


# ツールと要約


def test_tool_stores_payload_and_returns_a_short_summary():
    turn = PlanTurn(user_text="10月18日に車なしで、神社やお寺が好き", now=NOW, weather=fair(DAY))
    ctx = ToolContext(plan_turn=turn)
    with use_tool_context(ctx):
        out = asyncio.run(
            plan_day.ainvoke(
                {
                    "date_text": "10月18日",
                    "has_car": {"value": False, "evidence": "車なし"},
                    "interest_changes": [
                        {
                            "tag": "faith_history",
                            "direction": "like",
                            "strength": "strong",
                            "evidence": "神社やお寺が好き",
                        }
                    ],
                }
            )
        )
    assert len(out) <= SUMMARY_MAX_CHARS
    body = json.loads(out)
    assert body["status"] == "ok" and body["date"].startswith("10月18日")
    assert turn.latest is not None and turn.latest.plan_state.conditions.has_car.value is False
    titles = {s.title for s in turn.latest.slots}
    assert {s["title"] for s in body["slots"]} == titles


def test_summary_is_within_the_limit_for_many_dates(data):
    for offset in range(0, 365, 15):
        d = date.fromordinal(TODAY.toordinal() + offset)
        p = plan(state(d), NOW, fair(d), data=data)
        assert len(summarize_payload(p)) <= SUMMARY_MAX_CHARS
        assert len(plan_block_text(p, p.plan_state, data)) <= 600


def test_tool_schema_is_compact():
    from langchain_core.utils.function_calling import convert_to_openai_tool

    schema = json.dumps(convert_to_openai_tool(plan_day), ensure_ascii=False)
    assert len(schema) < 3200  # 文脈の予算。増やすなら settings の予算も見直す
    for tag in ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle"):
        assert tag in schema


def test_day_over_is_summarized_like_need_date(data):
    from datetime import datetime

    from app.usecases.answer_check import fallback_text
    from app.usecases.planning.core.dates import JST

    late = datetime(2026, 10, 11, 18, 30, tzinfo=JST)
    p = plan(state(late.date()), late, fair(late.date()), data=data)
    assert p.status == "day_over"
    body = json.loads(summarize_payload(p))
    assert body["status"] == "day_over" and "slots" not in body
    assert "別の日" in body["instruction"]
    assert "過ぎています" in fallback_text(p)
    assert "行程の時間は過ぎた" in plan_block_text(p, p.plan_state, data)


def test_slots_with_two_items_are_all_listed(data):
    from app.usecases.planning.write.change_notes import slot_titles

    for offset in range(0, 120, 7):
        d = date.fromordinal(TODAY.toordinal() + offset)
        p = plan(state(d), NOW, fair(d), data=data)
        titles = slot_titles(p)
        assert sum(len(v) for v in titles.values()) == sum(1 for s in p.slots if s.activity_id)
        block = plan_block_text(p, p.plan_state, data)
        for s in p.slots:
            if len(block) < 590:
                assert s.title in block


def test_vague_child_evidence_marks_youngest_as_inferred(data):
    a = args(youngest={"value": "preschool", "evidence": "子ども"})
    out = apply_args(a, state(DAY), "子どもと日帰りで行きたい", TODAY, data)
    assert out.state.conditions.youngest.value == "preschool"
    assert out.state.conditions.youngest.status == "inferred"
    a = args(youngest={"value": "elementary_low", "evidence": "小学2年の子"})
    out = apply_args(a, state(DAY), "小学2年の子と", TODAY, data)
    assert out.state.conditions.youngest.status == "confirmed"


# 日付・地域の取りこぼし


def test_month_weekday_is_not_replaced_by_the_weekday_inside_it():
    """「1月の第3土曜」→ 2027-01-16。LLM が「土曜」だけを渡しても今度の土曜にしない。"""
    msg = "1月の第3土曜に家族で雪遊びをしたい"
    assert resolve_date(None, msg, TODAY) == date(2027, 1, 16)
    assert resolve_date("土曜", msg, TODAY) == date(2027, 1, 16)
    assert resolve_date("1月の第3土曜", msg, TODAY) == date(2027, 1, 16)
    assert resolve_date("2027-01-16", msg, TODAY) == date(2027, 1, 16)  # 同じ日なら書き方は問わない
    # 解けない月の語句は、LLM の日付も中の曜日も採らず日付を聞く
    assert resolve_date("土曜", "1月中旬の土曜に雪遊び", TODAY) is None
    assert resolve_date("1月17日", "1月中旬に雪遊び", TODAY) is None


def test_vague_month_gives_need_date():
    turn = PlanTurn(user_text="1月中旬に家族で雪遊びをしたい", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(args(date_text="土曜"), turn))
    assert p.status == "need_date"


@pytest.mark.parametrize(
    "msg,key,value",
    [
        ("今度の日曜、犬を連れて獅子ヶ鼻湿原に行きたい", "pets", True),
        ("愛犬と行けるところ", "pets", True),
        ("明日、車椅子の母と行けるところはありますか", "wheelchair", True),
        ("明後日、両親（80代）と温泉と景色を楽しみたい", "has_75plus", True),
        ("祖父は78歳です", "has_75plus", True),
        ("3歳の子と行きたい", "youngest", "preschool"),
        ("保育園の子がいます", "youngest", "preschool"),
        ("来週の土曜、一人で鳥海山に登りたい", "party_size", 1),
    ],
)
def test_safety_conditions_are_picked_up_without_llm_args(data, msg, key, value):
    """LLM が引数を埋めなくても、安全に関わる条件はコードが発話から拾う（confirmed）。"""
    out = apply_args(args(), state(DAY), msg, TODAY, data)
    cond = getattr(out.state.conditions, key)
    assert cond.value == value and cond.status == "confirmed"


@pytest.mark.parametrize(
    "msg",
    [
        "犬は連れていかない",
        "犬は連れて行きません",
        "車椅子は不要です",
        "70代の父と",
        "15歳の子と",
        "一人ではなく家族で",
        "犬が苦手",
    ],
)
def test_negations_and_near_misses_do_not_raise_conditions(data, msg):
    c = apply_args(args(), state(DAY), msg, TODAY, data).state.conditions
    assert c.pets.value is False and c.wheelchair.value is False and c.has_75plus.value is False
    assert c.youngest.value == "none" and c.party_size.value == 2


def test_child_with_one_adult_keeps_the_party_and_infers_the_child(data):
    """「子どもを一人で連れて」：「一人で」で人数を 1 にしない。子どもの語は年齢未確定の子ども（推定）にする。"""
    from app.schemas.plan import PlanState

    c = apply_args(PlanDayArgs(), PlanState(), "子どもを一人で連れて", TODAY, data, now_minutes=600).state.conditions
    assert c.party_size.value == 2
    assert c.youngest.value == "elementary_low" and c.youngest.status == "inferred"


def test_confirmed_safety_condition_is_not_lowered_without_explicit_negation(data):
    st = state(DAY)
    st.conditions.pets.value, st.conditions.pets.status = True, "confirmed"
    # LLM が発話の別の語句を根拠に pets=false を渡しても下げない
    a = args(pets={"value": False, "evidence": "獅子ヶ鼻湿原"})
    out = apply_args(a, st, "獅子ヶ鼻湿原にも行きたい", TODAY, data)
    assert out.state.conditions.pets.value is True
    assert "pets:lower_without_negation" in out.dropped
    # 明示の否定があれば下げる
    out = apply_args(
        args(pets={"value": False, "evidence": "犬は連れていかない"}), st, "やっぱり犬は連れていかない", TODAY, data
    )
    assert out.state.conditions.pets.value is False


def test_pet_mention_keeps_pet_prohibited_places_out_of_the_plan():
    """犬連れの発話で、ペット不可の場所がプランに入った（LLM が pets を埋めなかった）。"""
    d = date(2026, 10, 18)
    turn = PlanTurn(user_text="今度の日曜、犬を連れて獅子ヶ鼻湿原に行きたい", now=NOW, weather=fair(d))
    p = asyncio.run(run_plan_day(args(date_text="今度の日曜"), turn))
    assert p.plan_state.conditions.pets.value is True
    assert p.status in ("ok", "no_plan") and p.date == d
    assert p.status != "ok" or any(s.activity_id for s in p.slots)
    data = get_planning_data()
    placed = [s.activity_id for s in p.slots if s.activity_id]
    # 地名「獅子ヶ鼻湿原」で象潟・中島台に絞るので、同伴を確かめられる体験が無ければ空になる
    assert placed or p.notes
    assert all(data.activities[a].raw.get("pets") != "prohibited" for a in placed)
    # 同じ日に pets を入れないと、ペット不可の体験が入りうる（このテストが意味を持つことの確認）
    assert any(a.raw.get("pets") == "prohibited" for a in data.activities.values())
    pets = next(a for a in p.assumptions if a.key == "pets")
    assert not pets.inferred


def test_area_from_place_names(data):
    """地域は LLM でなく発話の地名で決める。"""
    from app.usecases.planning.read.area_mentions import area_mention

    assert area_mention("10月20日に飛島へ日帰りで行きたい", data) == "tobishima"
    assert area_mention("犬を連れて獅子ヶ鼻湿原に行きたい", data) == "kisakata_nakajimadai"
    assert area_mention("鳥海山に登りたい", data) is None  # 地域にまたがる語では決めない
    assert area_mention("飛島以外で", data) is None
    assert area_mention("元滝と丸池様に行きたい", data) is None  # 2つの地域にまたがる


@pytest.mark.parametrize(
    "text, area",
    [
        # ひらがな・表記ゆれ（ヶ／ケ／が、ノ／の、様／さま）
        ("ししがはなを歩きたい", "kisakata_nakajimadai"),
        ("獅子ケ鼻湿原でブナを見たい", "kisakata_nakajimadai"),
        ("獅子が鼻に行きたい", "kisakata_nakajimadai"),
        ("丸池さまを見に行きたい", "yuza"),
        ("ほこだてで景色を見たい", "hokodate_blueline"),
        ("滝ノ小屋に泊まりたい", "sakata_yunodai"),
        ("キサカタでのんびり", "kisakata_nakajimadai"),
        # 場所名・aliases.json の別称・見どころ
        ("鉾立から少し歩きたい", "hokodate_blueline"),  # 「◯◯から」でもほかに地名が無ければ使う
        ("祓川あたりで", "yashima_haraigawa"),
        ("湯の台で紅葉を", "sakata_yunodai"),
        ("吹浦の方で", "yuza"),
        ("象潟の方で", "kisakata_nakajimadai"),
        ("竹島潟でカヌー", "nikaho_north"),
        ("あがりこ大王を見たい", "kisakata_nakajimadai"),
        ("鳥海山荘の近くで", "sakata_yunodai"),
        # 長い語が先（象潟口は鉾立。中の「象潟」は数えない）
        ("象潟口から登りたい", "hokodate_blueline"),
        # 市町村名は弱い：ほかの地名があればそちら、無ければ市町村の地域
        ("遊佐町でのんびりしたい", "yuza"),
        ("酒田市で過ごしたい", "sakata_yunodai"),
        ("酒田から飛島へ渡りたい", "tobishima"),
        ("由利本荘市の天寿酒造へ", "yashima_haraigawa"),  # 「由利本荘」の中の「本荘」は数えない
        ("象潟から鉾立へ", "hokodate_blueline"),  # 出発地より行き先
        # 決めない
        ("にかほ市で遊びたい", None),  # 3つの地域にまたがる
        ("由利本荘でカヌー", None),  # 2つの地域にまたがる
        ("象潟は避けて", None),
        ("鉾立以外で", None),
        ("ふくらはぎが痛いので楽に", None),
        ("ゆらりと過ごしたい", None),
        ("大物忌神社に行きたい", None),  # 吹浦・蕨岡・山頂にまたがる
        ("鉾立と丸池さま", None),
    ],
)
def test_area_mention_phrasings(data, text, area):
    from app.usecases.planning.read.area_mentions import area_mention

    assert area_mention(text, data) == area


# 出発・終了の語句


def test_start_text_afternoon_sets_confirmed_start(data):
    out = apply_args(args(start_text="午後から"), state(DAY), "午後から行きたい", TODAY, data)
    st = out.state.conditions.start_time
    assert (st.value, st.status) == (780, "confirmed")
    assert out.dropped == []


def test_end_text_sets_end_and_start_text_may_carry_both(data):
    from app.usecases.planning.core.dates import sun_times

    out = apply_args(args(start_text="14時に出て夕方まで"), state(DAY), "14時に出て夕方まで", TODAY, data)
    c = out.state.conditions
    assert c.start_time.value == 840
    assert c.end_time.value == min(17 * 60, sun_times(DAY).sunset)
    out = apply_args(args(end_text="15時までに帰る"), state(DAY), "15時までに帰る", TODAY, data)
    assert (out.state.conditions.end_time.value, out.state.conditions.end_time.status) == (900, "confirmed")


def test_start_now_uses_now_minutes_today_and_9_otherwise(data):
    out = apply_args(args(start_text="今から"), state(TODAY), "今から", TODAY, data, now_minutes=610)
    assert out.state.conditions.start_time.value == 610
    out = apply_args(args(start_text="今から"), state(DAY), "今から", TODAY, data, now_minutes=610)
    assert out.state.conditions.start_time.value == 540


def test_unknown_time_text_is_dropped(data):
    out = apply_args(args(start_text="そのうち"), state(DAY), "そのうち", TODAY, data)
    assert out.state.conditions.start_time.status == "default"
    assert any(d.startswith("start_text:") for d in out.dropped)


def test_too_late_start_is_dropped_without_exception(data):
    out = apply_args(args(start_text="18時から"), state(DAY), "18時から", TODAY, data)
    assert out.state.conditions.start_time.status == "default"
    assert any(d.startswith("start_time:") and "遅すぎ" in d for d in out.dropped)
    # 今日・今が遅い「今から」も落とす（engine の day_over が話す）
    out = apply_args(args(start_text="今から"), state(TODAY), "今から", TODAY, data, now_minutes=1000)
    assert out.state.conditions.start_time.status == "default"
    assert any(d.startswith("start_time:") for d in out.dropped)


def test_run_plan_day_passes_now_minutes():
    from datetime import datetime

    from app.usecases.planning.core.dates import JST

    turn = PlanTurn(
        plan_state=state(TODAY),
        user_text="今から行きたい",
        now=datetime(2026, 10, 11, 10, 40, tzinfo=JST),
        weather=fair(TODAY),
    )
    p = asyncio.run(run_plan_day(args(start_text="今から"), turn))
    assert p.plan_state.conditions.start_time.value == 640


def test_day_over_wording_is_date_aware(data):
    from datetime import datetime

    from app.usecases.answer_check import fallback_text
    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.write.answer_text import DAY_OVER_TEXT, plan_answer_text

    late = datetime(2026, 10, 11, 18, 30, tzinfo=JST)
    p = plan(state(late.date()), late, fair(late.date()), data=data)
    assert p.status == "day_over"
    assert plan_answer_text(p, "", data) == DAY_OVER_TEXT and DAY_OVER_TEXT.startswith("今日")

    st = state(DAY)
    st.conditions.start_time.value, st.conditions.start_time.status = 16 * 60 + 40, "confirmed"
    p = plan(st, NOW, fair(DAY), data=data)
    assert p.status == "day_over"
    for text in (
        plan_answer_text(p, "", data),
        fallback_text(p),
        plan_block_text(p, p.plan_state, data),
        json.loads(summarize_payload(p))["instruction"],
    ):
        assert "今日" not in text, text
    assert plan_answer_text(p, "", data).startswith("その日は")
    assert "その日は" in plan_block_text(p, p.plan_state, data)


TOO_LATE_NOTE = "18:00 の出発ではその日の行程は組めません（終了 16:58 まで）。出発を早めるか別の日を選んでください"


def test_too_late_start_is_told_in_notes_and_text(data):
    from app.usecases.planning.write.answer_text import plan_answer_text

    out = apply_args(args(start_text="18時から"), state(DAY), "18時から", TODAY, data)
    assert out.warnings == [TOO_LATE_NOTE]
    turn = PlanTurn(user_text="10月18日、18時から", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(args(date_text="10月18日", start_text="18時から"), turn))
    assert p.status == "ok" and TOO_LATE_NOTE in p.notes
    assert TOO_LATE_NOTE in plan_answer_text(p, turn.user_text, data)


def test_too_late_start_keeps_the_earlier_confirmed_start(data):
    from app.usecases.planning.write.answer_text import plan_answer_text

    st = state(DAY)
    st.conditions.start_time.value, st.conditions.start_time.status = 600, "confirmed"
    out = apply_args(args(start_text="18時から"), st, "18時から", TODAY, data)
    assert (out.state.conditions.start_time.value, out.state.conditions.start_time.status) == (600, "confirmed")
    assert out.warnings == [TOO_LATE_NOTE]
    turn = PlanTurn(plan_state=st, user_text="18時から", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(args(start_text="18時から"), turn))
    assert p.plan_state.conditions.start_time.value == 600
    assert TOO_LATE_NOTE in p.notes and TOO_LATE_NOTE in plan_answer_text(p, turn.user_text, data)


# 英語の質問・別の日の合図


@pytest.mark.parametrize(
    "msg",
    [
        "What time does Apon Nishihama close?",
        "Is there parking at Mototaki?",
        "How much is the admission?",
        "When does the visitor center open",
        "Do they have a restroom?",
        "Could you tell me the phone number?",
    ],
)
def test_english_fact_question_asks_fact_beyond_plan(msg):
    from app.usecases.planning.read.request_kind import asks_fact_beyond_plan

    assert asks_fact_beyond_plan(msg) is True


@pytest.mark.parametrize(
    "msg",
    [
        "Make the afternoon an onsen.",
        "I want to go to an onsen in the afternoon",
        "Please add a waterfall",
        "I'd prefer something easier",
        "Replace the morning with Shishigahana",
    ],
)
def test_english_request_is_not_a_fact_question(msg):
    from app.usecases.planning.read.request_kind import asks_fact_beyond_plan

    assert asks_fact_beyond_plan(msg) is False


@pytest.mark.parametrize(
    "msg,date_changed,expected",
    [
        ("Could you also make a plan for Sunday?", True, True),
        ("another day as well", False, True),
        ("one more day please", False, True),
        ("a plan for a different day too", False, True),
        ("Actually, let's make it Sunday", True, False),
        ("Sunday instead", True, False),
        ("I also want an onsen", False, False),
        ("Tomorrow is too rainy, how about Saturday?", True, False),
        ("Saturday is too busy for us, can we change it to Sunday?", True, False),
        ("Also, can we do it on Saturday instead?", True, False),
        ("Can we also do Sunday instead?", True, False),
        ("Sunday instead as well", True, False),
        ("A plan for Sunday too!", True, True),
        ("A plan for Sunday as well", True, True),
    ],
)
def test_english_wants_another_plan(msg, date_changed, expected):
    from app.usecases.planning.read.request_kind import wants_another_plan

    assert wants_another_plan(msg, date_changed) is expected


@pytest.mark.parametrize(
    "msg,expected",
    [
        ("What time does it close?", True),
        ("Make the afternoon an onsen.", False),
        ("Is tomorrow sunny?", True),
    ],
)
def test_english_asks_about_shown_plan(msg, expected):
    from app.usecases.planning.read.request_kind import asks_about_shown_plan

    assert asks_about_shown_plan(msg, TODAY) is expected


@pytest.mark.parametrize(
    "msg,expected",
    [
        ("How about tomorrow?", True),
        ("Can we change it to Sunday?", True),
        ("Is tomorrow OK?", True),
        ("Let's make it Saturday", True),
        ("Sunday?", True),
        ("Switch to Oct 25", True),
        ("Sunday then", True),
        ("Tomorrow instead?", True),
        ("Next Saturday, please", True),
        ("Would tomorrow work?", True),
        ("I'd rather go on Sunday", True),
        ("Is tomorrow sunny?", False),
        ("Will it rain on Sunday?", False),
        ("Is it OK to bring a dog tomorrow?", False),
        ("Is it ok if we go tomorrow?", False),
        ("Is it open tomorrow, ok?", False),
        ("Will it rain rather than snow tomorrow?", False),
    ],
)
def test_english_proposes_date(msg, expected):
    """英語の日付の提案の合図と、日付の語句だけの発話。天気の問いは提案ではない。"""
    from app.usecases.planning.read.date_proposals import proposes_date

    assert proposes_date(msg, TODAY) is expected


UNPARSED_EN = "I couldn't read the date or time in your message. Choose a suggested date or write it like 'tomorrow' or 'from 2 pm'."
UNPARSED_JA = "日付や時刻の語句を読み取れませんでした。日付の候補を選ぶか『明日』『14時から』のように書いてください"


@pytest.mark.parametrize(
    ("text", "lang", "hint"),
    [
        ("Let's go on Feb 30", "en", UNPARSED_EN),
        ("２月３０日に行きたい", "ja", UNPARSED_JA),
    ],
)
def test_unparsed_datetime_without_shown_plan(data, text, lang, hint):
    """未解決の語句は既存の答えに一行足す。"""
    from app.usecases.planning.write.answer_text import plan_answer_text

    turn = PlanTurn(user_text=text, now=NOW, weather=fair(DAY), lang=lang)
    p = asyncio.run(run_plan_day(args(), turn))
    assert p.status == "need_date"
    assert p.notes[-1] == hint
    assert p.notes[0] != hint
    answer = plan_answer_text(p, text, data, lang=lang)
    assert answer.splitlines()[-1] == hint
    assert len(answer.splitlines()) == 2


@pytest.mark.parametrize(
    ("text", "has_hint", "start"),
    [
        ("2", True, None),
        (" ２ ", True, None),
        ("the 32nd", True, None),
        ("From 2 pm", False, 840),
        ("tomorrow", False, None),
        ("hello", False, None),
        ("18:00", False, None),
    ],
)
def test_unparsed_datetime_need_time(data, text, has_hint, start):
    from app.usecases.planning.write.answer_text import plan_answer_text

    st = state(date(2026, 10, 12))
    shown = plan(st, NOW, fair(TODAY), data=data, lang="en")
    assert shown.status == "need_time"
    assert shown.plan_state.prompted_time is True
    turn = PlanTurn(
        plan_state=shown.plan_state, plan_payload=shown, user_text=text, now=NOW, weather=fair(TODAY), lang="en"
    )
    p = asyncio.run(run_plan_day(args(), turn))
    assert (UNPARSED_EN in p.notes) is has_hint
    answer = plan_answer_text(p, text, data, lang="en")
    assert (UNPARSED_EN in answer) is has_hint
    if has_hint:
        assert p.status == "need_time"
        assert p.notes[0] == shown.notes[0]
        assert p.notes[-1] == UNPARSED_EN
        assert answer.splitlines()[-1] == UNPARSED_EN
    if start is not None:
        assert p.status == "ok"
        assert p.plan_state.conditions.start_time.value == start


@pytest.mark.parametrize("lang", ["en", "ja"])
@pytest.mark.parametrize("status", ["need_time", "need_date"])
@pytest.mark.parametrize(
    "time_args",
    [
        {"start_text": "2 pm"},
        {"start_text": "14:00"},
        {"start_text": "14時"},
        {"start_text": "from 2"},
        {"end_text": "4 pm"},
        {"start_text": "2 pm", "end_text": "4 pm"},
    ],
)
def test_bare_number_answer_ignores_llm_start_text(data, lang, status, time_args):
    """聞き返しへの裸の数字の答えに LLM が時刻を補っても採らない。

    need_time への "2" に LLM が start_text を入れ、14:00 で組んでいた。
    """
    from app.usecases.planning.write.answer_text import plan_answer_text

    st = state(date(2026, 10, 12)) if status == "need_time" else state(None)
    shown = plan(st, NOW, fair(TODAY), data=data, lang=lang)
    assert shown.status == status
    turn = PlanTurn(
        plan_state=shown.plan_state, plan_payload=shown, user_text="2", now=NOW, weather=fair(TODAY), lang=lang
    )
    original_args = args(**time_args)
    p = asyncio.run(run_plan_day(original_args, turn))
    assert p.status == status
    assert (UNPARSED_EN if lang == "en" else UNPARSED_JA) in p.notes
    assert set(turn.dropped) == {f"{key}:{value}" for key, value in time_args.items()}
    assert original_args == args(**time_args)
    visible = "\n".join(p.notes) + plan_answer_text(p, "2", data, lang=lang) + plan_block_text(p, p.plan_state, data)
    assert "start_text:" not in visible and "end_text:" not in visible


@pytest.mark.parametrize("text", ["We'll be back by 4 pm", "What time on the 25th?"])
def test_unparsed_datetime_shown_ok_does_not_read_text(data, text):
    st = state(DAY)
    shown = plan(st, NOW, fair(DAY), data=data, lang="en")
    assert shown.status == "ok"
    turn = PlanTurn(plan_state=st, plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang="en")
    p = asyncio.run(run_plan_day(args(), turn))
    assert UNPARSED_EN not in p.notes
    assert turn.question is text.startswith("What")
    # 明示の帰着時刻は、表示中のプランへの直しとして読む。
    if text.startswith("We'll"):
        assert p.plan_state.conditions.end_time.value == 16 * 60
        assert p.edit_result["changed"]
    else:
        assert p.plan_state.conditions.end_time == shown.plan_state.conditions.end_time


def test_unparsed_datetime_period_chips_have_no_hint():
    turn = PlanTurn(user_text="late October", now=NOW, weather=fair(DAY), lang="en")
    p = asyncio.run(run_plan_day(args(), turn))
    assert p.status == "need_date" and p.date_chips
    assert all(c.date.month == 10 and c.date.day >= 21 for c in p.date_chips)
    assert UNPARSED_EN not in p.notes


@pytest.mark.parametrize("lang,hint", [("en", UNPARSED_EN), ("ja", UNPARSED_JA)])
def test_unparsed_datetime_keeps_existing_answer(data, lang, hint):
    from app.usecases.planning.write.answer_text import plan_answer_text

    p = plan(state(DAY), NOW, fair(DAY), data=data, lang=lang)
    p.change_note = "(The plan did not change)" if lang == "en" else "（プランは変わりませんでした）"
    before = plan_answer_text(p, "", data, lang=lang)
    p.notes.insert(0, hint)
    assert plan_answer_text(p, "", data, lang=lang) == before + "\n" + hint


def test_unparsed_datetime_resolved_unchanged_time_has_no_hint(data):
    st = state(DAY, start_time=840)
    out = apply_args(args(), st, "From 2 pm", TODAY, data, time_from_text=True, lang="en")
    assert out.state.conditions.start_time.value == 840
    assert not out.hints


def test_unparsed_datetime_hint_is_separate_from_warnings(data):
    out = apply_args(args(), state(None), "Feb 30", TODAY, data, lang="en")
    assert out.hints == [UNPARSED_EN]
    assert out.warnings == []


def test_unparsed_datetime_without_multi_day_cue(data):
    out = apply_args(args(), state(None), "2月30日に", TODAY, data, lang="ja")
    assert out.state.conditions.visit_date.value is None
    assert out.hints == [UNPARSED_JA]


@pytest.mark.parametrize(
    ("text", "status", "expected"),
    [
        ("2", "need_time", True),
        (" ２５ ", "need_date", True),
        ("2", "ok", False),
        ("2", None, False),
        ("123", "need_time", False),
        ("go 2", "need_date", False),
    ],
)
def test_unparsed_datetime_bare_number_only_while_asking(text, status, expected):
    from app.usecases.planning.read.request_kind import bare_number_while_asking

    assert bare_number_while_asking(text, status) is expected


@pytest.mark.parametrize("text", ["25/10", "13/10"])
def test_final_review_unresolved_numeric_date_keeps_asking(data, text):
    """解けない月日で既定の9時に進まない。"""
    shown = plan(state(date(2026, 10, 12)), NOW, fair(TODAY), data=data, lang="en")
    turn = PlanTurn(
        plan_state=shown.plan_state, plan_payload=shown, user_text=text, now=NOW, weather=fair(TODAY), lang="en"
    )
    p = asyncio.run(run_plan_day(args(), turn))
    assert p.status == "need_time"
    assert p.notes[-1] == UNPARSED_EN


@pytest.mark.parametrize("lang,hint", [("en", UNPARSED_EN), ("ja", UNPARSED_JA)])
@pytest.mark.parametrize("warnings", [[], ["warning"]])
def test_final_review_need_time_notes_order(data, monkeypatch, lang, hint, warnings):
    """警告・問い・ヒントの順を守る。"""

    original = apply_args

    def with_warnings(*a, **kw):
        applied = original(*a, **kw)
        applied.warnings.extend(warnings)
        return applied

    for name in ("run.plan_build_stages", "run.plan_readers", "run.pending_answers"):
        monkeypatch.setattr(f"app.usecases.planning.{name}.apply_args", with_warnings)
    shown = plan(state(date(2026, 10, 12)), NOW, fair(TODAY), data=data, lang=lang)
    turn = PlanTurn(
        plan_state=shown.plan_state, plan_payload=shown, user_text="2", now=NOW, weather=fair(TODAY), lang=lang
    )
    p = asyncio.run(run_plan_day(args(), turn))
    assert p.status == "need_time"
    assert p.notes == [*warnings, *shown.notes, hint]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("車いすは使いません", {"wheelchair": False}),
        ("車いすは使っていない", {"wheelchair": False}),
        ("My mother uses a wheelchair", {"wheelchair": True}),
        ("My father is 80 years old", {"has_75plus": True}),
        ("my 80-year-old father", {"has_75plus": True}),
        ("no dog this time", {"pets": False}),
        ("without the wheelchair", {"wheelchair": False}),
        ("we’re leaving the dog at home", {"pets": False}),
        ("5 years old", {"youngest": "preschool"}),
        ("I'm travelling alone", {"party_size": 1}),
        ("alone with my mother", {}),
        # アクセシビリティの質問も車椅子の条件を示すものとして扱う。
        ("Is the trail wheelchair accessible?", {"wheelchair": True}),
    ],
)
def test_round1_safety_word_parity(data, text, expected):
    """安全条件は空の LLM 引数でも語から決める。"""
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert {k: v[0] for k, v in safety_mentions(text).items()} == expected
    out = apply_args(args(), state(DAY), text, TODAY, data)
    for key, value in expected.items():
        assert getattr(out.state.conditions, key).value == value


@pytest.mark.parametrize(
    "text,expected",
    [
        ("日曜も作って", True),
        ("来週も頼む", True),
        ("土曜日も組んで", True),
        ("日曜にして", False),
        ("日曜も晴れる？", False),
    ],
)
def test_round1_additional_day(text, expected):
    """曜日・週も追加の合図にし、質問は優先する。"""
    from app.usecases.planning.read.request_kind import wants_another_plan

    assert wants_another_plan(text, date_changed=True) is expected


def test_round1_fact_question_keeps_shown_payload(data):
    """変更のない事実質問は plan イベント用の payload を積まない。"""
    st = state(DAY)
    shown = plan(st, NOW, fair(DAY), data=data)
    turn = PlanTurn(plan_state=st, plan_payload=shown, user_text="丸池様の水はなぜ青いの？", now=NOW, weather=fair(DAY))
    payload = asyncio.run(run_plan_day(args(), turn))
    assert turn.question is True
    assert payload == shown
    assert turn.payloads == []


@pytest.mark.parametrize(
    "text,key,value",
    [
        ("the dog will stay home", "pets", False),
        ("our dog stays behind this time", "pets", False),
        ("my mother's wheelchair won't be coming", "wheelchair", False),
        ("the dog is coming with us", "pets", True),
        ("the dog is coming with us but will stay home", "pets", True),
    ],
)
def test_round2_safety_after(data, text, key, value):
    out = apply_args(args(), state(DAY, **{key: True}), text, TODAY, data)
    assert getattr(out.state.conditions, key).value is value


JA_DAY_TRIP = "このシステムは日帰りのプランだけを組みます。宿泊は含めず、1日分としてご案内します"
EN_DAY_TRIP = "This assistant plans a single day trip. I'll plan one day and leave the overnight stay out."


@pytest.mark.parametrize(
    "text,lang,hint,offset",
    [
        ("鳥海山で一泊二日の旅行プランを作って", "ja", JA_DAY_TRIP, None),
        ("2泊3日で回りたい", "ja", JA_DAY_TRIP, None),
        ("２泊３日で回りたい", "ja", JA_DAY_TRIP, None),
        ("We want to stay overnight near Mt. Chokai, please plan 2 days", "en", EN_DAY_TRIP, None),
        ("in 3 days", "en", None, 3),
        ("3 days from now", "en", None, 3),
        ("the day after tomorrow", "en", None, 2),
        ("2 adults", "en", None, None),
        ("明後日に一泊で", "ja", JA_DAY_TRIP, 2),
    ],
)
def test_round2_day_trip_hint(data, text, lang, hint, offset):
    from datetime import timedelta

    out = apply_args(args(), state(None), text, TODAY, data, lang=lang)
    assert out.hints == ([hint] if hint else [])
    assert out.state.conditions.visit_date.value == (None if offset is None else TODAY + timedelta(days=offset))
    turn = PlanTurn(plan_state=state(None), user_text=text, now=NOW, weather=fair(TODAY), lang=lang)
    payload = asyncio.run(run_plan_day(args(), turn))
    if hint:
        assert hint in payload.notes  # Travel guidance no longer occupies the first note.
        assert payload.notes.count(hint) == 1
        if offset is None:
            assert payload.status == "need_date"
            assert len(payload.notes) >= 2


def test_round2_hint_does_not_restart_time_question(data):
    shown = plan(state(TODAY), NOW, fair(TODAY), data=data, lang="en")
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown,
        user_text="From 2 pm, staying overnight",
        now=NOW,
        weather=fair(TODAY),
        lang="en",
    )
    payload = asyncio.run(run_plan_day(args(), turn))
    assert payload.status == "ok"
    assert payload.notes[-1] == EN_DAY_TRIP


@pytest.mark.parametrize(
    "text",
    [
        "hot dog",
        "corn dog",
        "chili dog",
        "cat café",
        "cat cafe",
        "dog stand",
        "dog food",
        "dog park",
        "dog show",
        "cat museum",
        "cat island",
        "cat statue",
        "cat themed café",
        *[
            "solo " + word
            for word in (
                "artist",
                "exhibition",
                "exhibit",
                "concert",
                "album",
                "show",
                "performance",
                "climb",
                "climber",
                "climbing",
            )
        ],
    ],
)
def test_review_safety_compounds(data, text):
    """観光対象を確認済みの同行条件にしない。"""
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert safety_mentions(text) == {}
    previous = state(DAY, party_size=3, pets=False)
    out = apply_args(args(), previous, text, TODAY, data)
    assert out.state.conditions.party_size == previous.conditions.party_size
    assert out.state.conditions.pets == previous.conditions.pets
    assert not out.changed


@pytest.mark.parametrize("text", ["climbing solo", "hike alone"])
def test_review_solo_safety_positive(text):
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert safety_mentions(text)["party_size"][0] == 1


@pytest.mark.parametrize(
    "text,lang,hint",
    [
        ("泊まりはできますか？", "ja", JA_DAY_TRIP),
        ("Can we stay overnight?", "en", EN_DAY_TRIP),
    ],
)
def test_review_question_keeps_day_trip_hint(data, text, lang, hint):
    """表示済みプランへの質問でも説明を保持する。"""
    st = state(DAY)
    shown = plan(st, NOW, fair(DAY), data=data, lang=lang)
    turn = PlanTurn(plan_state=st, plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang)
    assert asyncio.run(run_plan_day(args(), turn)) == shown
    assert turn.question is True
    assert turn.hints == [hint]
    assert turn.payloads == []


@pytest.mark.parametrize(
    ("text", "lang", "tag", "direction"),
    [
        ("もっと歴史のある所がいい", "ja", "faith_history", "like"),
        ("温泉は避けたい", "ja", "onsen", "avoid"),
        ("I want more history", "en", "faith_history", "like"),
        ("Less food please", "en", "food", "avoid"),
    ],
)
def test_explicit_preference_without_llm_matches_chip(data, text, lang, tag, direction):
    """空引数でも明示の好みはチップと同じ。"""
    from app.schemas.plan import PlanAction
    from app.usecases.planning.apply.preferences import apply_action

    st = state(DAY)
    out = apply_args(args(), st, text, TODAY, data, lang=lang)
    chip = apply_action(
        st,
        PlanAction(kind="chip", chip_id=f"{'more' if direction == 'like' else 'avoid'}:{tag}"),
        today=TODAY,
        data=data,
        current_area=None,
        current_slots={},
        lang=lang,
    )
    # spoken preferences retain evidence; chips have no spoken words.
    assert {k: v.model_dump(exclude={"evidence"}) for k, v in out.state.interests.items()} == {
        k: v.model_dump(exclude={"evidence"}) for k, v in chip.state.interests.items()
    }
    assert out.state.interests[tag].evidence == (text if direction == "like" else None)
    assert chip.state.interests[tag].evidence is None
    assert out.notes == [chip.change_note]
    assert out.changed
    assert st.interests == {}


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("歴史のある所", "ja"),
        ("もっと歴史のある所はありますか？", "ja"),
        ("温泉にして一泊したい", "ja"),
        ("日帰りで温泉がいい", "ja"),
        ("history", "en"),
        ("Want more history?", "en"),
        ("I want food overnight", "en"),
        ("I love bathrobes", "en"),
    ],
)
def test_explicit_preference_guards(data, text, lang):
    out = apply_args(args(), state(DAY), text, TODAY, data, lang=lang)
    assert not out.state.interests


def test_explicit_preference_does_not_double_llm_observation(data):
    a = args(interest_changes=[dict(tag="faith_history", direction="like", strength="strong", evidence="歴史")])
    out = apply_args(a, state(DAY), "もっと歴史のある所がいい", TODAY, data)
    assert out.state.interests["faith_history"].n == 0.5  # 観測は 1 回
    # 明示の好みの語があるので確定にし、本人の言葉を残す
    assert out.state.interests["faith_history"].status == "confirmed"
    assert out.state.interests["faith_history"].evidence == "もっと歴史のある所がいい"
    assert len(out.notes) == 1


def test_explicit_preference_ignores_words_only_in_shown_activity_name(data):
    out = apply_args(args(), state(DAY), "元滝伏流水をもっと", TODAY, data, shown_activity_names=("元滝伏流水",))
    assert not out.state.interests
    out = apply_args(
        args(), state(DAY), "元滝伏流水よりもっと水がいい", TODAY, data, shown_activity_names=("元滝伏流水",)
    )
    assert out.state.interests["water"].status == "confirmed"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("午後は温泉にして。丸池様の水はなぜ青いの？", True),
        ("午後は温泉にできますか？", False),
        ("Make the afternoon an onsen. Why is the water of Maruike blue?", True),
        ("Why is the water blue?", False),
        ("Make the afternoon an onsen. Why is the water blue", True),
        ("温泉にして！駐車場はありますか", True),
        ("温泉にして\nWhere is the parking", True),
        ("温泉にして。静かな所がいい。", False),
    ],
)
def test_question_clause_after_request(text, expected):
    """単節の疑問形要望は別節に数えない。"""
    from app.usecases.planning.read.request_kind import has_question_clause_after_request

    assert has_question_clause_after_request(text) is expected


# 車の有無と「午前から」を発話の語から拾う


@pytest.mark.parametrize(
    "text,value",
    [
        ("来週の土曜、雨でも子どもと滝を見たい。車あり", True),
        ("車で行きます", True),
        ("レンタカーを借ります", True),
        ("マイカーで", True),
        ("車なしで、明日の午前から", False),
        ("車がないので", False),
        ("電車で行きます", False),
        ("公共交通機関で回りたい", False),
        ("レンタカーはなし", False),
        ("Next Saturday, rainy day, waterfall with kids, we have a car", True),
        ("We'll be driving", True),
        ("by car", True),
        ("without a car", False),
        ("We don't have a car", False),
        ("by train and bus", False),
    ],
)
def test_car_is_read_from_words_when_llm_omits_it(data, text, value):
    from app.usecases.planning.read.condition_mentions import car_mention

    assert car_mention(text)[0] is value
    out = apply_args(args(), state(DAY), text, TODAY, data)
    assert out.state.conditions.has_car.value is value
    assert out.state.conditions.has_car.status == "confirmed"


@pytest.mark.parametrize(
    "text", ["電車で行きます", "駐車場はありますか", "車椅子で行きます", "自転車で回る", "明日、子どもと滝を見たい"]
)
def test_car_words_do_not_fire_on_other_vehicles(text):
    from app.usecases.planning.read.condition_mentions import car_mention

    assert car_mention(text) in (None, (False, "電車で"))


def test_morning_start_words_set_nine(data):
    for text in ("車なしで、明日の午前から", "明日は午前中から回りたい", "午前中に出発したい"):
        out = apply_args(args(), state(DAY), text, TODAY, data, time_from_text=True)
        assert out.state.conditions.start_time.value == 9 * 60, text
    out = apply_args(args(), state(DAY), "午前中には戻りたい", TODAY, data, time_from_text=True)
    assert out.state.conditions.start_time.value != 9 * 60 or out.state.conditions.start_time.status == "default"


@pytest.mark.parametrize("start_text", ["午前", "明日の午前", "morning"])
def test_unparsable_llm_time_text_falls_back_to_the_utterance(data, start_text):
    out = apply_args(
        args(start_text=start_text), state(DAY), "車なしで、明日の午前から", TODAY, data, time_from_text=True
    )
    assert out.state.conditions.start_time.value == 9 * 60
    assert f"start_text:{start_text}" in out.dropped


@pytest.mark.parametrize("text", ["エリアは外して", "どこでもいい", "Remove the area restriction", "Anywhere is fine"])
def test_clear_selected_areas(data, text):
    st = state(DAY)
    st.conditions.areas.value = ["yuza"]
    result = apply_args(args(), st, text, TODAY, data)
    assert result.state.conditions.areas.value == []
    assert "areas" not in result.state.model_dump()["conditions"]


@pytest.mark.parametrize("text", ["仁賀保と遊佐で", "Konoura and Yuza"])
def test_apply_multiple_selected_areas(data, text):
    result = apply_args(args(), state(DAY), text, TODAY, data)
    assert set(result.state.conditions.areas.value) == {"nikaho_north", "yuza"}
