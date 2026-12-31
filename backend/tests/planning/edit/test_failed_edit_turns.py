"""全台本で落ちた直しのターンを、実データと固定気象で再現する。外部接続は使わない。"""

import io
import re
import sys
import tokenize
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.settings import Settings
from app.schemas.plan import Interest, Origin
from app.usecases.chat_turn.plan_narration import chat_plan_text
from app.usecases.planning.apply.preferences import observe
from app.usecases.planning.core.plan_view import activities, minutes
from app.usecases.planning.core.turn_args import EditSpec, PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.read.request_kind import lunch_request
from app.usecases.planning.run.edit_state import near_sea
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_edit, run_plan_edit
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import strip_change_log
from tests.planning.edit.test_planning_edit_engine import NOW, D
from tests.support.planning_fakes import rain, state, unknown

CASE_DAY = date(2027, 10, 28)  # 台本の日付（予報の無い日。晴れの前提で組む）
GENERIC = "今の時間と条件では、この直しを入れられません"
LOG = re.compile(r"多めにしました|少なめにしました|控えめにしました|変わりませんでした|最も近い数")


def _origin(st, oid):
    o = next(o for o in D.origins if o.id == oid)
    st.origin = Origin(kind="station", ref=o.id, label=o.label, lat=o.lat, lon=o.lon)


def _sentences(text):
    return len(re.findall(r"[。？]|[.?!](?:\s|$)", text))


async def _say(shown, wx, text, lang="ja", prev=""):
    t = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=wx, lang=lang, prev_assistant=prev)
    p = await run_plan_day(PlanDayArgs(), t)
    return p, chat_plan_text(p, t, Settings())


@pytest.fixture
def onsen_only():
    """1ターン目：道の駅おおうち発 13:00・大人3人・温泉 → あぽん西浜だけ。"""
    st = state(CASE_DAY, party_size=3, start_time=780, has_car=True)
    observe(st, "onsen", 2.0, 1.0)
    _origin(st, "ORG-0006")
    st.chosen_values = ["rest"]
    wx = unknown(CASE_DAY, now=NOW)
    shown = plan(st, NOW, wx, data=D)
    assert [s.activity_id for s in shown.slots if s.activity_id] == ["ACT-1001"]
    return shown, wx


@pytest.fixture
def two_named():
    """1ターン目：滝めぐり・お昼ねむの丘・眺海の湯。"""
    st = state(CASE_DAY, party_size=2, start_time=540, end_time=990, has_car=True)
    _origin(st, "ORG-0018")
    st.chosen_values = ["view"]
    st.day.include = dict.fromkeys(["ACT-0901", "ACT-1002"], "any")
    st.day.counts = {"morning": 1, "afternoon": 1}
    wx = unknown(CASE_DAY, now=NOW)
    shown = plan(st, NOW, wx, data=D)
    assert [s.activity_id for s in shown.slots] == ["ACT-0901", None, "ACT-1002"]
    return shown, wx


# 1. 入れ替え・移動を好みの経路にしない／変更の記録を出さない


@pytest.mark.asyncio
async def test_replace_onsen_with_waterfall(onsen_only):
    shown, wx = onsen_only
    text = "温泉の代わりに滝や湧き水を見たいです。替えてください"
    t = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=wx)
    assert [o.op for o in ops_from_text(text, t)] == ["replace"]
    p, reply = await _say(shown, wx, text)
    assert "ACT-1001" not in activities(p)
    assert any("water" in {D.activities[a].primary_tag, D.activities[a].secondary_tag} for a in activities(p))
    assert not LOG.search(reply) and _sentences(reply) <= 3
    assert p.edit_result["changed"]


@pytest.mark.asyncio
async def test_onsen_last_already_in_afternoon(two_named):
    shown, wx = two_named
    p, reply = await _say(shown, wx, "温泉は最後にして、午後に入れるようにしてね")
    assert not LOG.search(reply) and GENERIC not in reply
    assert "眺海の湯" in reply and "午後" in reply
    assert activities(p)["ACT-1002"].start == "12:55"


@pytest.mark.asyncio
async def test_onsen_moves_to_last_afternoon():
    st = state(CASE_DAY, party_size=2, start_time=540, end_time=990, has_car=True)
    _origin(st, "ORG-0018")
    st.chosen_values = ["view"]
    st.day.include = dict.fromkeys(["ACT-0901", "ACT-1002"], "any")
    st.day.pace = "full"
    wx = unknown(CASE_DAY, now=NOW)
    shown = plan(st, NOW, wx, data=D)
    assert minutes(activities(shown)["ACT-1002"].start) < 720
    p, reply = await _say(shown, wx, "温泉は最後にして、午後に入れるようにしてね")
    onsen = activities(p)["ACT-1002"]
    assert minutes(onsen.start) >= 720
    assert max(activities(p).values(), key=lambda s: minutes(s.start)).activity_id == "ACT-1002"
    assert not LOG.search(reply) and _sentences(reply) <= 3


