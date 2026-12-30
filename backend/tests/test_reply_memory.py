from types import SimpleNamespace

from app.usecases.chat_turn.answer_repair import dedupe_repeated_answer
from app.usecases.conversation_memory import *


def test_reply_history():
    assert distinct_plan_reply("同じです。", ["同じです！", "別の返事"]) == "行程はこのままです。"
    assert distinct_plan_reply("違います", ["同じです"]) == "違います"
    assert reply_key(" OK! ") == reply_key("ok")


def test_marker():
    assert (
        strip_history_markers("(Plan displayed. See “Current plan” for its contents.)", "en")
        == "The plan remains unchanged."
    )
    assert (
        strip_history_markers("変更しました。（プランを表示しました。今の中身は「表示中のプラン」）")
        == "変更しました。"
    )
    assert strip_history_markers("［前のプラン：記録済み］") == "プランは変えていません。"


def test_hint():
    addition = "Mototaki is already in your plan (from 10:10)."
    assert activity_hint_known(addition, "cool", [addition])
    assert activity_hint_known(addition, "the first stop", [])
    assert activity_hint_known(addition, "Mototaki?", [], ["Mototaki"])
    assert not activity_hint_known(addition, "where?", ["Other is already in your plan"])


def test_caveat():
    c = SimpleNamespace(rule_id="BEAR-2")
    render = lambda cs, lang: "注意：クマに注意。" if cs else ""
    assert novel_caveats([c], ["注意：クマに注意。"], "散策したい", "ja", render) == []
    assert novel_caveats([c], ["注意：クマに注意。"], "クマは？", "ja", render) == [c]
    assert novel_caveats([c], ["注意：クマに注意。"] + ["別"] * 6, "散策したい", "ja", render) == [c]


def test_confirmation():
    assert (
        dedupe_confirmation("一次情報でご確認ください。\n説明です。一次情報でご確認ください。").count("一次情報") == 1
    )


def test_fuzzy():
    a = "確認できたのは、別名がこの土地の水に由来しているという点です。資料にはその歴史も詳しく記載されています。"
    assert dedupe_repeated_answer(a + "\n\n" + a.replace("という点", "こと")) == a
    assert dedupe_repeated_answer("- 短い行\n\n- 短い行").count("短い行") == 2


def test_confirmation_preserves_conditions_and_format():
    text = "道は閉鎖中です。一次情報でご確認ください。\n\n出典: 資料\n営業は一次情報でご確認ください。"
    fixed = dedupe_confirmation(text)
    assert "閉鎖中" in fixed and "\n\n出典: 資料\n" in fixed
    assert fixed.count("一次情報") == 1


def test_fuzzy_sentence():
    a = "確認できたのは、別名がこの土地の豊かな水の流れに由来しているという点で、資料にはその歴史も詳しく記載されています。"
    assert dedupe_repeated_answer(a + a.replace("という点で", "ことで")) == a


def test_distinct_fallback():
    history = ["同じです。", "行程はこのままです。"]
    assert distinct_plan_reply("同じです。", history) == "プランは変えていません。"


def test_fuzzy_keeps_changed_numbers_and_negation():
    a = "この施設について確認できたのは、こちらの資料に掲載された営業時間が午前9時からとなっているということです。"
    assert "午前10時" in dedupe_repeated_answer(a + "\n\n" + a.replace("午前9時", "午前10時"))
    b = "この施設について確認できたのは、こちらの資料に記載された条件で利用することができるということです。"
    assert "できない" in dedupe_repeated_answer(b + "\n\n" + b.replace("できる", "できない"))


def test_repeated_reply_for_actual_change_does_not_claim_unchanged():
    assert distinct_plan_reply("外しました。", ["外しました。"], changed=True) == "プランを更新しました。"


import pytest


@pytest.mark.asyncio
async def test_edit_delegated_as_question_has_code_reply(monkeypatch):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.planning.core.turn_args import PlanTurn

    shown = PlanPayload(status="ok", plan_state=PlanState())
    turn = PlanTurn(plan_payload=shown, lang="en", user_text="Back to our plan, can you give us longer for lunch?")

    async def block(*a):
        return "Current plan"

    async def no_hint(*a):
        return None

    monkeypatch.setattr("app.usecases.plan_edit_tool.shown_plan_block", block)
    monkeypatch.setattr("app.usecases.chat_turn.sources.placeless_hint_for_turn", no_hint)

    class Graph:
        async def astream_events(self, *a, **kw):
            yield {"event": "on_tool_start", "name": "edit_plan", "run_id": "edit", "data": {"input": {}}}
            turn.question = True  # run_plan_day returns shown, without adding an edited payload
            yield {"event": "on_tool_end", "name": "edit_plan", "run_id": "edit", "data": {"output": "Current plan"}}
            raise AssertionError("No narration is needed for a delegated edit with no change")

    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": turn.user_text}], plan_turn=turn, graph=Graph(), settings=Settings()
        )
    ]
    assert [e["data"]["text"] for e in events if e["event"] == "token"] == ["The plan remains unchanged."]
    assert not any(e["event"] in ("plan", "error") for e in events)
    assert events[-1]["event"] == "done"


