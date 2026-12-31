"""プランの直しの誤読：質問の形の「外す」は確認する・昼食の場所の頼み・否定・昼食の外す／入れる・午後の入れ替え・対象のない頼み"""

import pytest

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import ROUTE, route_turn
from tests.support.plan_edit_support import NOW, D, acts, run, shown_plan, turn_for


async def route(text, lang="ja", shown=None, weather=None, **ctx_args):
    """コードだけの経路（LLM を呼ぶ前の段）を通す。答えた段のイベントを返す。LLM のグラフに進むなら None。"""
    if shown is None:
        shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=False), turn=turn, **ctx_args
    )
    events = [e async for e in route_turn(ctx)]
    return events if ctx.answered else None, turn


def reply_of(events):
    return "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )


def plan_of(events):
    return next((e["data"] for e in events if e["event"] == "plan"), None)


def option_specs(plan):
    from app.usecases.planning.core.turn_args import EditSpec

    return [EditSpec.loads(o["action"]["value"]) for o in plan["question"]["options"] if o["action"]["kind"] == "edit"]


# プランの中の体験を外す言い方が質問・相談の形で出たら、決まった文で確認する


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉はいらないかな？", "ja"),
        ("温泉は外した方がいいかな", "ja"),
        ("温泉はいらないよね？", "ja"),
        ("あぽん西浜はなくてもいいかな？", "ja"),
        ("温泉を外してもいいですか？", "ja"),
        ("温泉は外せますか？", "ja"),
        ("Should I skip the hot spring?", "en"),
        ("I don't need the hot spring, do I?", "en"),
        ("Can we drop the hot spring?", "en"),
    ],
)
async def test_a_removal_phrased_as_a_question_asks_to_confirm_instead_of_saying_it_is_done(text, lang):
    shown, weather = shown_plan(lang)
    events, turn = await route(text, lang, shown, weather)
    assert events is not None, text
    reply = reply_of(events)
    name = "あぽん西浜" if lang == "ja" else "Apon Nishihama"
    assert name in reply and ("外しますか？" in reply or reply.startswith("Remove")) and "外しました" not in reply
    payload = plan_of(events)
    assert [s["activity_id"] for s in payload["slots"] if s.get("activity_id")] == acts(shown)  # プランは変えない
    assert payload["question"]["kind"] == "edit"
    specs = option_specs(payload)
    assert specs[0].op == "remove" and specs[0].target == "ACT-1001"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,word",
    [
        ("海はいらないかな？", "ja", "海"),
        ("神社は外した方がいいですか？", "ja", "神社"),
        ("土田牧場はいらないかな？", "ja", "土田牧場"),
        ("土田牧場はいらないよね", "ja", "土田牧場"),
        ("Should I skip the sea?", "en", "sea"),
    ],
)
async def test_an_experience_not_in_the_plan_is_said_to_be_absent(text, lang, word):
    """プランに無い体験を外すかの相談は、会話の間は入れない扱いにせず（状態を変えず）、入っていないと言う。"""
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    reply = reply_of(events)
    assert word in reply and ("入っていません" in reply or "nothing to remove" in reply)
    assert plan_of(events)["question"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉って要らない人もいますか", "ja"),
        ("温泉を外したらどうなる？", "ja"),
        ("どうして温泉はいらないの？", "ja"),
        ("温泉がいらないって子どももいますか？", "ja"),
        ("Do people skip the hot spring?", "en"),
        ("What if I skip the hot spring?", "en"),
        ("Why would anyone skip the hot spring?", "en"),
        ("温泉を外して", "ja"),
        ("remove the hot spring", "en"),
    ],
)
async def test_general_questions_and_plain_requests_do_not_get_the_confirmation(text, lang):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    reply = reply_of(events) if events else ""
    assert "ACT-1001" not in reply and "外しますか" not in reply and not reply.startswith("Remove ")


# お昼の場所の頼みは、好み（地元の味）でなく場所の指定として読む


def lunch_plan(spot, lang="ja", include=None):
    from app.usecases.planning.run.engine import plan
    from tests.support.plan_edit_support import DAY
    from tests.support.planning_fakes import fair, state

    weather = fair(DAY, now=NOW)
    st = state(DAY, party_size=2, start_time=540, has_car=True)
    st.day.include = include or {"ACT-0216": "morning", "ACT-1002": "afternoon"}
    st.day.lunch_spot = spot
    return plan(st, NOW, weather, lang=lang), weather


