"""プランの直しの不具合：確認への返事・足したものの言い方・昼食・変更なしの返答・頼んでいない変更・聞き返し"""

import pytest

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from tests.support.plan_edit_misreads_and_lunch_place_support import plan_of, reply_of, route
from tests.support.plan_edit_support import acts, shown_plan
from tests.support.planning_fakes import D as D_E8
from tests.support.shown_plan_support import NOW as NOW_E8
from tests.support.shown_plan_support import base_plan


async def second_turn(first, text, lang="ja", prev=None):
    """確認（first）を出した一巡のあとで text と答える。確認の payload を表示中のプランとして渡す。"""
    shown, weather = shown_plan(lang)
    events, _ = await route(first, lang, shown, weather)
    asked = plan_of(events)
    from app.schemas.plan import PlanPayload

    payload = PlanPayload.model_validate(asked)
    from tests.support.plan_edit_support import turn_for

    turn = turn_for(payload, weather, text, lang)
    turn.prev_assistant = reply_of(events) if prev is None else prev
    ctx = TurnContext(
        messages=[{"role": "assistant", "content": turn.prev_assistant}, {"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    out = [e async for e in route_turn(ctx)]
    return (out if ctx.answered else None), shown


# 確認への返事（断りは何も変えない）


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("いいえ", "ja"),
        ("やっぱりいい", "ja"),
        ("大丈夫です", "ja"),
        ("そのままで", "ja"),
        ("やめておく", "ja"),
        ("いや、いいです", "ja"),
        ("no", "en"),
        ("never mind", "en"),
        ("keep it", "en"),
    ],
)
async def test_declining_a_confirmation_changes_nothing_and_says_so(text, lang):
    first = "温泉はいらないかな？" if lang == "ja" else "Should I skip the hot spring?"
    out, shown = await second_turn(first, text, lang)
    assert out is not None, text
    payload = plan_of(out)
    assert [s["activity_id"] for s in payload["slots"] if s.get("activity_id")] == acts(shown)
    assert payload["question"] is None
    assert reply_of(out) in ("わかりました。今のプランのままにします。", "Understood. I'll leave the plan as it is.")


@pytest.mark.asyncio
async def test_declining_a_date_confirmation_asks_for_the_date_instead_of_saying_the_plan_stays():
    from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
    from tests.support.plan_edit_support import turn_for

    shown, weather = shown_plan("ja")
    asked = PlanPayload(
        status="need_date",
        plan_state=shown.plan_state,
        notes=["その日は過ぎています。来年の12月5日（日）にしますか？"],
        question=Question(
            kind="condition",
            key="visit_date",
            text="その日は過ぎています。来年の12月5日（日）にしますか？",
            free_text=False,
            options=[
                QuestionOption(
                    label="12月5日（日）", action=PlanAction(kind="set_condition", key="visit_date", value="2027-12-05")
                )
            ],
        ),
    )
    for text in ("いいえ", "やっぱりいい"):
        turn = turn_for(asked, weather, text, "ja")
        turn.prev_assistant = asked.question.text
        ctx = TurnContext(
            messages=[{"role": "assistant", "content": turn.prev_assistant}, {"role": "user", "content": text}],
            settings=Settings(intent_llm_enabled=False),
            turn=turn,
        )
        out = [e async for e in route_turn(ctx)]
        assert ctx.answered and "のまま" not in reply_of(out) and "日" in reply_of(out)
        assert plan_of(out) is None  # 日付の問いは残る（新しいプランの札は出さない）


# 変えていない返答でプランの札を新しく出さない


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["温泉は外さなくていいよ", "海はいらないかな？"])
async def test_a_reply_that_changes_nothing_and_asks_nothing_does_not_send_the_plan_again(text):
    shown, weather = shown_plan("ja")
    shown.question = None
    events, _ = await route(text, "ja", shown, weather)
    assert events is not None and reply_of(events)
    assert plan_of(events) is None


@pytest.mark.asyncio
async def test_a_reply_that_takes_down_a_pending_question_still_sends_the_plan():
    out, shown = await second_turn("温泉はいらないかな？", "いいえ")
    assert plan_of(out)["question"] is None


# 「もう少し詰め込みたい」は、足せたなら足したものを言い、足せないなら足さない


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["もう少し詰め込みたい", "もっと詰め込みたい", "詰め込みたい"])
async def test_pack_more_reply_and_plan_agree(text):
    from tests.support.planning_fakes import D
    from tests.support.shown_plan_support import chat_plan

    shown, weather = base_plan()
    result = await chat_plan(text, shown, weather)
    before, after = set(acts(shown)), set(acts(result))
    assert before <= after, "頼んでいない入れ替え・除外をしない"
    for a in after - before:
        assert D.activities[a].name("ja") in result.change_note, "足したものを言う"
    if after == before:
        assert "ました" not in result.change_note or "見つかりませんでした" in result.change_note


