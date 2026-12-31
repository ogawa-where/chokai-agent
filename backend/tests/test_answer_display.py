import json
from datetime import UTC, datetime, timezone

import pytest
from langchain_core.messages import AIMessageChunk

from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.routers import chat as chat_router
from app.usecases import chat_turn
from app.usecases.accounts import accounts
from app.usecases.answers.answer_display import clean_english_answer
from app.usecases.chat_turn import answer_repair
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.records import conversations, turn_prep


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Maruike-sama (丸池様) is a spring-fed pond.", "Maruike-sama is a spring-fed pond."),
        ("Maruike Shrine (丸池神社)", "Maruike Shrine"),
        ("Maruike Shrine (丸池神社の池・社叢)", "Maruike Shrine"),
        ("It is listed (里の名水・やまがた百選).", "It is listed."),
        ("Komazaki site (小山崎遺跡)", "Komazaki site"),
        ("Maruike-sama （ 丸池様、湧水 １２３ ） is blue.", "Maruike-sama is blue."),
        ("The pond (about 20 m) is blue (0234-72-5892).", "The pond (about 20 m) is blue (0234-72-5892)."),
        ("Maruike-sama (丸池様 spring) (123) （２０）", "Maruike-sama (丸池様 spring) (123) （２０）"),
        ("丸池様（丸池神社の池・社叢）は湧水です。", "丸池様（丸池神社の池・社叢）は湧水です。"),
        ("丸池様 (丸池神社) は青い池です。WiFi", "丸池様 (丸池神社) は青い池です。WiFi"),
        ("Visit Maruike-sama\n(丸池様).", "Visit Maruike-sama\n."),
    ],
)
def test_clean_english_answer(text, expected):
    assert clean_english_answer(text) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("user_lang", ["en", "ja"])
@pytest.mark.parametrize("repair", [False, True])
async def test_final_display_and_saved_answer_cleaned_after_checks(monkeypatch, user_lang, repair):
    original = "Maruike-sama (丸池様) is a spring-fed pond."
    checked = []
    repaired = original + " Visit Maruike Shrine (丸池神社)." if repair else original

    async def check(text, sources, **kwargs):
        checked.append(text)
        return (repaired, ["place_name"]) if repair else None

    monkeypatch.setattr(answer_repair, "repair_turn_answer", check)

    class Graph:
        async def astream_events(self, *args, **kwargs):
            yield {
                "event": "on_chat_model_stream",
                "run_id": "answer",
                "data": {"chunk": AIMessageChunk(content=original)},
            }
            yield {"event": "on_chat_model_end", "run_id": "answer", "data": {}}

    real_stream = chat_turn.stream_chat_turn

    def stream(messages, **kwargs):
        return real_stream(messages, graph=Graph(), **kwargs)

    monkeypatch.setattr(chat_router, "stream_chat_turn", stream)
    repos = MemoryRepos()
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "Researcher", user_lang, now)
    prep = await turn_prep.prepare_turn(repos, user, None, "What is Maruike-sama like?", now)
    chunks = [chunk async for chunk in chat_router._sse_stream(repos, prep, Settings(caveats_enabled=False))]
    events = [json.loads(chunk.split("data: ", 1)[1]) for chunk in chunks]
    assert checked == [original]
    expected = clean_english_answer(repaired)
    assert events[-2]["text"] == expected  # done の直前の最終置換
    assert "language_cleanup" in events[-2]["reasons"]
    saved = await repos.list_messages(prep.conversation.id)
    assert saved[-1].content == expected
    spans = events[-1]["highlights"]
    assert spans and spans[0]["text"] == "Maruike-sama is a spring-fed pond"
    assert all(expected[s["start"] : s["end"]] == s["text"] for s in spans)
    assert saved[-1].meta["highlights"] == spans
    assert saved[-1].meta["highlight_count"] == len(spans)


def test_plan_narration_cleaned_without_changing_japanese(monkeypatch):
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.write import answer_text

    text = "Visit Maruike Shrine (丸池神社)."
    monkeypatch.setattr(answer_text, "_plan_answer_text", lambda *args, **kwargs: text)
    payload = PlanPayload(status="need_date", plan_state={})
    assert plan_answer_text(payload, lang="en") == "Visit Maruike Shrine."
    assert plan_answer_text(payload, lang="ja") == text


def test_gloss_inside_a_japanese_name_is_kept():
    from app.usecases.answers.answer_display import clean_english_answer

    text = "Excluded: 象潟口（鉾立）から鳥海山・新山 日帰り登山 because rain is forecast, and Maruike Shrine (丸池神社) stays open."
    assert clean_english_answer(text) == (
        "Excluded: 象潟口（鉾立）から鳥海山・新山 日帰り登山 because rain is forecast, and Maruike Shrine stays open."
    )


def test_leading_japanese_gloss_inside_mixed_parentheses_is_dropped():
    from app.usecases.answers.answer_display import clean_english_answer

    assert (
        clean_english_answer(
            'A town natural monument, "Maruike Shrine\'s Pool and Shrine Grove" (丸池神社の池・社叢, town designation No. 10).'
        )
        == 'A town natural monument, "Maruike Shrine\'s Pool and Shrine Grove" (town designation No. 10).'
    )
    assert (
        clean_english_answer('Mototaki Falls (元滝伏流水, "Mototaki underground spring") is a spring.')
        == 'Mototaki Falls ("Mototaki underground spring") is a spring.'
    )
    # 読点の両側が日本語なら日本語だけの注釈で、注釈の全体を取り除く
    assert clean_english_answer("Yuza (遊佐、吹浦) is here.") == "Yuza is here."


from app.usecases.answer_check import hedge_english
from app.usecases.answers.answer_display import clean_user_wording


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ナレッジには「水温10度」と記載されています。", "公園の資料には「水温10度」と記載されています。"),
        ("The knowledge only describes a spring.", "The park's materials only describe a spring."),
        (
            "安全ゲートの考え方では、行程の推定終了時刻が16時です。",
            "日帰りで回れる時間を考えると、行程の終了時刻の目安が16時です。",
        ),
        ("ツールでplan_dayのゲートを確認。", "確認の手順で日帰りプラン作成の条件を確認。"),
        (
            "両方ともトイレの記載があります。\n元滝: トイレあり。\nねむの丘: 手元の資料では確認できませんでした。",
            "元滝: トイレあり。\nねむの丘: 手元の資料では確認できませんでした。",
        ),
    ],
)
def test_user_wording(text, expected):
    assert clean_user_wording(text) == expected


@pytest.mark.parametrize("prefix", ["I couldn't confirm", "I cannot verify", "I was unable to determine"])
def test_uncertain_drinkability_does_not_become_double_negative(prefix):
    text = f"{prefix} from the materials whether the water at Mototaki is safe to drink."
    assert hedge_english(text) == text
    assert "not necessarily safe" in hedge_english("The water is safe to drink.")


@pytest.mark.parametrize(
    ("body", "source", "caution"),
    [
        ("牛渡川のトイレは資料では確認できません。", "出典: 06_水環境.md > 湧水", "現地の案内表示をご確認ください。"),
        ("Toilets at Ushiwatari River are not confirmed.", "Sources: Water > Springs", "Please check locally."),
    ],
)
def test_preserve_body_when_only_sources_or_cautions_remain(body, source, caution):
    from app.usecases.answers.answer_display import has_answer_body, preserve_answer_body

    original = body + "\n" + source
    for remaining in ("", source, caution + "\n" + source):
        assert preserve_answer_body(original, remaining) == original
        assert not has_answer_body(remaining)