def lunch_of(payload):
    rows = payload["slots"] if isinstance(payload, dict) else payload.slots
    return next(
        (
            ((s["lunch"] or {}).get("spot_id")) if isinstance(s, dict) else s.lunch.spot_id
            for s in rows
            if (s.get("lunch") if isinstance(s, dict) else s.lunch)
        ),
        None,
    )


def day_shape(payload):
    rows = payload["slots"] if isinstance(payload, dict) else payload.slots
    leg = payload["return_leg"] if isinstance(payload, dict) else payload.return_leg
    return [
        (s["activity_id"] if isinstance(s, dict) else s.activity_id, s["slot"] if isinstance(s, dict) else s.slot)
        for s in rows
        if (s.get("activity_id") if isinstance(s, dict) else s.activity_id)
    ], (leg or {}).get("time") if isinstance(leg, dict) else (leg.time if leg else None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("お昼は道の駅でとりたいな", "ja"),
        ("お昼は道の駅で", "ja"),
        ("ランチはねむの丘がいい", "ja"),
        ("I'd like to have lunch at the roadside station", "en"),
    ],
)
async def test_a_lunch_place_request_for_the_place_already_planned_changes_nothing(text, lang):
    shown, weather = lunch_plan("LUNCH-0001", lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert lunch_of(payload) == "LUNCH-0001" and day_shape(payload) == day_shape(shown)
    reply = reply_of(events)
    assert ("もう" in reply or "already" in reply) and ("ねむの丘" in reply or "Nemu-no-Oka" in reply)
    assert "終了" not in reply and "帰着" not in reply and "ended" not in reply.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,target",
    [
        ("お昼は道の駅で食べたいな", "ja", "LUNCH-0001"),
        ("お昼は土田牧場で", "ja", "LUNCH-0002"),
        ("lunch at the roadside station please", "en", "LUNCH-0001"),
    ],
)
async def test_a_lunch_place_request_never_moves_the_day_without_asking(text, lang, target):
    """昼食の場所の頼みで、体験の並び・帰着は変えない。変えるなら、変わることを言って確かめる。"""
    shown, weather = lunch_plan("LUNCH-0005", lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    payload = plan_of(events)
    reply = reply_of(events)
    if lunch_of(payload) == target:
        assert day_shape(payload) == day_shape(shown)
    else:
        assert lunch_of(payload) == "LUNCH-0005" and day_shape(payload) == day_shape(shown)
        assert "17:00" not in reply and "15:45" not in reply
    assert "地元の味" not in reply and "local food" not in reply.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,word", [("お昼は寿司屋でとりたいな", "ja", "寿司屋"), ("I want lunch at a cafe", "en", "cafe")]
)
async def test_a_lunch_place_that_does_not_exist_is_said_without_changing_anything(text, lang, word):
    shown, weather = lunch_plan("LUNCH-0001", lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert lunch_of(payload) == "LUNCH-0001" and day_shape(payload) == day_shape(shown)
    assert word in reply_of(events)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["お昼の道の駅は何時までですか？", "道の駅のレストランは何時から？", "お昼に道の駅は開いてる？"]
)
async def test_a_question_about_a_lunch_place_is_not_a_request(text):
    shown, weather = lunch_plan("LUNCH-0002")
    from app.usecases.planning.run import edit_unchanged_replies

    turn = turn_for(shown, weather, text, "ja")
    assert edit_unchanged_replies.lunch_place_reply(turn, D) is None


# 否定・昼食を外す／入れる・午後の入れ替え


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉は外さなくていいよ", "ja"),
        ("温泉は外さないで", "ja"),
        ("あぽん西浜はそのままでいいよ", "ja"),
        ("Please don't remove the hot spring", "en"),
        ("no need to remove the hot spring", "en"),
        ("leave the hot spring as it is", "en"),
    ],
)
async def test_a_refusal_to_remove_changes_nothing_and_says_it_stays(text, lang):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None, text
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown) and payload["question"] is None
    reply = reply_of(events)
    assert (
        ("のまま" in reply or "leave" in reply.lower())
        and "外す" not in reply.replace("外さ", "")
        and "Remove" not in reply
    )


