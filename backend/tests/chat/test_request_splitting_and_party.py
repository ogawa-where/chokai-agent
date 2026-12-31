"""読み残し・出発地と日付の自由文・友人の人数。LLM はフェイク（頼みの読み取りと返事の組み立てはコード）"""

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.dates import find_date_phrases
from app.usecases.planning.core.origin import origin_question, resolve_place, stated_origin
from app.usecases.planning.core.turn_args import PartyArg, PlanDayArgs, PlanTurn
from app.usecases.planning.read.party_roster import friends_count
from app.usecases.planning.read.unread import clauses, substantive, unread_clauses
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.run.unread_probe import Reader
from tests.support.chat_fakes import ScriptedChatModel, collect
from tests.support.planning_fakes import fair, state
from tests.support.shown_plan_support import NOW, base_plan, turn_of
from tests.support.tools_support import FakeStore

DATA = get_planning_data()
NOTE = "の部分は反映できていません。1 つずつ言ってもらえれば直します。"


async def _settled(lang="ja"):
    shown, weather = base_plan(lang)
    payload = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "", lang))
    payload.question = None
    payload.edit_result = None
    return payload, weather


async def _turn(text, lang="ja", shown=None, weather=None, args=None, prev="プランです。"):
    """plan_day を空の引数で呼ぶ LLM で 1 ターン流し、（最終の本文, plan イベント）を返す。shown が None ならプランの前（聞き取り）。"""
    if shown is None:
        weather = fair(date(2026, 10, 29), now=NOW)
        turn = PlanTurn(user_text=text, now=NOW, weather=weather, lang=lang)
        messages = [{"role": "user", "content": text}]
        kwargs = {}
    else:
        turn = PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown.model_copy(deep=True),
            user_text=text,
            now=NOW,
            weather=weather,
            lang=lang,
        )
        turn.prev_assistant = prev
        messages = [{"role": "assistant", "content": prev}, {"role": "user", "content": text}]
        kwargs = {"plan_payload": shown.model_copy(deep=True), "plan_state": shown.plan_state}
    llm = ScriptedChatModel(
        script=[{"tool_calls": [{"name": "plan_day", "id": "p", "args": args or {}}]}, {"content": "はい。"}]
    )
    events = await collect(
        messages=messages,
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        **kwargs,
    )
    reply = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    replace = [e["data"]["text"] for e in events if e["event"] == "answer_replace"]
    plan = next((e["data"] for e in events if e["event"] == "plan"), None)
    return (replace[-1] if replace else reply), plan


# 読み残しの検出：節の分け方と、数える節・数えない節


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "旧青山本邸を外して、丸池様を1時間にして、お昼を30分遅くして",
            ["旧青山本邸を外して", "丸池様を1時間にして", "お昼を30分遅くして"],
        ),
        ("温泉を外して丸池様を入れて", ["温泉を外して", "丸池様を入れて"]),
        ("温泉を外してください", ["温泉を外してください"]),
        ("登山は無し。滝もう一個足して", ["登山は無し", "滝もう一個足して"]),
        ("出発を10時にして！それとお昼は弁当で", ["出発を10時にして", "お昼は弁当で"]),
    ],
)
def test_an_utterance_is_split_into_requests_without_changing_the_wording(text, expected):
    assert clauses(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "ありがとうございます",
        "はい",
        "こんにちは",
        "楽しみです",
        "寒いので",
        "いいですね",
        "温泉はどこにありますか？",
        "お昼は何時からですか",
        "わかりました",
    ],
)
def test_thanks_greetings_reasons_feelings_and_questions_are_not_counted(text):
    assert not substantive(text)


@pytest.mark.parametrize(
    "text",
    [
        "丸池様を1時間にして",
        "お昼を30分遅くして",
        "ヘリコプターに乗りたい",
        "出発は道の駅象潟だ",
        "犬も連れて行きたい",
        "友達と来月の10日に",
        "Make lunch 30 minutes later",
    ],
)
def test_a_clause_with_a_request_or_a_condition_is_counted(text):
    assert substantive(text)