# 「別のものにして」のボタンは、替えられるものが複数あれば最大 3 つ


@pytest.mark.parametrize("text", ["別のものにして", "入れ替えたいんだけど"])
def test_swap_something_offers_up_to_three_replacements(text):
    from app.usecases.planning.core.turn_args import EditSpec
    from app.usecases.planning.run.edit_unchanged_replies import unaimed_reply
    from tests.support.planning_fakes import D
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan()
    reply = unaimed_reply(turn_of(shown, weather, text), D)
    specs = [EditSpec.loads(o.action.value) for o in reply.question.options if o.action.kind == "edit"]
    assert (
        len(specs) == 2 and len({s.with_id for s in specs}) == 2
    )  # この日に入る替え先は、あぽん西浜の 2 つだけ（ほかの体験には入る替え先が無い）
    assert {s.target for s in specs} == {"ACT-1001"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [("順番を逆にして", "ja"), ("順番を入れ替えて", "ja"), ("逆順にしたい", "ja"), ("Reverse the order", "en")],
)
async def test_a_reorder_request_that_cannot_be_read_asks_what_to_change(text, lang):
    shown, weather = base_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None, text
    reply = reply_of(events)
    assert "どこを変えたい" in reply or "What would you like to change" in reply, reply


# 昼食の頼みは、好み（地元の味）にしない


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["お昼はお弁当にする", "お昼はそばがいい", "お昼はラーメンがいい"])
async def test_a_lunch_request_is_not_read_as_a_taste_preference(text):
    from app.core.settings import Settings
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.intent_stage import judge_intent
    from tests.support.plan_edit_support import turn_for

    shown, weather = base_plan()
    turn = turn_for(shown, weather, text, "ja")
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=True), turn=turn
    )
    from types import SimpleNamespace

    from app.usecases.dialogue import intent_router

    async def fake(*a, **k):
        return SimpleNamespace(intent="feedback", preference="local_food", confidence=0.9)

    orig = intent_router.classify_intent
    intent_router.classify_intent = fake
    try:
        [_ async for _ in judge_intent(ctx)]
    finally:
        intent_router.classify_intent = orig
    assert ctx.preference_keys == []


# 頼んでいない変更


@pytest.mark.parametrize(
    "text,lang,word",
    [
        ("滝を外して", "ja", "滝"),
        ("川を外して", "ja", "川"),
        ("Remove the waterfall", "en", "waterfall"),
        ("海は外して", "ja", "海"),
    ],
)
def test_removing_a_kind_that_is_not_in_the_plan_changes_nothing(text, lang, word):
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.plan_edit import run_plan_edit
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan(lang)
    turn = turn_of(shown, weather, text, lang)
    result = run_plan_edit(ops_from_text(text, turn), turn)
    assert acts(result) == acts(shown)
    assert word in result.change_note and (
        "入っていません" in result.change_note or "nothing to remove" in result.change_note
    ), result.change_note


def test_adding_a_waterfall_is_read_as_before():
    """入れる側は変えない（外す側だけ種類の語を足した）"""
    from app.usecases.planning.read.edit_request import ops_from_text
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan()
    ops = ops_from_text("滝を入れて", turn_of(shown, weather, "滝を入れて"))
    assert [(o.op, o.kind) for o in ops] == [("more", "water")] or all(o.op != "remove" for o in ops)


@pytest.mark.asyncio
@pytest.mark.parametrize("text,word", [("滝はいらないかな？", "滝"), ("川はいらないかな？", "川")])
async def test_asking_whether_to_remove_a_kind_that_is_not_in_the_plan_says_it_is_absent(text, word):
    shown, weather = base_plan()
    events, _ = await route(text, "ja", shown, weather)
    assert events is not None and word in reply_of(events) and "入っていません" in reply_of(events)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["子ども向けにして", "子供向けのプランにして", "キッズ向けにしたい"])
async def test_child_friendly_request_does_not_invent_a_grade(text):
    from tests.support.shown_plan_support import chat_plan

    shown, weather = base_plan()
    result = await chat_plan(text, shown, weather)
    assert result.plan_state.conditions.youngest.value == "none"
    assert "小学" not in (result.change_note or "")


@pytest.mark.parametrize("text", ["歩く距離を短くして", "歩く量を減らしたい", "歩く距離を少なくしたい"])
def test_walking_less_is_a_condition_not_a_removal(text):
    from app.usecases.planning.run.preference_feedback import read_preferences

    assert read_preferences(text) == ["less_walking"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "予算を抑えたい",
        "費用を節約したい",
        "もっと安くして",
        "Keep the budget down",
        "子ども向けにして",
        "子供向けのプランにして",
    ],
)
async def test_a_budget_wish_changes_nothing_and_asks_what_to_change(text):
    shown, weather = base_plan("en" if text.startswith("Keep") else "ja")
    events, _ = await route(text, "en" if text.startswith("Keep") else "ja", shown, weather)
    assert events is not None, text
    assert "どこを変えたい" in reply_of(events) or "What would you like to change" in reply_of(events)