@pytest.mark.parametrize(
    "text,lang",
    [
        ("昼食を外して", "ja"),
        ("お昼を外したい", "ja"),
        ("ランチをはずして", "ja"),
        ("remove the lunch", "en"),
        ("take out lunch", "en"),
    ],
)
def test_removing_lunch_is_removing_the_lunch_slot(text, lang):
    shown, weather = shown_plan(lang)
    assert lunch_of(shown)
    ops, result, _ = run(text, lang, shown, weather)
    assert [o.op for o in ops] == ["set_lunch"] and ops[0].kind == "none"
    assert lunch_of(result) is None and set(acts(result)) == set(acts(shown))
    assert "食はもう" not in result.change_note and "もう入っていません" not in result.change_note


@pytest.mark.parametrize("text,lang", [("昼ごはんは入れて", "ja"), ("ランチを入れて", "ja"), ("add lunch", "en")])
def test_adding_lunch_when_the_plan_has_lunch_says_so_and_changes_nothing(text, lang):
    shown, weather = shown_plan(lang)
    ops, result, _ = run(text, lang, shown, weather)
    assert day_shape(result) == day_shape(shown) and lunch_of(result) == lunch_of(shown)
    assert ("もう" in result.change_note or "already" in result.change_note) and result.question is None
    assert "延ばせば" not in result.change_note and "もう1つ" not in result.change_note


def test_adding_lunch_after_removing_it_puts_it_back():
    shown, weather = shown_plan("ja")
    _, no_lunch, _ = run("お昼はいらない", "ja", shown, weather)
    assert lunch_of(no_lunch) is None
    _, back, _ = run("昼ごはんは入れて", "ja", no_lunch, weather)
    assert lunch_of(back) is not None and set(acts(back)) == set(acts(shown))


def one_afternoon_plan(lang="ja"):
    return lunch_plan("LUNCH-0001", lang, include={"ACT-0601": "morning", "ACT-1001": "afternoon"})


@pytest.mark.parametrize(
    "text,lang",
    [
        ("午後を1つ別の体験に替えたい", "ja"),
        ("午後のを別のに替えたい", "ja"),
        ("I want to swap the afternoon one for something else", "en"),
    ],
)
def test_replacing_the_afternoon_one_picks_the_one_afternoon_stop(text, lang):
    shown, weather = one_afternoon_plan(lang)
    afternoon = [
        a
        for a, s in __import__("app.usecases.planning.core.plan_view", fromlist=["activities"])
        .activities(shown)
        .items()
        if s.slot == "afternoon"
    ]
    assert afternoon
    ops, result, _ = run(text, lang, shown, weather)
    assert ops and ops[0].op == "replace" and ops[0].target in afternoon
    assert "ACT-0601" in acts(result)  # 午前の体験は外さない
    assert "無料レンタサイクルを外す" not in result.change_note


def replace_specs(payload):
    return list(option_specs(payload))


@pytest.mark.asyncio
async def test_replacing_when_several_stops_are_in_the_afternoon_asks_which_to_replace():
    shown, weather = shown_plan("ja")  # 午後は丸池様とあぽん西浜
    events, _ = await route("午後を1つ別の体験に替えたい", "ja", shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown) and "どの体験を替えますか" in reply_of(events)
    specs = replace_specs(payload)
    assert specs and all(s.op == "replace" and s.with_id and s.target in {"ACT-0214", "ACT-1001"} for s in specs)


@pytest.mark.asyncio
async def test_replacing_the_one_afternoon_stop_offers_what_could_replace_it():
    shown, weather = one_afternoon_plan("ja")
    events, _ = await route("午後を1つ別の体験に替えたい", "ja", shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown)
    specs = replace_specs(payload)
    assert specs and all(s.op == "replace" and s.target == "ACT-1001" and s.with_id for s in specs)
    assert "を外す" not in reply_of(events)


# 対象の無い頼みは、無関係な体験を外す案を勧めず、聞き返す


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang,said", [("いい感じにして", "ja", "変えたい"), ("make it better", "en", "change")])
async def test_a_request_with_nothing_in_it_asks_where_to_change(text, lang, said):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None, text
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown) and payload["question"] is None
    assert (
        said in reply_of(events)
        and "反映" not in reply_of(events)
        and "外す" not in reply_of(events).replace("温泉を外して", "")
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("別のものにして", "ja"), ("入れ替えたいんだけど", "ja"), ("I want to swap something", "en")]
)
async def test_a_swap_with_no_object_asks_which_to_swap_and_never_removes_or_adds(text, lang):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None, text
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown)
    assert "反映" not in reply_of(events) and ("どの" in reply_of(events) or "Which" in reply_of(events))
    specs = replace_specs(payload)
    assert specs and all(s.op == "replace" and s.with_id and s.target in acts(shown) for s in specs)


