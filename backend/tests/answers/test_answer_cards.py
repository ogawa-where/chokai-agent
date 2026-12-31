"""答えの下のカード（天気・場所）。値は予報とナレッジから写すだけ。"""

import json
from datetime import UTC, date, datetime, timezone

import pytest

from app.catalog.activity_store import get_planning_data
from app.clients import jma_client
from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.routers import chat as chat_router
from app.schemas.weather import DayForecast, WarningItem, WeatherContext
from app.usecases.accounts import accounts
from app.usecases.answers.answer_cards import activity_cards, turn_cards
from app.usecases.answers.forecast import forecast_result
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.records import conversations, turn_prep


def _ctx(days=(date(2026, 11, 2),), warnings=()):
    return WeatherContext(
        fetched_at=datetime(2026, 11, 2, 5, tzinfo=JST),
        forecast_ok=True,
        forecasts={
            p: [
                DayForecast(
                    date=d,
                    weather_code="201",
                    weather_text="くもり時々晴れ",
                    pop=40,
                    pop_periods={"00–06": 10, "06–12": 40, "12–18": 20, "18–24": 30},
                    temp_max=14,
                    temp_min=6,
                    source_area=p,
                )
                for d in days
            ]
            for p in ("050000", "060000")
        },
        forecast_issued={p: datetime(2026, 11, 2, 5, tzinfo=JST) for p in ("050000", "060000")},
        warnings=list(warnings),
    )


def _turn(text, ctx):
    return PlanTurn(user_text=text, now=datetime(2026, 11, 2, 7, tzinfo=JST), weather=ctx)


@pytest.mark.asyncio
async def test_weather_card_from_forecast_values():
    warn = WarningItem(municipality="にかほ市", kind="雷", level="advisory", name="雷注意報")
    turn = _turn("今日のにかほの天気は？", _ctx(warnings=[warn]))
    await forecast_result("今日", "にかほ", turn, Settings())
    [card] = turn.cards
    assert card == {
        "kind": "weather",
        "date": "2026-11-02",
        "area": "秋田県沿岸",
        "weather": "くもり時々晴れ",
        "weather_code": "201",
        "pop": 40,
        "temp_max": 14.0,
        "temp_min": 6.0,
        "warnings": ["雷注意報"],
        "pops": [
            {"from": 0, "to": 6, "pop": 10},
            {"from": 6, "to": 12, "pop": 40},
            {"from": 12, "to": 18, "pop": 20},
            {"from": 18, "to": 24, "pop": 30},
        ],
        "issued_at": "2026-11-02T05:00:00+09:00",
    }


@pytest.mark.asyncio
async def test_weather_cards_dedupe_and_cap_at_three():
    days = tuple(date(2026, 11, d) for d in (2, 3, 4))
    turn = _turn("", _ctx(days))
    for when in ("今日", "今日", "明日", "明後日"):  # 両地域 × 3日 → 3枚まで、同じ日・地域は1枚
        await forecast_result(when, None, turn, Settings())
    assert [(c["date"], c["area"]) for c in turn.cards] == [
        ("2026-11-02", "秋田県沿岸"),
        ("2026-11-02", "山形県庄内"),
        ("2026-11-03", "秋田県沿岸"),
    ]


@pytest.mark.asyncio
async def test_no_weather_card_when_forecast_missing():
    turn = _turn("来月の天気は？", _ctx())
    await forecast_result("11月20日", None, turn, Settings())
    assert turn.cards == []


def test_activity_cards_from_answer_text():
    data = get_planning_data()
    cards = activity_cards(
        "獅子ヶ鼻湿原ではあがりこ大王が見られます。元滝伏流水も近くです。丸池様にも寄れます。", None, "ja", data
    )
    assert len(cards) == 2  # 最大2枚、同じ場所は1枚
    first = cards[0]
    assert first["kind"] == "activity" and first["activity_id"] in data.activities
    assert first["title"] and first["line"] and first["area"] == "象潟・中島台"
    assert EditSpec.loads(first["action"]["value"]) == EditSpec(op="add", target=first["activity_id"])
    assert cards[1]["activity_id"] != first["activity_id"]


def test_activity_cards_skip_activities_already_in_plan():
    data = get_planning_data()
    [card] = activity_cards("元滝伏流水が近くです。", None, "ja", data)

    class Slot:
        activity_id = card["activity_id"]

    class Shown:
        slots = [Slot()]

    assert activity_cards("元滝伏流水が近くです。", Shown(), "ja", data) == []


