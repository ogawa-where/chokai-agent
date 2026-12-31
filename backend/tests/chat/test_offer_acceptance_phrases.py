"""案のあとの「それで」・受け入れの読みすぎ・お昼なし・入っている場所・夕日・枠の指し方・山・案の文・考えの表示（ja/en）。"""

import re
from datetime import date

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.edit_texts import short_name
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.shown_plan_replies import (
    acceptance_edit_spec,
    proposal_reply,
    pure_acceptance,
    strip_filler,
    sun_note,
    sunset_reply,
    sunset_request,
)
from tests.planning.edit.test_edit_ops import turn
from tests.planning.edit.test_planning_edit_engine import run, setup


def _offered(lang="ja"):
    t0 = turn(lang=lang)
    first = list(t0.plan_payload.slots)[0].title
    t = turn(
        text="代わりになにがいい？" if lang == "ja" else "What would be good instead?",
        lang=lang,
        previous=first + ("はいかがですか" if lang == "ja" else " is nice"),
    )
    return proposal_reply(t)


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "それで"),
        ("ja", "それでいい"),
        ("ja", "じゃあそれで"),
        ("ja", "OK"),
        ("ja", "はい"),
        ("ja", "お願い"),
        ("en", "yes"),
        ("en", "sure"),
        ("en", "do it"),
        ("en", "OK!"),
    ],
)
@pytest.mark.asyncio
async def test_s1_acceptance_picks_first_offer(lang, text):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn

    offered = _offered(lang)
    assert offered.question and acceptance_edit_spec(offered, text) is not None
    t = turn(shown=offered, text=text, lang=lang, previous=offered.change_note)
    events = [e async for e in stream_chat_turn([HumanMessage(content=text)], plan_turn=t, settings=Settings())]
    assert not any(e["event"] in ("tool_start", "error") for e in events)
    reply = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert reply and "どの場所" not in reply and "could not tell" not in reply
    assert any(e["event"] == "plan" for e in events)
    assert set(activities(t.payloads[-1])) != set(activities(offered))


@pytest.mark.parametrize(
    "text,expected",
    [
        ("それで", True),
        ("じゃあ、それで。", True),
        ("はい、お願いします", True),
        ("ok", True),
        ("sounds good", True),
        ("ok back to the plan, can we finish earlier", False),
        ("はい、でも終わりを早くしたい", False),
        ("それでお昼はどこ？", False),
    ],
)
def test_s2_acceptance_only_when_alone(text, expected):
    assert pure_acceptance(text) is expected


@pytest.mark.parametrize(
    "text,rest",
    [
        ("ふーん。お昼はどこになってる？", "お昼はどこになってる？"),
        ("なるほど、午後は？", "午後は？"),
        ("hmm, where is lunch?", "where is lunch?"),
        ("へえ", "へえ"),
        ("お昼はどこ？", "お昼はどこ？"),
    ],
)
def test_s2_filler_not_a_preamble(text, rest):
    assert strip_filler(text) == rest


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "ok back to the plan, can we finish earlier"),
        ("en", "can we finish earlier"),
        ("ja", "もっと早く終わりたい"),
    ],
)
def test_s2_finish_earlier_is_an_edit(lang, text):
    t = turn(text=text, lang=lang)
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "set_end"
    before = t.plan_payload.return_leg.time
    p = run_plan_edit(ops, t, user_text=text)
    h, m = map(int, p.return_leg.time.split(":"))
    bh, bm = map(int, before.split(":"))
    assert h * 60 + m < bh * 60 + bm
    assert "this is your plan" not in p.change_note


