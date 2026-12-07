"""計画71 第2周-A：聞き取り（プランの前）の残り。段ごと（過ごし方・体験・日付・時間・出発地のカード中）に ja/en で確かめる。"""
from datetime import date, datetime

import pytest
from planning_fakes import fair, rain

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanState
from app.usecases import plan_day as p
from app.usecases.chat_turn.plan_narration import chat_plan_text
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.apply.intake_answer import fully_read, remarks, topic
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.origin import stated_origin
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day

DATA = get_planning_data()
SETTINGS = Settings(question_writer=False)
NOW = datetime(2026, 10, 30, 8, tzinfo=JST)
DAY = date(2026, 10, 31)


class Talk:
    """実機の通しと同じ入口（answer_pending_intake → 読めなければ plan_day）で1ターンずつ進める。"""

    def __init__(self, lang='ja', now=NOW, weather=None, offer=True):
        self.shown, self.lang, self.now, self.offer = None, lang, now, offer
        self.weather = weather or fair(DAY, now=now)
        self.bubbles, self.users = [], []

    async def say(self, text, args=None):
        turn = PlanTurn(plan_payload=self.shown, user_text=text, now=self.now, weather=self.weather, lang=self.lang,
                          intake_questions=True, offer_options=self.offer,
                          prev_assistant=self.bubbles[-1] if self.bubbles else '', recent_assistant=self.bubbles[-3:],
                          prev_user=self.users[-1] if self.users else '')
        out = await answer_pending_intake(turn, SETTINGS) if self.shown else None
        if out is None:
            out = await run_plan_day(args or PlanDayArgs(), turn, SETTINGS)
        self.shown = out
        self.bubbles.append(chat_plan_text(out, turn, SETTINGS))
        self.users.append(text)
        return out

    @property
    def c(self):
        return self.shown.plan_state.conditions

    @property
    def bubble(self):
        return self.bubbles[-1]

    @property
    def card(self):
        return self.shown.question.key if self.shown.question else self.shown.status


# --- R5：早朝・朝早く・朝イチ -----------------------------------------------------------------

@pytest.mark.parametrize('text,start', [('ひとりで早朝から歩きたい', 360), ('早朝に出たい', 360), ('朝早くから行きたい', 420),
                                         ('朝イチで', 480), ('朝一で行きたい', 480), ('朝から', 540)])
def test_early_morning_words(text, start):
    assert parse_time_text(text, sun_times(DAY))[0] == start


@pytest.mark.asyncio
async def test_solo_early_is_six_not_nine():
    t = Talk()
    await t.say('ひとりで早朝から歩きたい')
    assert t.c.start_time.value == 360 and '6時から' in t.bubble and '9時から' not in t.bubble


# --- R4：地名の中の字を関心の語にしない ---------------------------------------------------------

@pytest.mark.parametrize('text', ['鳥海山のぼりたい', '鳥海山に登りたい', '鳥海ブルーラインを走りたい', '鳥海山に行きたい'])
def test_place_name_is_not_sea(text):
    assert not topic(text) or topic(text)[0] not in ('海', '山')
    state = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA).state
    assert 'water' not in state.interests


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['鳥海山のぼりたい', '鳥海山に登りたい'])
async def test_climb_is_mountain(text):
    t = Talk()
    await t.say(text)
    assert not t.bubble.startswith('海') and '海ですね' not in t.bubble
    assert 'mountain' in t.shown.plan_state.interests and 'water' not in t.shown.plan_state.interests


# --- R2：一人、車 ----------------------------------------------------------------------------

@pytest.mark.parametrize('text,size,car', [('一人、車', 1, True), ('ひとり 車で', 1, True), ('1人車', 1, True), ('大人1人 車', 1, True),
                                           ('ともだち3にん、くるまなし', 4, False), ('2 of us', 2, None), ('car yes', None, True),
                                           ('the two of us, car no', 2, False)])
def test_party_and_car_readers(text, size, car):
    c = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA).state.conditions
    if size:
        assert c.party_size.value == size and c.party_size.status == 'confirmed'
    if car is not None:
        assert c.has_car.value is car and c.has_car.status == 'confirmed'


@pytest.mark.parametrize('text', ['一人、車', 'ひとり 車で', 'ともだち3にん、くるまなし', '2 of us', 'car yes', 'あした。雨っぽいんだけど',
                                  '雨でも子どもが飽きないとこにしたい', 'お昼は子どもが食べられるとこがいい', 'It looks rainy tomorrow'])
def test_new_phrases_are_fully_read(text):
    assert fully_read(text, DAY, DATA, 'en' if text.isascii() else 'ja')


@pytest.mark.parametrize('text', ['2 people and unicorns', 'from Sakata, tell me about bears', 'car and book me a hotel',
                                  '車と、予約もして', '雨が降りそう、ホテル予約して'])
def test_unknown_requests_still_fall_back(text):
    assert not fully_read(text, DAY, DATA, 'en' if text.isascii() else 'ja')