def test_marker_only_actual_change():
    assert (
        strip_history_markers("(Plan displayed. See “Current plan” for its contents.)", "en", changed=True)
        == "I updated the plan."
    )


def test_confirmation_never_drops_safety_clause():
    text = "クマの危険があるため一次情報でご確認ください。一次情報でご確認ください。"
    assert "クマの危険" in dedupe_confirmation(text)


def test_repeats_recent_sentence_and_similarity():
    from app.usecases.conversation_memory import drop_recent_sentences, minimal_ack, repeats_recent

    hist = [
        "雨の日に海を眺めながら温まるのは、晴れて九十九島を歩くのとはまた違った良さがありますね。良い一日になりますように。"
    ]
    assert repeats_recent(
        "雨の日に海を眺めながら温まるのは、晴れて九十九島を歩くのとはまた違った良さがありますね。良い一日になりますように。",
        hist,
    )
    assert repeats_recent("そうですね。良い一日になりますように。", hist)
    assert not repeats_recent("ええ、眺海の湯はきっと気持ちいいですよ。", hist)
    assert drop_recent_sentences("そうですね。良い一日になりますように。", hist) == "そうですね。"
    assert drop_recent_sentences("良い一日になりますように。", hist) == ""
    assert minimal_ack(["ええ。"], "ja") != "ええ。"
    assert not repeats_recent("Glad you like it.", [])


@pytest.mark.asyncio
async def test_small_talk_regenerates_when_it_repeats():
    from app.core.settings import Settings
    from app.schemas.chat import ChatMessage
    from app.usecases.chat_turn import stream_chat_turn
    from tests.chat_fakes import ScriptedChatModel

    same = "眺海の湯で温まる時間は、きっと心地よいものになりますね。"
    model = ScriptedChatModel(script=[{"content": same}, {"content": "ええ、楽しみですね。"}])
    history = [
        ChatMessage(role="user", content="へえ"),
        ChatMessage(role="assistant", content=same),
        ChatMessage(role="user", content="なるほど"),
    ]
    events = [e async for e in stream_chat_turn(history, llm=model, settings=Settings(answer_check_enabled=False))]
    text = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert text == "ええ、楽しみですね。"
    assert model.seen_tools == [None, None]


def test_distinct_plan_reply_sees_through_history_marker():
    from app.usecases.conversation_memory import distinct_plan_reply

    hist = ["［前のプラン：記録済み］丸池様を午前に移し、元滝伏流水を午後に移しました（帰着 14:30）。"]
    out = distinct_plan_reply("丸池様を午前に移し、元滝伏流水を午後に移しました（帰着 14:30）。", hist, "ja")
    assert "丸池様を午前に移し" not in out
    assert distinct_plan_reply("出発を10:00にしました。", hist, "ja") == "出発を10:00にしました。"


def test_drop_repeated_confirmation():
    from app.usecases.conversation_memory import drop_repeated_confirmation

    hist = [
        "…です。Opening periods and conditions change by year, so please check the latest information before planning a visit."
    ]
    t = "It is 2,236 m high.\nOpening periods and conditions change by year, so please check the latest information before planning a visit."
    assert drop_repeated_confirmation(t, hist).strip() == "It is 2,236 m high."
    assert drop_repeated_confirmation(t, []) == t
    fee = "入浴料は450円です。料金は年度により変わるため、最新情報は一次情報でご確認ください。"
    assert drop_repeated_confirmation(fee, ["最新情報は一次情報でご確認ください。"]) == fee
    bear = "散策できます。クマの出没は最新情報を確認してください。"
    assert drop_repeated_confirmation(bear, ["最新情報は一次情報でご確認ください。"]) == bear


def test_plan_intent_and_routing_words():
    from app.usecases.pending_reply import info_request, new_plan_request, plan_intent

    assert not plan_intent("It's so cold today I didn't feel like going out")
    assert not plan_intent("寒くて出かける気がしなかった")
    assert info_request("Tell me about the Kujukushima in Kisakata too")
    assert info_request("九十九島のことも教えて")
    assert new_plan_request(
        "Could we plan a day trip on Monday from 9 am, two adults with a car, leaving Kisakata Station?"
    )
    assert not new_plan_request("Is the plan too long?")