@pytest.mark.parametrize("text", ["温泉を別のにして", "Replace the hot spring with another one"])
def test_another_of_a_kind_stays_in_that_kind(text):
    """「温泉を別のにして」は、温泉でない体験（学習館）に替えない。同じ種類で今日入るものが無ければ、替えずにそう言う。"""
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.plan_edit import run_plan_edit
    from tests.support.planning_fakes import D
    from tests.support.shown_plan_support import turn_of

    lang = "en" if text.startswith("Replace") else "ja"
    shown, weather = base_plan(lang)
    turn = turn_of(shown, weather, text, lang)
    result = run_plan_edit(ops_from_text(text, turn), turn)
    for a in set(acts(result)) - set(acts(shown)):
        assert "onsen" in (D.activities[a].primary_tag, D.activities[a].secondary_tag), D.activities[a].name("ja")
    if acts(result) == acts(shown):
        assert result.change_note


@pytest.mark.asyncio
async def test_the_remove_button_only_removes_like_the_sentence_does(monkeypatch):
    """「外す」ボタン（確認・外す案）は、外したあとの空き時間に、頼んでいない体験を足さない（文での「外して」と同じ結果）。"""
    from types import SimpleNamespace

    import app.clients.jma_client as jma
    from app.schemas.plan import PlanAction
    from app.usecases.planning.core.turn_args import EditSpec
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.plan_edit import run_plan_edit
    from app.usecases.records import plan_action
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan()

    async def fetch(**kwargs):
        return weather

    monkeypatch.setattr(jma, "fetch_weather_context", fetch)

    async def add_event(*args):
        return None

    repos = SimpleNamespace(add_event=add_event)
    spec = EditSpec(op="remove", target="ACT-1001")
    payload = await plan_action._edited_plan(
        repos, 1, 1, shown.plan_state, PlanAction(kind="edit", value=spec.dumps()), None, shown, NOW_E8, None, "ja"
    )
    turn = turn_of(shown, weather, "あぽん西浜を外して")
    sentence = run_plan_edit(ops_from_text("あぽん西浜を外して", turn), turn)
    assert acts(payload) == acts(sentence) == [a for a in acts(shown) if a != "ACT-1001"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["子ども向けにして", "Make it kid friendly"])