def test_no_activity_cards_on_plan_turns_or_plain_text():
    turn = PlanTurn()
    assert turn_cards(turn, "元滝伏流水が近くです。", None, "ja", planned=True) == []
    assert turn_cards(turn, "鳥海山は秋田と山形にまたがる山です。", None, "ja", planned=False) == []


@pytest.mark.asyncio
async def test_cards_in_done_and_saved_meta(monkeypatch):
    async def stream(messages, plan_turn=None, **kwargs):
        plan_turn.cards.append({"kind": "weather", "date": "2026-11-02", "area": "秋田県沿岸", "weather": "晴れ"})
        yield {"event": "token", "data": {"text": "晴れの予報です。"}}
        yield {
            "event": "done",
            "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1, "context_chars_used": 0},
        }

    monkeypatch.setattr(chat_router, "stream_chat_turn", stream)
    repos = MemoryRepos()
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "Researcher", "ja", now)
    prep = await turn_prep.prepare_turn(repos, user, None, "今日の天気は？", now)
    chunks = [c async for c in chat_router._sse_stream(repos, prep, Settings())]
    done = json.loads(chunks[-1].split("data: ", 1)[1])
    assert done["cards"][0]["weather"] == "晴れ"
    saved = await repos.list_messages(prep.conversation.id)
    assert saved[-1].meta["cards"] == done["cards"]


@pytest.mark.asyncio
async def test_activity_card_saved_for_question_turn(monkeypatch):
    async def stream(messages, plan_turn=None, **kwargs):
        yield {"event": "token", "data": {"text": "元滝伏流水は苔むした岩から水が湧き出ています。"}}
        yield {
            "event": "done",
            "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1, "context_chars_used": 0},
        }

    monkeypatch.setattr(chat_router, "stream_chat_turn", stream)
    repos = MemoryRepos()
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "Researcher", "ja", now)
    prep = await turn_prep.prepare_turn(repos, user, None, "元滝ってどんなところ？", now)
    [c async for c in chat_router._sse_stream(repos, prep, Settings())]
    saved = await repos.list_messages(prep.conversation.id)
    [card] = saved[-1].meta["cards"]
    assert card["kind"] == "activity" and "元滝" in card["title"]


def test_jma_target_municipalities_cover_both_prefectures():
    assert set(jma_client.TARGET_MUNICIPALITIES.values()) == {"秋田地方気象台", "山形地方気象台"}


def test_out_of_season_activity_gets_no_card():
    """12月に7〜8月だけの海水浴場を「プランに入れる」付きのカードにしない。夏の日付なら出る。"""
    from datetime import date

    from app.catalog.activity_store import get_planning_data
    from app.usecases.answers.answer_cards import activity_cards

    text = "象潟海水浴場で海水浴を楽しめます。"
    data = get_planning_data()
    assert activity_cards(text, None, "ja", data, date(2026, 12, 14)) == []
    assert [c["title"] for c in activity_cards(text, None, "ja", data, date(2026, 8, 1))] == [
        "象潟海水浴場（にかほ市）"
    ]


def test_card_day_uses_the_conversation_visit_date_before_a_plan_exists():
    """プランの前でも、会話で決めた訪問日があれば今日ではなくその日で季節を見る（夏の相談を冬にしている人）。"""
    from datetime import date

    from app.schemas.plan import PlanState
    from app.usecases.answers.answer_cards import _card_days

    class Turn:
        now = None
        plan_state = PlanState()

    Turn.plan_state.conditions.visit_date.value = date(2027, 8, 1)
    assert _card_days(Turn, None)[0] == date(2027, 8, 1)


def test_card_day_reads_a_date_in_the_question_itself():
    from datetime import date, datetime

    from app.schemas.plan import PlanState
    from app.usecases.answers.answer_cards import _card_days
    from app.usecases.planning.core.dates import JST

    class Turn:
        now = datetime(2026, 12, 14, 10, 0, tzinfo=JST)
        plan_state = PlanState()
        user_text = "来年の8月3日に日帰りで行く予定です。象潟海水浴場はどんなところですか？"

    assert _card_days(Turn, None)[0] == date(2027, 8, 3)
    Turn.user_text = "象潟海水浴場はどんなところですか？"
    assert _card_days(Turn, None)[0] == date(2026, 12, 14)