@pytest.mark.parametrize(
    "lang,text",
    [("ja", "お昼いらない"), ("ja", "昼は抜きで"), ("ja", "お昼なしで"), ("en", "no lunch"), ("en", "skip lunch")],
)
def test_s3_no_lunch_removes_the_slot(lang, text):
    t = turn(text=text, lang=lang)
    assert any(s.lunch for s in t.plan_payload.slots)
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "set_lunch" and ops[0].kind == "none"
    p = run_plan_edit(ops, t, user_text=text)
    assert not any(s.lunch for s in p.slots)
    assert set(activities(p)) == set(activities(t.plan_payload))
    assert p.plan_state.day.lunch_skip
    assert ("お昼の枠を外" if lang == "ja" else "took the lunch slot out") in p.change_note
    assert "お弁当を持っていく案" not in p.change_note and "packed lunch" not in p.change_note


def test_s3_bento_means_bring_own_lunch():
    t = turn(text="お弁当持っていく")
    p = run_plan_edit(ops_from_text("お弁当持っていく", t), t, user_text="お弁当持っていく")
    assert "お弁当" in p.change_note and not any(s.lunch and s.lunch.spot_id for s in p.slots)


@pytest.mark.parametrize("lang,text", [("ja", "丸池様も入れて"), ("en", "add Maruike Pond too")])
def test_s4_already_in_plan_offers_no_extension(lang, text):
    t = turn(text=text, lang=lang)
    p = run_plan_edit(ops_from_text(text, t), t, user_text=text)
    assert ("もうプランに入っています" if lang == "ja" else "already in your plan") in p.change_note
    assert re.search(r"\d+:\d{2}", p.change_note)
    assert p.question is None and p.slots == t.plan_payload.slots
    assert "延ば" not in p.change_note and "xtend" not in p.change_note


@pytest.mark.parametrize(
    "lang,text", [("ja", "夕日見れるとこ入れられる？"), ("en", "Can you add somewhere to see the sunset?")]
)
def test_s5_sunset_request_offers_a_place_at_sunset(lang, text):
    t = turn(text=text, lang=lang)
    assert sunset_request(text)
    p = sunset_reply(t)
    assert re.search(r"16:4\d", p.change_note)  # その日の日の入り
    assert p.question and p.question.options[0].action.kind == "edit"
    assert ("眺海の湯" if lang == "ja" else "Nemu-no-Oka") in p.change_note
    assert p.slots == t.plan_payload.slots  # 案を出すだけ。入れていない


@pytest.mark.parametrize(
    "lang,text", [("ja", "11月2日、何時に下山すれば安全？"), ("en", "what time should I be down before dark?")]
)
def test_s5_sun_note_gives_the_sunset_time(lang, text):
    note = sun_note(turn(text=text, lang=lang), lang)
    assert note and re.search(r"1[67]:\d{2}", note)
    assert ("確認できない" in note) if lang == "ja" else ("unavailable" in note)  # 「と言わない」の指示として


def test_s5_sunset_time_question_is_not_an_edit_request():
    assert not sunset_request("日の入りは何時？")


@pytest.mark.parametrize(
    "lang,text,key",
    [("en", "swap the morning one for something shorter", "ACT-0214"), ("ja", "午前のを短いのに替えて", "ACT-0214")],
)
def test_s6_morning_one_is_resolved(lang, text, key):
    t = turn(text=text, lang=lang)
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "replace" and ops[0].target == key and ops[0].kind == "shorter"
    p = run_plan_edit(ops, t, user_text=text)
    assert "どの場所のこと" not in p.change_note and "could not tell" not in p.change_note
    assert not (p.question and any("外す" in o.label or o.label.startswith("Remove") for o in p.question.options))


@pytest.mark.parametrize(
    "lang,text,first", [("ja", "最初のを外して", "ACT-0214"), ("en", "remove the first one", "ACT-0214")]
)
def test_s6_first_one(lang, text, first):
    t = turn(text=text, lang=lang)
    ops = ops_from_text(text, t)
    assert ops[0].op == "remove" and ops[0].target == first