@pytest.mark.asyncio
async def test_a_swap_with_no_object_after_a_reply_about_one_stop_offers_to_swap_that_stop():
    shown, weather = shown_plan("ja")
    turn_text = "別のものにして"
    turn = turn_for(shown, weather, turn_text, "ja")
    ctx = TurnContext(
        messages=[
            {"role": "user", "content": "あぽん西浜ってどんなところ？"},
            {"role": "assistant", "content": "あぽん西浜は日本海を望む日帰り温泉です。"},
            {"role": "user", "content": turn_text},
        ],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    events = [e async for e in route_turn(ctx)]
    payload = plan_of(events)
    specs = replace_specs(payload)
    assert specs and all(s.target == "ACT-1001" and s.with_id for s in specs)
    assert day_shape(payload) == day_shape(shown)


@pytest.mark.asyncio
async def test_an_absent_experience_asked_to_be_swapped_is_said_to_be_absent():
    shown, weather = shown_plan("ja")
    events, _ = await route("土田牧場を別のものに入れ替えて", "ja", shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown)
    assert "土田牧場" in reply_of(events) and "入っていません" in reply_of(events) and "を外す" not in reply_of(events)


@pytest.mark.parametrize("text", ["丸池様を別のものに入れ替えて", "あぽん西浜を別のものにして"])
def test_swapping_a_named_stop_for_something_else_replaces_it_or_says_nothing_fits(text):
    shown, weather = shown_plan("ja")
    ops, result, _ = run(text, "ja", shown, weather)
    assert [(o.op, o.kind) for o in ops] == [("replace", "other")]
    assert "を外す" not in result.change_note and "指定の時間" not in result.change_note


def _plan_with(include, lang="ja", lunch="LUNCH-0001"):
    return lunch_plan(lunch, lang, include=include)


@pytest.mark.parametrize("text,lang,word", [("カヌーを外して", "ja", "カヌー"), ("remove the canoe", "en", "canoe")])
def test_removing_an_experience_that_is_not_in_the_plan_removes_nothing_else(text, lang, word):
    """プランに当たる体験が無いときは、無関係な体験（九十九島）を外さない。LLM が別の操作を作っても使わない。"""
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = _plan_with({"ACT-0216": "morning", "ACT-1002": "afternoon"}, lang)
    ops, result, _ = run(text, lang, shown, weather)
    assert (
        acts(result) == acts(shown)
        and word in result.change_note
        and ("入っていません" in result.change_note or "nothing to remove" in result.change_note)
    )
    turn = turn_for(shown, weather, text, lang)
    llm = run_plan_edit([PlanEditOp(op="remove", target="1")], turn, user_text=text)
    assert acts(llm) == acts(shown)


def test_removing_an_experience_that_is_in_the_plan_is_not_called_absent():
    """名前にその語が入っている体験がプランにあれば、「入っていません」にしない（LLM の操作で外す）。"""
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = _plan_with({"ACT-0601": "morning", "ACT-1001": "afternoon"})
    assert "ACT-0601" in acts(shown)
    ops, _, _ = run("サイクルを外して", "ja", shown, weather)
    assert not any(o.kind == "absent" for o in ops)
    result = run_plan_edit(
        [PlanEditOp(op="remove", target="ACT-0601")],
        turn_for(shown, weather, "サイクルを外して", "ja"),
        user_text="サイクルを外して",
    )
    assert "ACT-0601" not in acts(result) and "入っていません" not in result.change_note


@pytest.mark.parametrize("text", ["うーん", "ええと、どうしようかな"])
def test_a_turn_with_nothing_to_change_asks_what_to_change_and_offers_no_removal(text):
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = shown_plan("ja")
    result = run_plan_edit([], turn_for(shown, weather, text, "ja"), user_text=text)
    assert (
        acts(result) == acts(shown)
        and "変えたい" in result.change_note
        and "外す" not in "".join(o.label for o in (result.question.options if result.question else []))
    )


def test_a_named_stop_that_contains_the_word_waterfall_is_not_a_request_to_add_a_waterfall():
    shown, weather = _plan_with({"ACT-0106": "afternoon", "ACT-0205": "morning"})
    ops, result, _ = run("元滝伏流水を別のものに入れ替えて", "ja", shown, weather)
    assert [(o.op, o.target, o.kind) for o in ops] == [("replace", "ACT-0106", "other")]
    assert "を外す" not in result.change_note


def test_a_llm_swap_that_does_not_fit_does_not_say_a_time_was_specified():
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = _plan_with({"ACT-0216": "morning", "ACT-1002": "afternoon"})
    result = run_plan_edit(
        [PlanEditOp(op="replace", target="2", kind="onsen")],
        turn_for(shown, weather, "うーん", "ja"),
        user_text="うーん",
    )
    assert "指定の時間" not in result.change_note and acts(result) == acts(shown)


@pytest.mark.parametrize(
    "text,lang,absent",
    [("海は外して滝を入れて", "ja", "海はもう入っていません"), ("remove the sea and add a waterfall", "en", "no sea")],
)
def test_removing_what_is_not_there_does_not_stop_the_adding_half(text, lang, absent):
    shown, weather = _plan_with({"ACT-1001": "afternoon"}, lang)
    _, result, _ = run(text, lang, shown, weather)
    assert absent in result.change_note or absent.lower() in result.change_note.lower()
    assert set(acts(result)) - set(acts(shown)), result.change_note  # 入れる側は実行される
    assert result.edit_result["reply"] == result.change_note


@pytest.mark.parametrize("text", ["add a horse riding", "add horse riding", "add the horse riding experience"])
def test_an_english_wish_with_an_article_is_read_and_never_answered_with_remove(text):
    shown, weather = _plan_with({"ACT-0601": "morning", "ACT-1001": "afternoon"}, "en")
    _, result, _ = run(text, "en", shown, weather)
    assert "ACT-0703" in acts(result) or "Horse Riding" in result.change_note
    assert "Remove" not in result.change_note and "could not tell" not in result.change_note


# 相談・拒否・頼みに読んではいけない文


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉のキャンセル料は？", "ja"),
        ("温泉の入浴料はいらないの？", "ja"),
        ("温泉はなしでも楽しめる？", "ja"),
        ("外さなくていいか迷っています", "ja"),
        ("いい感じですね", "ja"),
        ("いい感じのお店はありますか？", "ja"),
        ("What if it rains? Should I drop the hot spring?", "en"),
        ("Does the hot spring have a cancellation fee?", "en"),
    ],
)
async def test_questions_and_impressions_that_only_share_words_are_not_read_as_requests(text, lang):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    reply = reply_of(events) if events else ""
    assert not reply or not (
        "外しますか" in reply
        or reply.startswith("Remove")
        or "どこを変えたいですか" in reply
        or "のままにします" in reply
        or "leave the plan" in reply
    ), reply


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang", [("そのままでいいよ", "ja"), ("leave it", "en")])
async def test_leave_it_after_a_removal_confirmation_keeps_the_plan(text, lang):
    shown, weather = shown_plan(lang)
    first, _ = await route(
        "温泉はいらないかな？" if lang == "ja" else "Should I skip the hot spring?", lang, shown, weather
    )
    from app.schemas.plan import PlanPayload

    asked = PlanPayload.model_validate(plan_of(first))
    assert asked.question is not None
    events, _ = await route(text, lang, asked, weather)
    assert events is not None
    payload = plan_of(events)
    assert day_shape(payload) == day_shape(shown) and payload["question"] is None
    assert "のまま" in reply_of(events) or "leave" in reply_of(events).lower()


@pytest.mark.asyncio
async def test_swapping_a_named_experience_that_is_not_in_the_plan_is_said_to_be_absent_even_if_its_name_has_a_kind_word():
    shown, weather = shown_plan("ja")  # 元滝伏流水（名前に「滝」「水」）はプランに無い
    assert "ACT-0106" not in acts(shown)
    events, _ = await route("元滝伏流水を別のものに入れ替えて", "ja", shown, weather)
    assert events is not None
    assert (
        day_shape(plan_of(events)) == day_shape(shown)
        and "元滝伏流水" in reply_of(events)
        and "入っていません" in reply_of(events)
    )