def test_a_reason_in_front_of_the_request_is_not_counted_but_the_request_is():
    assert substantive("寒そうなので温泉は外したい")
    assert not substantive("寒そうなので")


def test_a_clause_the_llm_arguments_stood_on_is_read():
    today = NOW.date()
    assert unread_clauses("ヘリコプターに乗りたい", Reader(DATA, "ja", today))
    assert not unread_clauses("ヘリコプターに乗りたい", Reader(DATA, "ja", today, evidence=["ヘリコプターに乗りたい"]))


# 複数の頼みのうち読まれなかった節を、返事の最後に引用して言う


@pytest.mark.asyncio
async def test_unread_requests_in_a_compound_edit_are_quoted_and_the_applied_one_is_said():
    shown, weather = await _settled()
    reply, _ = await _turn("旧青山本邸を外して、丸池様を1時間にして、お昼を30分遅くして", shown=shown, weather=weather)
    assert "旧青山本邸を外しました" in reply
    assert "「丸池様を1時間にして」「お昼を30分遅くして」" + NOTE in reply
    assert "「旧青山本邸" not in reply  # 実行できた節は「反映できていません」に入れない


@pytest.mark.asyncio
async def test_unread_requests_are_said_in_english_too():
    shown, weather = await _settled("en")
    reply, _ = await _turn(
        "Remove the hot spring, make the waterfall one hour, and make lunch 30 minutes later", "en", shown, weather
    )
    assert "I couldn't apply \"" in reply and "one request at a time" in reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "温泉を外して、出発を10時にして",
        "寒いので温泉を外して。楽しみです",
        "こんにちは、お昼を軽くして、ありがとうございます",
        "温泉を外して、お昼は弁当にして",
    ],
)
async def test_a_fully_read_request_never_gets_the_not_applied_note(text):
    shown, weather = await _settled()
    reply, _ = await _turn(text, shown=shown, weather=weather)
    assert "反映できていません" not in reply


@pytest.mark.asyncio
async def test_an_honest_reply_is_not_followed_by_a_second_note():
    shown, weather = await _settled()
    reply, _ = await _turn("いい感じにして", shown=shown, weather=weather)
    assert "反映できていません" not in reply and "変えたいところ" in reply


@pytest.mark.asyncio
async def test_the_applied_removal_is_said_when_lunch_is_changed_in_the_same_sentence():
    shown, weather = await _settled()
    reply, _ = await _turn("旧青山本邸を外して、出発を10時にして、お昼を軽くして", shown=shown, weather=weather)
    assert "旧青山本邸を外しました" in reply and "出発を10:00にしました" in reply


@pytest.mark.asyncio
async def test_unread_requests_are_said_before_the_plan_too():
    reply, _ = await _turn("10月29日、夫婦で車。ヘリコプターに乗りたい。温泉も入りたい")
    assert "「ヘリコプターに乗りたい」" + NOTE in reply
    assert "「温泉も入りたい」" not in reply and "「10月29日」" not in reply


@pytest.mark.asyncio
async def test_a_first_message_that_is_all_read_gets_no_note():
    reply, _ = await _turn("10月29日、夫婦で車で、温泉に入りたいです。楽しみです")
    assert "反映できていません" not in reply


# 出発地・来月の日付の自由文


@pytest.mark.parametrize(
    "text,label",
    [
        ("出発は道の駅象潟だ", "道の駅象潟"),
        ("出発地は象潟駅です", "象潟駅"),
        ("道の駅鳥海で", "道の駅鳥海"),
        ("道の駅鳥海から出ます", "道の駅鳥海"),
        ("酒田駅の近くです", "酒田駅"),
    ],
)
def test_an_origin_said_as_a_sentence_is_read(text, label):
    found = resolve_place(text, DATA) or stated_origin(text, DATA)
    assert found is not None and found.label == label


@pytest.mark.parametrize(
    "text,expected",
    [
        ("来月の10日です", date(2027, 1, 10)),
        ("来月10日の日曜", date(2027, 1, 10)),
        ("再来月の5日", date(2027, 2, 5)),
        ("今月の25日", date(2026, 12, 25)),
    ],
)
def test_a_day_of_next_month_is_read(text, expected):
    found = find_date_phrases(text, date(2026, 12, 18))
    assert len(found) == 1 and found[0][1] == expected