@pytest.mark.parametrize("lang,text", [("ja", "やっぱ山もちょっと入れたい"), ("en", "I want to add a mountain too")])
def test_s7_mountain_request_does_not_add_other_places(lang, text):
    t = turn(text=text, lang=lang)
    ops = ops_from_text(text, t)
    assert ops and ops[0].kind == "mountain"
    p = run_plan_edit(ops, t, user_text=text)
    assert "旧青山本邸" not in p.change_note and "Aoyama" not in p.change_note
    assert not (p.question and any("青山" in o.label or "Aoyama" in o.label for o in p.question.options))


def test_s8_proposal_sentence_and_short_button():
    t = turn(shown=run(setup(480), "ja"), text="もう1つ入れて")
    p = run_plan_edit(ops_from_text("もう1つ入れて", t), t, user_text="もう1つ入れて")
    assert re.search(r"を短くして、.+を足せます（帰着 \d+:\d{2}）。入れますか？", p.change_note)
    assert "短縮" not in p.change_note and "追加を足せ" not in p.change_note
    label = p.question.options[0].label
    assert label.endswith("を足す") and len(label) <= 24
    t = turn(shown=run(setup(480), "en"), text="one more please", lang="en")
    p = run_plan_edit(ops_from_text("one more please", t), t, user_text="one more please")
    assert "You can shorten" in p.change_note and "Add it?" in p.change_note
    assert len(p.question.options[0].label) < len(p.change_note)


def test_s8_short_name():
    assert short_name("遊佐町の無料レンタサイクル") == "無料レンタサイクル"
    assert short_name("丸池様") == "丸池様"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_s10_no_car_first_reply_says_taxi_once(lang):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.write.answer_text import plan_answer_text

    t = turn(lang=lang)
    p = t.plan_payload.model_copy(deep=True)
    p.plan_state.conditions.has_car.value = False
    text = plan_answer_text(p, "", get_planning_data(), lang, first_ok=True)
    key = "タクシーなどの利用を見込んでいます" if lang == "ja" else "assumed a taxi or similar"
    assert text.count(key) == 1
    again = plan_answer_text(p, "", get_planning_data(), lang, first_ok=False)
    assert key not in again


@pytest.mark.parametrize(
    "lang,forecast,word", [("ja", "くもり", "くもり"), ("ja", "晴れ", "晴れ"), ("en", "くもり", "cloudy")]
)
def test_s11_summary_uses_forecast_word(lang, forecast, word):
    from app.usecases.answers.thought import _weather

    p = turn(lang=lang).plan_payload.model_copy(deep=True)
    p.mode = "fair" if p.mode == "rain" else p.mode
    p.weather.available = True
    p.weather.text = forecast + "時々雨"
    out = []
    _weather(p, lang, lambda ja, en: out.append((ja, en)))
    assert word in " ".join(out[0][0 if lang == "ja" else 1])
    if forecast == "くもり":
        assert "晴れ" not in " ".join(out[0][0]) and "fair" not in " ".join(out[0][1])


def test_s13_recheck_skips_a_second_search_on_a_covered_topic():
    import json

    from app.usecases.chat_turn.recheck import _topic_covered

    first = json.dumps({"queries": ["元滝伏流水 トイレ 駐車場"], "hits": [{"doc": "x"}]})
    assert _topic_covered([first], ["元滝伏流水"], ["トイレ", "便所"])
    assert not _topic_covered([first], ["法体の滝"], ["トイレ"])
    assert not _topic_covered([json.dumps({"queries": ["元滝伏流水 トイレ"], "hits": []})], ["元滝伏流水"], ["トイレ"])


def test_s9_only_out_of_scope_notes_are_flagged():
    from app.usecases.chat_turn.sse_events import tool_start_event

    assert tool_start_event("1", "scope_note", {"reason": "鳥海国定公園と無関係な話題"}).out_of_scope
    assert not tool_start_event("2", "scope_note", {"reason": "聞き取りの答え"}).out_of_scope
    assert not tool_start_event("3", "scope_note", {"reason": "挨拶"}).out_of_scope