@pytest.mark.parametrize(
    "text,lang",
    [
        ("滝・湧水・海を多めにしました、温泉・ひと休みを多めにしました（プランは変わりませんでした）", "ja"),
        ("温泉・ひと休みを多めにしました（プランは変わりませんでした）", "ja"),
        ("温泉・ひと休みを多めにしました、滝を控えめにしました。", "ja"),
        ("More waterfalls; More hot springs (The plan did not change)", "en"),
        ("More waterfalls. More hot springs (The plan did not change).", "en"),
    ],
)
def test_strip_change_log_every_join_form(text, lang):
    assert strip_change_log(text, lang) == ""


def test_change_log_never_reaches_the_reply(two_named):
    """好みの経路が記録だけを返しても、会話の返事には出さない（安全網）。"""
    shown, wx = two_named
    payload = shown.model_copy(deep=True)
    payload.change_note = "温泉・ひと休みを多めにしました（プランは変わりませんでした）"
    t = PlanTurn(plan_payload=shown, user_text="温泉がいいな", now=NOW, weather=wx)
    reply = chat_plan_text(payload, t, Settings())
    assert reply and not LOG.search(reply)
    payload.edit_result = {
        "reply": "滝・湧水・海を多めにしました、温泉・ひと休みを多めにしました（プランは変わりませんでした）。眺海の湯を外しました。"
    }
    assert chat_plan_text(payload, t, Settings()) == "眺海の湯を外しました。"


# 2. 名指しの追加は名前と理由・その場所への入れ替え


@pytest.mark.asyncio
async def test_named_add_names_target_and_offers_swap_to_it(onsen_only):
    shown, wx = onsen_only
    p, reply = await _say(shown, wx, "丸池様も入れてください")
    assert reply.startswith("今の時間（13:00〜") and "丸池様は入りません" in reply
    assert re.search(r"終わりを\d+:\d\dまで延ばせば入れられます", reply)
    assert "指定の時間と条件では" not in reply and "旧青山本邸" not in reply
    specs = [EditSpec.loads(o.action.value) for o in p.question.options if o.action.kind == "edit"]
    assert {s.op for s in specs} == {"extend", "replace"}
    for spec in specs:
        accepted = run_edit(spec, p.plan_state, p, NOW, wx, D).payload
        assert "ACT-0214" in activities(accepted)
    assert _sentences(reply) <= 3


# 3. ゆったり＝減らす（名指しだけの行程でも）・理由の無い拒否文を出さない


@pytest.mark.asyncio
async def test_relax_removes_one_keeps_lunch_and_slow(two_named):
    shown, wx = two_named
    p, reply = await _say(shown, wx, "ちょっと詰まっているので、もう少しゆったりにしたいです")
    assert len(activities(p)) == 1 and "ACT-0901" in activities(p)
    lunch = [s.lunch.spot_id for s in p.slots if s.lunch]
    assert lunch == [s.lunch.spot_id for s in shown.slots if s.lunch]
    assert p.plan_state.day.pace == "slow"
    assert GENERIC not in reply and not LOG.search(reply)
    assert "お昼は" in reply and _sentences(reply) <= 3


def test_card_pinned_stops_are_not_removed_and_reason_is_given(two_named):
    shown, wx = two_named
    shown = shown.model_copy(deep=True)
    shown.plan_state.pinned = {"morning": "ACT-0901", "afternoon": "ACT-1002"}
    p = run_plan_edit(
        [], PlanTurn(plan_payload=shown, user_text="行く場所をちょっと減らしてください", now=NOW, weather=wx)
    )
    assert set(activities(p)) == {"ACT-0901", "ACT-1002"}
    assert GENERIC not in p.change_note and "選んでいただいた" in p.change_note


# 4. 出発の変更は組み直し・削除の案を出さない


def test_en_time004_from_2pm_rebuilds_without_removal_offer():
    day = date(2026, 10, 28)
    st = state(day, party_size=3, effort="easy")
    _origin(st, "ORG-0006")
    st.interests = {"mountain": Interest(mean=2.0, n=0.25, status="inferred")}
    wx = rain(day, now=NOW)
    shown = plan(st, NOW, wx, data=D, lang="en")
    assert [s.activity_id for s in shown.slots if s.activity_id] == ["ACT-0605", "ACT-0904", "ACT-1002"]
    t = PlanTurn(plan_payload=shown, user_text="from 2 pm", now=NOW, weather=wx, lang="en")
    p = run_plan_edit([], t)
    assert p.plan_state.conditions.start_time.value == 840
    assert p.status == "ok" and activities(p)
    assert p.change_note.startswith("Set departure to 14:00.")
    assert "No experiences fit" not in p.change_note and "Remove" not in p.change_note
    assert not (
        p.question
        and any(o.action.kind == "edit" and EditSpec.loads(o.action.value).op == "remove" for o in p.question.options)
    )
    assert p.change_note.count("no longer fits the new time window") == 3  # 体験2件＋お昼1件