async def test_a_youngest_the_model_guessed_from_child_friendly_is_dropped(text):
    """LLM が「子ども向け」から youngest（小学1〜3年生）を渡しても、同行者の学年にしない。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan("en" if text.startswith("Make") else "ja")
    args = PlanDayArgs.model_validate(
        {
            "youngest": {
                "value": "elementary_low",
                "evidence": text.split("にして")[0] if "にして" in text else "kid friendly",
            }
        }
    )
    result = await run_plan_day(args, turn_of(shown, weather, text, "en" if text.startswith("Make") else "ja"))
    assert result.plan_state.conditions.youngest.value == "none"


@pytest.mark.parametrize(
    "text",
    [
        "Please put lunch in a bento box",
        "I will bring a bento",
        "Let us have a packed lunch",
        "Lunch box for the day please",
    ],
)
def test_english_bento_is_a_packed_lunch(text):
    from app.usecases.planning.read.edit_request import ops_from_text
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan("en")
    ops = ops_from_text(text, turn_of(shown, weather, text, "en"))
    assert [(o.op, o.target) for o in ops] == [("set_lunch", "packed")]


def test_adding_a_waterfall_after_removing_the_hot_spring_is_read_as_before():
    """外す側だけ種類の語（滝）を足す。入れる側の読みは変えない（外して入れる文で、入れる側に滝の候補の問いを出さない）"""
    from tests.support.plan_edit_support import run

    _, result, _ = run("温泉を外して滝を入れて", "ja")
    assert result.question is None or all("滝" not in o.label for o in result.question.options)


@pytest.mark.asyncio
async def test_asking_twice_with_an_offer_keeps_saying_the_offer():
    """案（ボタン）を添えた聞き返しを同じ頼みで繰り返しても、案を言う文のまま（「行程はこのままです」に言い換えて、ボタンの説明を消さない）。"""
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    from tests.support.shown_plan_support import chat_plan, turn_of

    shown, weather = base_plan()
    first = await chat_plan("もう少し詰め込みたい", shown, weather)
    assert first.question is not None and any(o.action.kind == "edit" for o in first.question.options)
    turn = turn_of(first, weather, "もう少し詰め込みたい")
    turn.prev_assistant = first.change_note
    turn.recent_assistant = [first.change_note]
    again = await chat_plan("もう少し詰め込みたい", first, weather)
    text = chat_plan_text(again, turn, None)
    assert "延ばせば" in text and "行程はこのままです" not in text, text


# プランを出さない返答でも edit_requested / edit_result を残す


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,kind",
    [
        ("温泉は外さなくていいよ", "keep_as_is"),
        ("海はいらないかな？", "confirm_removal"),
        ("別のものにして", "ask_what_to_change"),
    ],
)
async def test_a_reply_without_a_plan_still_hands_over_the_edit_record(text, kind):
    shown, weather = base_plan()
    events, _ = await route(text, "ja", shown, weather)
    records = [e["data"] for e in events if e["event"] == "edit_record"]
    if plan_of(events) is not None:
        return  # 問いを出す返答は snapshot の history から従来どおり記録される
    assert records and records[0]["request"]["intent"] == kind and records[0]["result"]["status"]


# 日付の確認への「はい」は、その日付に決める


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["はい", "お願い", "お願いします", "yes"])
async def test_yes_to_a_date_confirmation_picks_that_date(text):
    from datetime import date as Date

    from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
    from tests.support.plan_edit_support import turn_for

    shown, weather = shown_plan("ja")
    asked_text = "その日は過ぎています。来年の12月5日（日）にしますか？"
    asked = PlanPayload(
        status="need_date",
        plan_state=shown.plan_state,
        notes=[asked_text],
        question=Question(
            kind="condition",
            key="visit_date",
            text=asked_text,
            free_text=False,
            options=[
                QuestionOption(
                    label="12月5日（日）", action=PlanAction(kind="set_condition", key="visit_date", value="2027-12-05")
                )
            ],
        ),
    )
    turn = turn_for(asked, weather, text, "ja")
    turn.prev_assistant = asked_text
    ctx = TurnContext(
        messages=[{"role": "assistant", "content": asked_text}, {"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    out = [e async for e in route_turn(ctx)]
    payload = plan_of(out)
    assert ctx.answered and payload is not None and payload["date"] == Date(2027, 12, 5).isoformat()
    assert "いちばん近い" not in reply_of(out)


# 昼食先は lunch_spots の料理・種類の欄だけから選ぶ。体験（そば打ち）を昼食先にしない


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["お昼はそばがいい", "お昼はそばが食べたいな"])
async def test_soba_for_lunch_is_not_a_soba_making_experience(text):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.read.lunch_place import lunch_spot_ids

    data = get_planning_data()
    assert not [i for i in lunch_spot_ids(text, data) if data.lunch_spots[i].kind == "food_experience"]
    shown, weather = base_plan()
    events, _ = await route(text, "ja", shown, weather)
    assert events is not None and "見つかりませんでした" in reply_of(events) and "しらい" not in reply_of(events)


@pytest.mark.asyncio
@pytest.mark.parametrize("changed,attached", [(False, False), (True, True), (None, True)])
async def test_an_unchanged_reply_does_not_attach_a_proposal_card_to_the_history(changed, attached):
    from types import SimpleNamespace

    from app.usecases.records import turn_prep

    saved = {}
    payload = {"status": "ok", **({} if changed is None else {"edit_result": {"changed": changed}})}

    async def latest_snapshot(_):
        return SimpleNamespace(payload=payload, id=7)

    async def add_message(_c, _r, _t, meta):
        saved.update(meta)

    repos = SimpleNamespace(latest_snapshot=latest_snapshot, add_message=add_message)
    await turn_prep.record_answer(repos, SimpleNamespace(conversation=SimpleNamespace(id=1)), "答え", {"plan": True})
    assert ("plan_payload" in saved) is attached


# ボタン操作の「考えた過程」は、利用者の希望の文を引用しない


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_the_thought_for_a_button_edit_does_not_quote_a_wish(lang):
    from app.schemas.plan import PlanTraceRow
    from app.usecases.answers.thought import plan_thought
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.plan_edit import run_plan_edit
    from tests.support.planning_fakes import D
    from tests.support.shown_plan_support import turn_of

    text = "あぽん西浜を外して" if lang == "ja" else "remove the hot spring"
    shown, weather = base_plan(lang)
    turn = turn_of(shown, weather, text, lang)
    result = run_plan_edit(ops_from_text(text, turn), turn)
    for _ in range(6):
        thought = plan_thought(
            result, shown, [PlanTraceRow(key="plan")], D, lang, avoid=None, user_text="あぽん西浜を外す", button=True
        )
        assert (
            thought and "希望" not in thought and "request" not in thought.lower() and "wish" not in thought.lower()
        ), thought