def _origin_pending():
    st = state(date(2026, 12, 26), party_size=2, has_car=True)
    st.intake = True
    st.asked.extend(["party", "has_car", "stay", "values", "start_time"])
    return PlanPayload(status="need_question", plan_state=st, question=origin_question(st, DATA, "ja")), fair(
        date(2026, 12, 26), now=NOW
    )


async def _pending(text, lang="ja"):
    shown, weather = _origin_pending()
    return await _turn(text, lang, shown, weather, prev="どこから出発しますか？")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,label", [("出発は道の駅象潟だ", "道の駅象潟"), ("道の駅鳥海で", "道の駅鳥海"), ("酒田駅の近くです", "酒田駅")]
)
async def test_an_origin_sentence_answers_the_pending_origin_question(text, label):
    reply, plan = await _pending(text)
    assert plan["plan_state"]["origin"]["label"] == label
    assert "迷ったら" not in reply and label.replace("道の駅", "") in reply


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["酒田のホテルから出ます", "遊佐町の吹浦駅集合です", "現在地でお願いします"])
async def test_an_origin_that_cannot_be_found_is_said_not_acknowledged(text):
    reply, plan = await _pending(text)
    assert "分かりませんでした" in reply and "承知しました" not in reply
    assert plan["plan_state"]["origin"] is None


@pytest.mark.asyncio
async def test_a_date_sentence_is_read_while_the_origin_question_is_waiting():
    reply, plan = await _pending("来月の10日です")
    assert "1月10日" in reply and "答えは、決まったら" not in reply and "迷ったら" not in reply
    assert plan["plan_state"]["conditions"]["visit_date"]["value"] == "2027-01-10"


# 友人の人数


@pytest.mark.parametrize(
    "text,expected",
    [
        ("友人3人と行きます", 3),
        ("友人3人と車2台で", 3),
        ("大学の友人3人と", 3),
        ("私と友人3人です", 3),
        ("友人3人と私で行く", 3),
        ("友達4人で行きたい", 4),
        ("友達5人", 5),
        ("友だち2人", 2),
        ("ともだち3にん", 3),
        ("友人4人で、温泉に行きたい", 4),
        ("私を入れて4人です", None),
        ("全部で5人です", None),
        ("友達3人、私含めて4人", None),
        ("妻と友人2人", None),
        ("友達2人、いや3人", None),
        ("友達3人くらい", None),
        ("友達2人と友人3人", None),
    ],
)
def test_friends_are_counted_the_same_way_whatever_the_word(text, expected):
    assert friends_count(text) == expected


def _party(text, llm=None, lang="ja"):
    st = state(None)
    st.intake = True
    args = PlanDayArgs(party_size=PartyArg(value=llm[0], evidence=llm[1])) if llm else PlanDayArgs()
    return apply_args(
        args, st, text, date(2026, 12, 18), DATA, lang=lang, time_from_text=True
    ).state.conditions.party_size


@pytest.mark.parametrize(
    "text,llm,size",
    [
        ("友人3人と行きます", (3, "友人3人"), 4),
        ("友人3人と行きます", (4, "友人3人"), 4),
        ("友人3人と車2台で", (3, "友人3人"), 4),
        ("大学の友人3人と", None, 4),
        ("友達4人で行きたい", (4, "友達4人"), 5),
        ("友達5人で行く", (6, "友達5人"), 6),
        ("私と友人3人です", None, 4),
        ("友達3人、私含めて4人", None, 4),
        ("男3人女2人、みんな20代です", None, 5),
        ("私を入れて4人です", None, 4),
        ("3人で行きます", None, 3),
        ("大人2", None, 2),
    ],
)
def test_the_party_size_does_not_depend_on_the_word_or_on_how_the_llm_filled_it(text, llm, size):
    assert _party(text, llm).value == size


# 返事の最後に足す位置（answer_replace があれば、その本文へ。無ければ done の直前の token）