@pytest.mark.asyncio
async def test_time_card_reads_solo_and_car_together():
    t = Talk(offer=False)
    await t.say('紅葉の写真とりたい')
    await t.say('滝も')
    await t.say('来週の水曜')
    assert t.card == 'stay'
    await t.say('一人、車')
    assert t.card == 'stay' and t.c.party_size.value == 1 and t.c.has_car.status == 'confirmed'
    assert t.bubble.startswith('ひとり、車でですね。') and '迷ったら' not in t.bubble


# --- R1：設問カードが出ている間の発話は、読めた条件を状態に入れて必ず受け止める ------------------------------

@pytest.mark.asyncio
async def test_experience_card_date_and_rain():
    t = Talk()
    await t.say('子ども連れで行けるとこある？')
    await t.say('景色')
    assert t.shown.status == 'need_experience'
    await t.say('あした。雨っぽいんだけど')
    assert t.c.visit_date.value == DAY
    assert '雨っぽいんですね' in t.bubble and '10月31日' in t.bubble
    assert t.card == 'stay'


@pytest.mark.asyncio
async def test_experience_card_friends_without_car():
    t = Talk()
    await t.say('ちょうかいさんあたりであそびたい')
    await t.say('あしたあ', PlanDayArgs(date_text='あした'))
    assert t.shown.status == 'need_experience'
    await t.say('ともだち3にん、くるまなし')
    assert t.c.party_size.value == 4 and t.c.has_car.value is False
    assert '4人' in t.bubble and '車なし' in t.bubble
    assert t.card not in ('party', 'has_car')  # 人数・車を聞き直さない


@pytest.mark.asyncio
async def test_experience_card_children_ages_en():
    t = Talk('en')
    await t.say('We want a family day out with kids')
    await t.say('.')
    assert t.shown.status == 'need_experience'
    await t.say('kids are 8 and 5')
    assert t.c.youngest.value == 'preschool' and t.c.youngest.status == 'confirmed'
    assert t.bubble.strip() and 'preschool' in t.bubble


@pytest.mark.asyncio
async def test_experience_card_elderly_parents():
    t = Talk()
    await t.say('両親をつれて鳥海に行きたいです。車がないんですが大丈夫ですか')
    await t.say('.')
    assert t.shown.status == 'need_experience'
    await t.say('父が78で母が75、私の3人です')
    assert t.c.party_size.value == 3 and t.c.has_75plus.value
    assert '75歳以上' in t.bubble and '3人' in t.bubble


@pytest.mark.asyncio
async def test_experience_card_two_of_us_en():
    t = Talk('en')
    await t.say('plan something')
    await t.say('up to you')
    assert t.shown.status == 'need_experience'
    await t.say('2 of us')
    assert t.c.party_size.value == 2 and t.c.party_size.status == 'confirmed'
    assert '2 adults' in t.bubble and 'Understood' not in t.bubble


@pytest.mark.asyncio
async def test_values_card_waterfall_too_has_bubble():
    t = Talk(offer=False)
    await t.say('紅葉の写真とりたい')
    assert t.card == 'values'
    await t.say('滝も')
    assert t.card == 'visit_date' and '滝ですね' in t.bubble


# --- R3：受け止めはそのターンで読めたものだけ ---------------------------------------------------------

@pytest.mark.asyncio
async def test_acknowledgement_is_not_repeated_while_date_card_waits():
    t = Talk()
    await t.say('子ども連れで行けるとこある？')
    await t.say('景色')
    await t.say('大人2 子ども2。上が小2で下が4さい')
    assert t.card == 'visit_date'
    assert t.bubble.startswith('お子さんも入れて4人、いちばん下は未就学ですね。')
    assert 'いちばん下は未就学の子ども' not in t.bubble and t.bubble.count('お子さんも') == 1
    for text, said in [('車です', '車でですね。'), ('昼過ぎには帰りたい', '14時までですね。'), ('象潟から', '道の駅象潟からですね。')]:
        await t.say(text)
        assert t.bubble.startswith(said) and 'お子さん' not in t.bubble and '4人' not in t.bubble
        assert t.card == 'visit_date'


@pytest.mark.asyncio
async def test_acknowledgement_is_not_repeated_en():
    t = Talk('en')
    await t.say('We want a family day out with kids')
    await t.say('.')
    await t.say('2 adults and 2 kids, kids are 8 and 5')
    await t.say('we have a car')
    assert 'kids' not in t.bubble.lower() and 'children' not in t.bubble.lower()


# --- R7：13時が「今から」で消えない ----------------------------------------------------------------

