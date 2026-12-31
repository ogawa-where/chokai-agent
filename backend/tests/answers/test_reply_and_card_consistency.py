"""返答・答え・カードの食い違いの回帰"""

import pytest

from app.usecases.planning.read.edit_request import ops_from_text
from tests.support.shown_plan_support import base_plan, turn_of


@pytest.mark.parametrize(
    "text,lang",
    [
        ("やっぱりお昼を戻して", "ja"),
        ("Actually put lunch back", "en"),
        ("Put the lunch back please", "en"),
        ("Bring lunch back", "en"),
        ("add lunch back in", "en"),
    ],
)
def test_putting_lunch_back_reads_as_a_lunch_request_in_both_languages(text, lang):
    shown, weather = base_plan(lang)
    ops = ops_from_text(text, turn_of(shown, weather, text, lang))
    assert [o.op for o in ops] == ["set_lunch"], text


# 相づち・感想への返事は、プランの中身を言い直さない決まった短い返事


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("ありがとう", "ja"),
        ("いいですね", "ja"),
        ("なるほど", "ja"),
        ("これで行きます", "ja"),
        ("Thanks", "en"),
        ("Sounds good", "en"),
        ("Got it", "en"),
        ("We'll go with this", "en"),
    ],
)
async def test_an_acknowledgement_of_a_shown_plan_gets_a_fixed_reply_that_does_not_retell_the_plan(text, lang):
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import reply_of, route
    from tests.support.chat_fakes import ScriptedChatModel
    from tests.support.plan_edit_support import shown_plan

    shown, weather = shown_plan(lang)
    model = ScriptedChatModel(script=[{"content": "お昼も軽くできてよかったですね。丸池様と遊楽里とあぽん西浜です。"}])
    events, _ = await route(text, lang, shown, weather, llm=model)
    assert events is not None
    reply = reply_of(events)
    assert reply and not model.seen_messages  # LLM の自由文に任せない
    assert not any(n in reply for n in ("丸池", "あぽん", "遊楽里", "Maruike", "Apon", "Yurari", "lunch", "お昼"))
    assert not [e for e in events if e["event"] == "plan"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("いいですね、でも温泉は外して", "ja"), ("Thanks, but skip the hot spring", "en")]
)
async def test_an_acknowledgement_that_carries_a_request_is_not_an_acknowledgement(text, lang):
    from app.usecases.dialogue.small_talk_reply import small_talk_kind
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import plan_of, route
    from tests.support.plan_edit_support import shown_plan

    assert small_talk_kind(text, lang) is None
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    payload = plan_of(events) if events else None
    assert events is None or (payload and "ACT-1001" not in [s["activity_id"] for s in payload["slots"]])


# 雨の前提で行程が変わったら、何を何に替えたかを言う（ja・en 同じ）


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_a_rain_rebuild_that_changes_the_plan_says_what_was_replaced(lang):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.run.engine import rebuild_for_direction
    from tests.support.plan_edit_support import NOW, shown_plan

    shown, weather = shown_plan(lang, include={"ACT-0601": "morning", "ACT-1001": "afternoon"})
    result = rebuild_for_direction(shown, "rain", NOW, weather, get_planning_data(), lang)
    ids = [s.activity_id for s in result.slots if s.activity_id]
    assert "ACT-0601" not in ids  # 屋外の自転車は雨の案から外れる
    made = "I made a plan for rain" if lang == "en" else "雨でも楽しめる案を組みました"
    assert result.change_note.startswith(made) and len(result.change_note) > len(made) + 8
    assert "ACT-0601" not in result.change_note
    assert result.proposal_note == made[:24]
    assert ("Bicycle" if lang == "en" else "レンタサイクル") in result.change_note  # 外した体験の名前


# 季節の質問のカードと一覧


def test_a_one_day_summer_event_is_not_a_card_for_a_winter_question():
    from datetime import date

    from app.catalog.activity_store import get_planning_data
    from app.usecases.answers.answer_cards import activity_cards

    data = get_planning_data()
    text = "鳥海山7合目横断トレッキング"
    assert activity_cards(text, None, "ja", data, date(2026, 12, 1), date(2027, 2, 28)) == []
    assert [c["activity_id"] for c in activity_cards(text, None, "ja", data, date(2026, 8, 1), date(2026, 8, 31))] == [
        "ACT-1104"
    ]