@pytest.mark.asyncio
async def test_the_note_goes_into_the_replacement_text_or_before_done(monkeypatch):
    from app.usecases.chat_turn import entry
    from app.usecases.chat_turn import unread_note as unread_check
    from app.usecases.chat_turn.context import TurnContext

    async def fake_parts(*args, **kwargs):
        return ["ヘリコプターに乗りたい"]

    monkeypatch.setattr(unread_check, "unread_parts", fake_parts)
    turn = PlanTurn(user_text="ヘリコプターに乗りたい", now=NOW)
    turn.payloads.append(PlanPayload(status="ok", plan_state=state(None)))  # プランを組む・直す経路が走ったターン
    ctx = TurnContext(messages=[], settings=Settings(intent_llm_enabled=False), turn=turn)
    ctx.said = ["行程はこのままです。"]
    done = {"event": "done", "data": {}}
    replaced = await entry._with_unread_note(
        ctx, turn, [], [{"event": "answer_replace", "data": {"text": "置き換えた本文。", "reasons": []}}, done]
    )
    assert (
        replaced[0]["data"]["text"].startswith("置き換えた本文。\n\n「ヘリコプターに乗りたい」" + NOTE)
        and replaced[-1] is done
        and len(replaced) == 2
    )
    plain = await entry._with_unread_note(ctx, turn, [], [done])
    assert [e["event"] for e in plain] == ["token", "done"] and "ヘリコプターに乗りたい" in plain[0]["data"]["text"]
    ctx.said = ["どこを変えたいのか読み取れませんでした。"]
    assert await entry._with_unread_note(ctx, turn, [], [done]) == [
        done
    ]  # すでに読めなかったと言っている返事には足さない


def test_a_wish_said_as_the_lead_in_to_a_question_is_not_a_request():
    reader = Reader(DATA, "ja", NOW.date())
    assert unread_clauses("ヘリコプターに乗りたいんだけど、1月でも乗れる？", reader) == []
    assert not substantive("出発地はどこでしたか") and not substantive("If I skip the hot spring")
    assert substantive("何か滝を入れて")


@pytest.mark.asyncio
async def test_no_note_when_no_plan_path_ran_in_the_turn(monkeypatch):
    from app.usecases.chat_turn import entry
    from app.usecases.chat_turn import unread_note as unread_check
    from app.usecases.chat_turn.context import TurnContext

    async def fake_parts(*args, **kwargs):
        return ["ヘリコプターに乗りたい"]

    monkeypatch.setattr(unread_check, "unread_parts", fake_parts)
    turn = PlanTurn(user_text="ヘリコプターに乗りたい", now=NOW)  # plan_day も直しも走らず、LLM が文章で答えただけ
    ctx = TurnContext(messages=[], settings=Settings(intent_llm_enabled=False), turn=turn)
    ctx.said = ["ヘリコプターの遊覧飛行はありません。"]
    done = {"event": "done", "data": {}}
    assert await entry._with_unread_note(ctx, turn, [], [done]) == [done]


@pytest.mark.parametrize(
    "text",
    [
        "遊楽里は残して",
        "keep lunch",
        "今のままで",
        "外さないで",
        "I don't want to drop the hot spring",
        "Please don't remove anything",
        "no need to change anything",
    ],
)
def test_a_request_to_keep_things_as_they_are_is_not_counted(text):
    assert not substantive(text)