@pytest.mark.asyncio
async def test_unsure_time_then_noon_then_thirteen_survives_date_omakase():
    now = datetime(2026, 10, 31, 8, tzinfo=JST)
    t = Talk(now=now, weather=rain(DAY, now=now))
    for text in ['なんかいい感じのプランつくって', 'わからん', '任せる', '2人', '車はレンタカー借りるかも', '何時に着くかわかんない',
                 'たぶん昼くらいに着く']:
        await t.say(text)
    assert t.c.start_time.value == 720
    await t.say('あ、13時になりそう', PlanDayArgs())
    assert t.c.start_time.value == 780
    await t.say('じゃあそれで')
    assert t.c.visit_date.value == now.date() and t.c.start_time.value == 780
    assert '今から' not in t.bubble


def test_stay_length_counts_from_the_stated_start():
    from app.usecases.planning.apply.stay import apply_stay, stay_question
    from app.usecases.planning.core.plan_context import PlanContext
    now = datetime(2026, 10, 31, 8, tzinfo=JST)
    state = PlanState(intake=True)
    state.conditions.visit_date.value, state.conditions.visit_date.status = now.date(), 'confirmed'
    state.conditions.start_time.value, state.conditions.start_time.status = 780, 'confirmed'
    ctx = PlanContext.build(DATA, state, now, rain(now.date(), now=now))
    assert '今から' not in stay_question(state, ctx).text
    said = apply_stay(state, '180', now, DATA, rain(now.date(), now=now), 'ja')
    assert state.conditions.start_time.value == 780 and state.conditions.end_time.value == 780 + 180
    assert said == '13時から3時間ですね。'
    en = PlanState(intake=True)
    en.conditions.visit_date.value, en.conditions.visit_date.status = now.date(), 'confirmed'
    en.conditions.start_time.value, en.conditions.start_time.status = 780, 'confirmed'
    assert apply_stay(en, '180', now, DATA, rain(now.date(), now=now), 'en') == 'From 13:00 for 3 hours.'


# --- R8：プランの前のお昼・雨・子ども向け ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_rain_and_lunch_wishes_before_plan_are_acknowledged():
    t = Talk()
    await t.say('子ども連れで行けるとこある？')
    await t.say('景色')
    await t.say('大人2 子ども2。上が小2で下が4さい')
    assert t.card == 'visit_date'
    await t.say('雨でも子どもが飽きないとこにしたい')
    assert t.bubble.startswith('雨でも子どもが楽しめるところ、ですね。') and 'このまま' not in t.bubble and '迷ったら' not in t.bubble
    assert t.shown.plan_state.weather_mode == 'rain'
    await t.say('お昼は子どもが食べられるとこがいい')
    assert t.bubble.startswith('お昼は子どもが食べられるところ、ですね。') and 'このまま' not in t.bubble
    assert t.card == 'visit_date'
    assert remarks('雨でも子どもが飽きないとこにしたい') == ['rain', 'kids']


@pytest.mark.asyncio
async def test_rain_wish_en():
    t = Talk('en')
    await t.say('We want a family day out with kids')
    await t.say('.')
    await t.say('tomorrow, rain is likely')
    assert 'Rain is looking likely' in t.bubble and t.c.visit_date.value == DAY


# --- R6：出発地・組めない理由 -------------------------------------------------------------------------

def test_origin_with_leading_time_is_read():
    origin = stated_origin('6時に鉾立から', DATA, 'ja')
    assert origin and '鉾立' in origin.label
    assert stated_origin('朝8時に遊佐から出発', DATA, 'ja').label.startswith('遊佐')


@pytest.mark.asyncio
async def test_closed_origin_says_why_and_asks_again_then_no_plan_has_reason():
    now = datetime(2026, 10, 31, 8, tzinfo=JST)
    t = Talk(now=now, weather=fair(date(2026, 11, 2), now=now))
    await t.say('ひとりで早朝から歩きたい')
    await t.say('しっかり歩けます')
    await t.say('明後日')
    assert t.card == 'origin'
    await t.say('6時に鉾立から')
    assert t.card == 'origin' and t.shown.plan_state.origin is None
    assert '冬期閉鎖' in t.bubble and '出発地にできません' in t.bubble and '承知しました' not in t.bubble
    await t.say('道の駅おおうち')
    assert not t.shown.plan_state.excluded_areas
    for _ in range(3):
        if t.shown.status != 'need_question':
            break
        await t.say('おまかせ')
    assert t.shown.status == 'ok'
    for text in ['もっとがっつり歩きたい', '昼は弁当持ってく', '帰りに温泉よりたい']:
        await t.say(text)
        assert t.bubble.strip()
        assert t.shown.area is None or t.shown.area.id != 'hokodate_blueline'
        assert not t.shown.plan_state.excluded_areas



@pytest.mark.asyncio
async def test_closed_origin_en():
    now = datetime(2026, 10, 31, 8, tzinfo=JST)
    t = Talk('en', now=now, weather=fair(date(2026, 11, 2), now=now))
    await t.say('I want to hike alone early in the morning')
    await t.say('up to you')
    await t.say('the day after tomorrow')
    await t.say('from Hokodate')
    assert t.card == 'origin' and 'closed for the winter' in t.bubble