# 5. 「お昼を選んで」は直し、「どこで食べればいい？」は問い


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Where do we eat? Pick a lunch place for us.", True),
        ("Choose a lunch spot, please.", True),
        ("Where should we eat lunch? Pick one for us.", True),
        ("お昼の場所を決めて", True),
        ("昼食はどこか選んでください", True),
        ("お昼はどこで食べればいい？", False),
        ("Where should we eat lunch?", False),
        ("Is there a place to eat near the pond?", False),
    ],
)
def test_lunch_request_needs_a_request_verb(text, expected):
    assert lunch_request(text) is expected


@pytest.mark.asyncio
async def test_en_pick_lunch_is_set_lunch_and_repeat_differs():
    from app.usecases.planning.run.plan_readers import normal_plan_readers

    day = date(2026, 10, 28)
    st = state(day, party_size=2, start_time=540, end_time=990, has_car=True)
    _origin(st, "ORG-0011")
    st.chosen_values = ["local", "learn"]
    st.day.include = {"ACT-0214": "any"}
    wx = rain(day, now=NOW)
    shown = plan(st, NOW, wx, data=D, lang="en")
    shown, first = await _say(shown, wx, "We need to be back by 4 pm for another appointment.", "en")
    assert shown.plan_state.conditions.end_time.value == 960
    text = "Where do we eat? Pick a lunch place for us."
    t = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=wx, lang="en")
    assert [o.op for o in ops_from_text(text, t)] == ["set_lunch"] and not normal_plan_readers(t)
    p, reply = await _say(shown, wx, text, "en", prev=first)
    assert not t.question and p.edit_result
    assert "Lunch" in reply and _sentences(reply) <= 3 and reply != first
    q, again = await _say(p, wx, text, "en", prev=reply)
    assert again != reply and "lunch" in again.lower() and "departure time" not in again
    assert _sentences(again) <= 3


@pytest.mark.asyncio
async def test_en_chat_turn_routes_pick_lunch_to_code_reply():
    from app.schemas.knowledge import GrepResult, SearchResult
    from tests.chat.test_tools import FakeStore, hit
    from tests.support.chat_fakes import ScriptedChatModel, collect, only

    day = date(2026, 10, 28)
    st = state(day, party_size=2, start_time=540, end_time=960, has_car=True)
    _origin(st, "ORG-0011")
    st.day.include = {"ACT-0214": "any"}
    wx = rain(day, now=NOW)
    shown = plan(st, NOW, wx, data=D, lang="en")
    llm = ScriptedChatModel(
        script=[
            {"tool_calls": [{"name": "edit_plan", "id": "e", "args": {}}]},
            {"content": "UNTRUSTED LONG ANSWER FROM SEARCH."},
        ]
    )
    t = PlanTurn(now=NOW, weather=wx, lang="en")
    events = await collect(
        messages=[{"role": "user", "content": "Where do we eat? Pick a lunch place for us."}],
        llm=llm,
        store=FakeStore(SearchResult(hits=[hit()]), GrepResult(matches=[])),
        settings=Settings(answer_check_enabled=False),
        plan_payload=shown,
        plan_turn=t,
    )
    choice = llm.seen_tool_choice[0]
    assert isinstance(choice, dict) and choice["function"]["name"] == "edit_plan"
    answer = "".join(e["text"] for e in only(events, "token"))
    for replacement in only(events, "answer_replace"):
        answer = replacement["text"]
    assert "UNTRUSTED" not in answer and "lunch" in answer.lower()
    assert len(llm.seen_messages) == 1


# 6. 海の近く：入れば入れる／入らなければ理由と確かめた案


@pytest.fixture
def yuza_morning():
    """1ターン目：丸池様・サケ・旧青山本邸・お昼、帰着 13:45。"""
    st = state(CASE_DAY, party_size=2, start_time=540, end_time=990, has_car=True)
    _origin(st, "ORG-0011")
    st.chosen_values = ["local", "view"]
    st.day.include = dict.fromkeys(["ACT-0214", "ACT-0809"], "any")
    st.day.counts = {"morning": 3, "afternoon": 0}
    wx = unknown(CASE_DAY, now=NOW)
    shown = plan(st, NOW, wx, data=D)
    assert [s.activity_id for s in shown.slots] == ["ACT-0214", "ACT-0905", "ACT-0809", None]
    return shown, wx