@pytest.mark.asyncio
async def test_a_read_request_that_failed_without_a_word_in_the_reply_is_said(monkeypatch):
    from app.usecases.chat_turn import unread_note
    from app.usecases.planning.read.edit_request import PlanEditOp

    # 発話の中で読まれた操作（「他の景色のいい所に替えて」は、外す節と一緒のときだけ replace に読まれる）
    monkeypatch.setattr(
        Reader,
        "edit_ops",
        lambda self, c: (
            [PlanEditOp(op="remove", target="ACT-0214")] * ("外して" in c)
            + [PlanEditOp(op="replace", kind="other")] * ("他の景色" in c)
        ),
    )
    shown, weather = await _settled()
    text = "丸池様を外して、他の景色のいい所に替えて"
    pre = unread_note.snapshot(
        PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown.model_copy(deep=True),
            user_text=text,
            now=NOW,
            weather=weather,
        )
    )
    real = shown.model_copy(
        update={
            "edit_result": {
                "status": "partial",
                "applied": ["remove"],
                "not_applied": [{"op": "replace", "reason": "unresolved_kind"}],
                "reply": "",
                "changed": True,
            }
        }
    )
    quiet = await unread_note.unread_parts(pre, [], None, [], "ja", real, "丸池様を外しました。")
    said = await unread_note.unread_parts(
        pre, [], None, [], "ja", real, "丸池様を外しました。他の景色のいい所は見つかりませんでした。"
    )
    assert "他の景色のいい所に替えて" in quiet and "丸池様を外して" not in quiet
    assert (
        "他の景色のいい所に替えて" not in said or said == quiet
    )  # 返事が理由を言っていれば、この経路では足さない（別の経路の読み残しは別）


def test_an_origin_that_is_already_the_current_one_is_said_as_already_so():
    from app.usecases.planning.write.answer_text import states_current_condition

    shown, _ = base_plan()
    shown.plan_state.origin = resolve_place("道の駅鳥海", DATA)
    assert states_current_condition(shown, "道の駅鳥海から出ます", DATA) and states_current_condition(
        shown, "出発は道の駅鳥海だ", DATA
    )
    assert not states_current_condition(shown, "道の駅象潟から出ます", DATA)


@pytest.mark.asyncio
async def test_a_request_no_applied_operation_explains_is_said_when_something_failed_silently(monkeypatch):
    """できなかった操作を節に結べなくても、実行された操作のどれにも当たらない直しの節を言う（返事が理由を言っていないとき）。"""
    from app.usecases.chat_turn import unread_note
    from app.usecases.planning.read.edit_request import PlanEditOp

    shown, weather = await _settled()
    text = "丸池様を外して、他の景色のいい所に替えて"
    pre = unread_note.snapshot(
        PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown.model_copy(deep=True),
            user_text=text,
            now=NOW,
            weather=weather,
        )
    )
    # 「他の景色…」は、外す節と一緒のときだけ add に読まれる（単独では何も読まれない）。外す節は、実行された remove を生んだ節
    monkeypatch.setattr(
        Reader,
        "edit_ops",
        lambda self, c: (
            [PlanEditOp(op="remove", target="ACT-0214")] * ("外して" in c)
            + [PlanEditOp(op="add", kind="scenic")] * ("外して" in c and "他の景色" in c)
        ),
    )
    real = shown.model_copy(
        update={
            "edit_result": {
                "status": "partial",
                "applied": ["remove"],
                "not_applied": [{"op": "add", "reason": "unresolved_kind"}],
                "reply": "",
                "changed": True,
            }
        }
    )
    parts = await unread_note.unread_parts(pre, [], None, [], "ja", real, "丸池様を外しました。")
    assert parts == ["他の景色のいい所に替えて"]


@pytest.mark.asyncio
async def test_the_probe_uses_the_history_read_during_the_turn(monkeypatch):
    """履歴を読む段のあとの直前の返事（「学習館」のような短い名指しを決める）を、読み残しの試し読みも使う。"""
    from app.usecases.chat_turn import entry
    from app.usecases.chat_turn import unread_note as unread_check
    from app.usecases.chat_turn.context import TurnContext

    seen = {}

    async def fake_parts(pre, *args, **kwargs):
        seen["prev"] = pre.prev_assistant
        return []

    monkeypatch.setattr(unread_check, "unread_parts", fake_parts)
    turn = PlanTurn(user_text="学習館を外して", now=NOW)
    turn.payloads.append(PlanPayload(status="ok", plan_state=state(None)))
    pre = unread_check.snapshot(turn)
    turn.prev_assistant = "遊佐町歴史民俗学習館の見学を入れています。"  # read_history が決める
    ctx = TurnContext(messages=[], settings=Settings(intent_llm_enabled=False), turn=turn)
    await entry._with_unread_note(ctx, pre, [], [{"event": "done", "data": {}}])
    assert seen["prev"] == "遊佐町歴史民俗学習館の見学を入れています。"