def test_drop_consecutive_repeats():
    from app.usecases.conversation_memory import drop_consecutive_repeats

    prev = (
        "トイレは入口にあります。\n\nMaruike-sama Pond and Ushiwatari River Walk is already in your plan (from 12:50)."
    )
    now = "It is a short walk.\n\nMaruike-sama Pond and Ushiwatari River Walk is already in your plan (from 12:50)."
    assert drop_consecutive_repeats(now, prev) == "It is a short walk."
    assert (
        drop_consecutive_repeats("（出典: 04_主要景勝地.md > 元滝）", "（出典: 04_主要景勝地.md > 元滝）")
        == "（出典: 04_主要景勝地.md > 元滝）"
    )
    bear = "クマ鈴を持ってください。"
    assert drop_consecutive_repeats(bear, bear) == bear
    assert (
        drop_consecutive_repeats(
            "丸池様を外しました。お昼は道の駅のままです。", "九十九島を外しました。お昼は道の駅のままです。"
        )
        == "丸池様を外しました。"
    )
    same = "今のプランでは昼食の長さが固定です。午後の立ち寄りを減らす案があります。"
    assert (
        drop_consecutive_repeats(same, "午後の立ち寄りを減らす案があります。今のプランでは昼食の長さが固定です。") == ""
    )
    assert drop_consecutive_repeats("短い。", "短い。") == "短い。"


def test_plan_day_drops_out_of_range_llm_args():
    from app.usecases.tools import validate_plan_args

    args = validate_plan_args({"when_text": "この週末", "party_size": {"value": 0, "source": "stated"}})
    assert args.party_size is None or getattr(args.party_size, "value", 1) != 0


def test_edit_offer_reply_is_kept_even_if_repeated(monkeypatch):
    from types import SimpleNamespace as NS

    from app.core.settings import get_settings
    from app.usecases.chat_turn import plan_narration

    offer = "今の時間（13:00〜16:45）では、もう1つは入りません。終わりを17:50まで延ばせば入れられます。「延ばす」なら選べます。"
    payload = NS(
        question=NS(kind="edit"),
        status="ok",
        date="2027-10-28",
        slots=[],
        edit_result={"reply": offer},
        change_note=None,
    )
    before = NS(question=None, status="ok", date="2027-10-28", slots=[], edit_result=None)
    turn = NS(
        plan_payload=before,
        lang="ja",
        user_text="入浴の他に自然体験を組み込めないですか？",
        prev_assistant=offer,
        recent_assistant=[offer],
        edit=None,
    )
    from app.usecases.planning.run import edit_build_stages, edit_closing

    for module in (edit_build_stages, edit_closing, plan_narration):
        monkeypatch.setattr(module, "unchanged_time_reply", lambda *a, **k: "")
    monkeypatch.setattr("app.usecases.planning.read.edit_request.ops_from_text", lambda *a, **k: [])
    monkeypatch.setattr(plan_narration, "raw_chat_plan_text", lambda *a, **k: offer)
    out = plan_narration.chat_plan_text(payload, turn, get_settings())
    assert "延ば" in out and out.startswith("さきほどと同じで")


def test_minimal_ack_by_kind_and_whole_reply_repeat():
    from app.usecases.conversation_memory import _MINIMAL, minimal_ack, repeats_recent

    assert minimal_ack([], "ja", "closing") in _MINIMAL["ja"]["closing"]
    assert minimal_ack([], "en", "thanks") in _MINIMAL["en"]["thanks"]
    first = minimal_ack([], "ja", "ack")
    assert minimal_ack([first], "ja", "ack") != first
    assert repeats_recent("ええ。", ["ええ。"])


def test_dedupe_drops_short_sentence_that_only_repeats_the_previous_phrase():
    """同じ文を重ねない：「…については、手元の資料では確認できませんでした。手元の資料では確認できませんでした。」"""
    text = "元滝伏流水の駐車場にはトイレがあります。月光川水系のサケ遡上については、手元の資料では確認できませんでした。手元の資料では確認できませんでした。"
    assert (
        dedupe_repeated_answer(text)
        == "元滝伏流水の駐車場にはトイレがあります。月光川水系のサケ遡上については、手元の資料では確認できませんでした。"
    )
    short = "駐車場があります。トイレもあります。"
    assert dedupe_repeated_answer(short) == short


@pytest.mark.parametrize(
    "text",
    [
        "7月と8月は営業しています。8月は営業しています。",  # 文の途中の一部は別の事実
        "駐車場は無料ですが、トイレは有料です。トイレは無料です。",
        "夏は海水浴ができますが、冬は海水浴ができません。海水浴ができません、とも言えます。",
        "新幹線の駅から徒歩約20分です。在来線の駅から徒歩約20分です。",
        "5月から10月は営業しています。10月は営業しています。",
        "A is open, but B is closed in winter. B is closed in summer.",
    ],
)
def test_dedupe_keeps_sentences_that_are_not_a_repeat_of_the_clause_tail(text):
    from app.usecases.answer_check import dedupe_sentences

    assert dedupe_repeated_answer(text) == text and dedupe_sentences(text) == text