@pytest.mark.asyncio
async def test_sea_stop_is_added_when_it_fits(yuza_morning):
    shown, wx = yuza_morning
    p, reply = await _say(shown, wx, "せっかくだから海の近くも寄りたいな")
    added = set(activities(p)) - set(activities(shown))
    assert added and all(near_sea(D.activities[a], D) for a in added)
    assert set(activities(shown)) <= set(activities(p))
    assert any({D.activities[a].primary_tag, D.activities[a].secondary_tag} & {"water", "onsen"} for a in added)
    assert not LOG.search(reply) and _sentences(reply) <= 3 and "移動が合いません" not in reply


@pytest.mark.asyncio
async def test_sea_stop_that_does_not_fit_gives_verified_option():
    st = state(CASE_DAY, party_size=2, start_time=540, end_time=990, has_car=True)
    _origin(st, "ORG-0011")
    st.chosen_values = ["local", "view"]
    st.day.include = dict.fromkeys(["ACT-0214", "ACT-0809"], "any")
    st.day.pace = "full"
    wx = unknown(CASE_DAY, now=NOW)
    shown = plan(st, NOW, wx, data=D)
    p, reply = await _say(shown, wx, "せっかくだから海の近くも寄りたいな")
    if set(activities(p)) - set(activities(shown)):
        return
    edits = [EditSpec.loads(o.action.value) for o in p.question.options if o.action.kind == "edit"]
    assert edits, reply
    assert reply.startswith("海の近くの") and "「" in reply
    for spec in edits:
        accepted = run_edit(spec, p.plan_state, p, NOW, wx, D).payload
        assert any(near_sea(D.activities[a], D) for a in activities(accepted))


def test_near_sea_includes_seaside_town_venues_only():
    assert near_sea(D.activities["ACT-1001"], D)  # あぽん西浜（海水浴場のそば）
    assert near_sea(D.activities["ACT-1002"], D)  # ねむの丘（日本海を望む）
    for aid in ("ACT-0214", "ACT-0809", "ACT-0905", "ACT-0811", "ACT-0704"):
        assert not near_sea(D.activities[aid], D)


# 7. 日本語の時刻の範囲は「〜」


@pytest.mark.parametrize(
    "module",
    [
        "app/usecases/planning/run/plan_edit.py",
        "app/usecases/planning/run/edit_check.py",
        "app/usecases/planning/run/edit_texts.py",
        "app/usecases/planning/run/edit_state.py",
        "app/usecases/planning/run/edit_dropped.py",
        "app/usecases/planning/run/edit_read_stages.py",
        "app/usecases/planning/run/edit_apply_ops.py",
        "app/usecases/planning/run/edit_build_stages.py",
        "app/usecases/planning/run/edit_reply_change.py",
        "app/usecases/planning/run/edit_offers.py",
        "app/usecases/planning/run/edit_closing.py",
        "app/usecases/planning/run/edit_spec_offers.py",
        "app/usecases/i18n.py",
    ],
)
def test_japanese_strings_never_use_en_dash(module):
    source = (Path(__file__).resolve().parents[3] / module).read_text()
    bad = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if (
            tok.type in (tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1))
            and "–" in tok.string
            and re.search(r"[ぁ-んァ-ヶ一-龥（）]", tok.string)
            and not tok.string.startswith(('"""', "'''"))
        ):
            bad.append((tok.start[0], tok.string))
    # 英語の文だけが「–」を使う（docstring の説明は除く）
    assert not bad, bad


# 8. 延ばした帰りは条件の行にも出す


def test_consent_extension_updates_condition_end():
    from tests.planning.edit.test_dead_end_edits import LATER, MORE, edit
    from tests.planning.edit.test_dead_end_edits import live as _live

    day = date(2026, 10, 31)
    st = state(day, start_time=540, party_size=2, has_car=True)
    st.origin = Origin(kind="here", label="現在地", lat=39.386, lon=140.049)
    st.chosen_values = ["view", "local"]
    st.weather_mode = "fair"
    st.pinned = {"morning": "ACT-0907"}
    wx = rain(day, now=NOW)
    shown = plan(st, NOW, wx, data=D)
    shown = edit(shown, wx, LATER)
    before = next(a for a in shown.assumptions if a.key == "end_time").value_label
    result = edit(shown, wx, MORE)
    until = result.plan_state.day.evening_until
    assert until and result.return_leg
    label = next(a for a in result.assumptions if a.key == "end_time").value_label
    assert minutes(result.return_leg.time) > minutes(re.search(r"\d+:\d\d", before)[0])
    assert re.search(r"\d+:\d\d", label)[0] == f"{until // 60}:{until % 60:02d}"
    assert minutes(re.search(r"\d+:\d\d", label)[0]) >= minutes(result.return_leg.time)