def test_the_season_list_tells_the_model_which_experiences_are_outdoors():
    from datetime import date

    from app.catalog.activity_store import get_planning_data
    from app.usecases.answers.answer_cards import season_hint

    data = get_planning_data()
    for lang in ("ja", "en"):
        hint = season_hint(
            "冬にできることは？" if lang == "ja" else "What can I do in winter?", date(2026, 12, 18), data, lang
        )
        rows = hint["experiences"]
        assert rows and all(r.get("setting") for r in rows)
        by_name = {r["name"]: r["setting"] for r in rows}
        outdoor = {
            data.activities[a].name(lang) for a in data.activities if data.activities[a].indoor_outdoor == "outdoor"
        }
        assert all(by_name[n] != "indoor" for n in by_name if n in outdoor)
        assert len(hint["note"]) <= 120


# 理由文が途中で切れない


def test_a_ja_reason_does_not_stop_at_a_dangling_node():
    from app.schemas.plan import Interest
    from tests.answers.test_reasons import render

    r = render("ja", interests={"water": Interest(mean=1, status="inferred")})
    assert (
        r.text == "滝・湧水・海に関心がありそうです"
    )  # 主句だけでも「…ので」で切れた形にしない（カードは先頭の句だけを出す）
    r = render(
        "ja", interests={"water": Interest(mean=2, status="confirmed", evidence="もっと滝を")}, mode="rain", weather=1
    )
    assert r.clauses[0] == "『もっと滝を』と伺いました" and r.clauses[1].startswith("雨でも楽しめます")
    r = render("ja")  # 主句が無く所要の句だけ: 続く句が無いので文として終える
    assert r.text.endswith("選びました") and not r.text.endswith("ので")


@pytest.mark.parametrize("field", ["reason.quote", "reason.interest", "reason.interest_inferred"])
def test_a_main_reason_clause_is_a_complete_phrase_in_ja(field):
    from app.usecases.i18n import t

    assert not t(field, "ja", evidence="温泉に行きたい", tag="温泉").endswith("ので")


def test_an_english_wish_cut_at_the_evidence_limit_is_not_quoted_in_the_reason():
    from app.usecases.planning.read.matching import note_said
    from tests.support.plan_edit_support import DAY
    from tests.support.planning_fakes import state

    st = state(DAY)
    from app.schemas.plan import Interest

    said = "I want to go to Maruike Pond and a hot spring"
    st.interests["onsen"] = Interest(mean=2, status="confirmed", evidence="I want to go to Maruike Pond and a hot")
    note_said(st, said)
    assert st.said == []  # 「…and a hot」と語の途中で切れた引用は、理由文に出さない
    st.interests["onsen"] = Interest(mean=2, status="confirmed", evidence="I want to go to Maruike Pond")
    note_said(st, said)
    assert st.said == ["I want to go to Maruike Pond"]  # 接続の語の前で終わる句は引用してよい


# プランそのものへの質問に、知識のカードを付けない


@pytest.mark.parametrize(
    "question,lang,cards",
    [
        ("何時に帰れる？", "ja", 0),
        ("全部でいくらかかる？", "ja", 0),
        ("What time do we get back?", "en", 0),
        ("元滝伏流水は何時まで？", "ja", 1),
        ("元滝伏流水の料金はいくら？", "ja", 1),
    ],
)
def test_a_question_about_the_plan_itself_gets_no_knowledge_card(question, lang, cards):
    from app.usecases.answers.answer_cards import turn_cards
    from tests.support.plan_edit_support import shown_plan, turn_for

    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, question, lang)
    answer = (
        "元滝伏流水を足すと、帰着は 17:35 ごろです。"
        if lang == "ja"
        else "Adding Motodaki Fushiryusui would put you back at 17:35."
    )
    assert len(turn_cards(turn, answer, shown, lang, planned=False)) == cards


@pytest.mark.parametrize(
    "note,heading",
    [
        ("No change for rain. I checked the plan: these experiences are fine in the rain.", "No change for rain"),
        (
            "I checked the plan for rain, and it is fine, as these experiences work in the rain.",
            "I checked the plan for",
        ),
        (
            "雨の日の前提で見直しましたが、今の行程は雨でも楽しめる体験なので変えていません。",
            "雨の日の前提で見直しましたが",
        ),
        ("I made a plan for rain. Moved A to the morning.", "I made a plan for rain"),
        ("丸池様を外しました。帰着は12:35です。", "丸池様を外しました"),
        ("", ""),
    ],
)
def test_a_proposal_heading_is_not_cut_in_the_middle_of_a_word_or_phrase(note, heading):
    from app.usecases.records.snapshot_store import proposal_heading

    assert proposal_heading(note) == heading