def test_question_period_reads_a_bare_english_month_but_find_period_does_not():
    from datetime import date

    from app.usecases.planning.core.dates import find_period, question_period

    today = date(2026, 12, 17)
    assert question_period("What can I do in October?", today).start == date(2027, 10, 1)
    assert question_period("What is good in early June?", today).start == date(2027, 6, 1)
    assert question_period("May I bring a dog?", today) is None  # 助動詞の may は月ではない
    assert find_period("What can I do in October?", today) is None  # 計画の側の読み方は変えない


def test_question_period_reads_a_season_word_as_its_months():
    from datetime import date

    from app.usecases.planning.core.dates import find_period, question_period

    dec = date(2026, 12, 17)
    winter = question_period("冬にできることは？", dec)
    assert (winter.start, winter.end) == (dec, date(2027, 2, 28))  # 冬の最中は今日から
    summer = question_period("夏にしかできない体験は？", dec)
    assert (summer.start, summer.end) == (date(2027, 6, 1), date(2027, 8, 31))
    assert question_period("What are the highlights in winter?", dec).end == date(2027, 2, 28)
    assert question_period("Best things to do in spring?", dec).start == date(2027, 3, 1)
    assert question_period("冬休みの予定は？", dec).label == "冬休み"  # 休みの語句は find_period のまま
    assert find_period("冬にできることは？", dec) is None
    assert question_period("秋田から行ける場所は？", dec) is None  # 秋田の「秋」は季節ではない
    assert question_period("秋におすすめの場所は？", dec).start == date(2027, 9, 1)


def test_cards_for_a_month_question_use_that_month_not_today():
    from datetime import datetime

    hike = "象潟口（鉾立）から鳥海山・新山 日帰り登山"  # 例年 7/1〜10/10
    text = f"{hike}がおすすめです。"
    now = datetime(2026, 12, 17, 12, tzinfo=JST)
    summer = PlanTurn(user_text="7月の見どころは？", now=now)
    assert [c["title"] for c in turn_cards(summer, text, None, "ja", planned=False)] == [hike]
    winter = PlanTurn(user_text="今の時期の見どころは？", now=now)
    assert turn_cards(winter, text, None, "ja", planned=False) == []  # 12月に夏山のカードは出さない


def test_a_one_day_period_is_written_as_one_date():
    from app.usecases.answers.answer_cards import _season

    assert _season(get_planning_data().activities["ACT-0204"], "ja") == "3月8日・3月29日"


def test_card_season_is_the_window_that_covers_the_day_not_every_season():
    """矢島スキー場の期間は、訪問日に掛かる窓 1 つ（昨季と今季を並べない）。"""
    data = get_planning_data()
    text = "鳥海高原矢島スキー場は滑れます。"
    [card] = activity_cards(text, None, "ja", data, date(2026, 12, 26))
    assert card["season"] == "12月18日〜3月22日"
    [card] = activity_cards(text, None, "en", data, date(2026, 12, 26))
    assert card["season"] == "Dec 18 – Mar 22"


class _ShownOn:
    """表示中のプラン（訪問日だけ）。"""

    slots: list = []

    def __init__(self, day):
        self.date = day


def test_card_for_another_month_has_no_add_button_when_the_plan_day_is_out_of_season():
    """12/26 のプランがあるときの「10月の見どころは？」: 10月の体験のカードは出すが、冬のプランには入れられない。"""
    hike = "象潟口（鉾立）から鳥海山・新山 日帰り登山"  # 例年 7/1〜10/10
    text = f"{hike}がおすすめです。"
    now = datetime(2026, 12, 17, 12, tzinfo=JST)
    turn = PlanTurn(user_text="10月の見どころは？", now=now)
    [card] = turn_cards(turn, text, _ShownOn("2026-12-26"), "ja", planned=False)
    assert card["title"] == hike and card["action"] is None and card["season"] == "7月1日〜10月10日"
    # プランの日にも季節内なら、これまでどおりボタンが付く
    [card] = turn_cards(turn, text, _ShownOn("2027-09-20"), "ja", planned=False)
    assert card["action"] is not None
    # プランの日が決まっていない（表示中のプランが無い）ときも、これまでどおり
    [card] = turn_cards(turn, text, None, "ja", planned=False)
    assert card["action"] is not None
