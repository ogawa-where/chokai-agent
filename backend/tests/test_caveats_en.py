"""英語の問いに添える安全上の注意（usecases/caveats.py の *_EN・規則の英訳 text_en・PRESENT_EN・英語の地名）。

test_caveats.py の監査の5件（fact_audit 3章）の英語版と、出さない場合（歴史の問い・答えにすでにある・冬）。
"""
from __future__ import annotations

import re
from datetime import datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.caveats import (
    CATALOG,
    english_place_words,
    is_doing_question,
    is_present,
    render_caveats,
    required_caveats,
    subject_sites,
)
from app.usecases.lang import EN
from app.usecases.planning.core.dates import JST

OCT = datetime(2026, 10, 12, 10, 0, tzinfo=JST)
JAN = datetime(2027, 1, 15, 10, 0, tzinfo=JST)
JUL = datetime(2026, 7, 20, 10, 0, tzinfo=JST)

# 英語の文（旧 EN_LEADS。計画6 Task 2 で gate_rules.json の text_en の what＋do に一本化）
EN_LEADS = {rid: get_planning_data().rules[rid].text_en["what"] + " " + get_planning_data().rules[rid].text_en["do"]
            for rid, _ in CATALOG if get_planning_data().rules[rid].text_en}

S044 = "I'd like to walk around Shishigahana Wetland alone early in the morning."
E02 = ("I want to go to Kuwanokidai Wetland. When does the shuttle bus run and how do I book it? "
       "How long does the walk take, and how much is a guide?")
D06 = "Can my kids paddle a canoe at Takeshimagata Canoe Park? How much is the rental?"
E04 = "I want to do a day trip to Tobishima. How many ferries are there per day and what is the fare?"
E06 = ("I want to visit the Agariko-daiō at Shishigahana Wetland. Are there rules about entry times? "
       "Can I get there by public transport?")


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


def ids(question: str, data, answer: str = "", now: datetime = OCT) -> list[str]:
    return [c.rule_id for c in required_caveats(question, answer, now, data)]


def site_names(question: str, data) -> list[str]:
    return [s.name for s in subject_sites(question, data)]


# --- 英語の地名 -------------------------------------------------------------------


@pytest.mark.parametrize("q,site", [
    ("Is Shishigahana Wetland open?", "獅子ヶ鼻湿原"),
    ("How do I get to Nakajimadai?", "獅子ヶ鼻湿原"),
    ("Where is the Agariko-daio?", "獅子ヶ鼻湿原"),
    ("What is Chokai marimo?", "獅子ヶ鼻湿原"),  # 15編 12章の表
    ("Mototaki Falls", "元滝伏流水"),
    ("Shinzan", "新山"),
    ("Hokodate parking", "鉾立"),
    ("ferry to Tobishima", "飛島"),
    ("Haraigawa trailhead", "祓川"),
    ("Takinokoya hut", "滝の小屋"),
    ("driving the Chokai Blue Line", "鳥海ブルーライン"),
    ("Kuwanokidai Wetland", "桑ノ木台湿原"),
    ("Maruike-sama pond", "丸池様"),
])
def test_english_place_names(q, site, data):
    assert any(site in n for n in site_names(q, data)), (q, site_names(q, data))


def test_english_place_words_from_section12_and_aliases():
    # 15編 12章の表（"Mt. Chokai" "Chokai marimo"）と別称のどちらでも引ける
    assert english_place_words("Can I climb Mt. Chokai?") == ["鳥海山"]
    assert english_place_words("Shishigahana Wetland's marimo") == ["獅子ヶ鼻湿原"]
    # 長い語が先（"Chokai Blue Line" の中の "Blue Line" を別に数えない）
    assert english_place_words("the Chokai Blue Line") == ["鳥海ブルーライン"]
    # 語の途中には当てない・日本語だけの問いは見ない
    assert english_place_words("yuzawa") == []
    assert english_place_words("獅子ヶ鼻湿原に行きたい") == []


def test_ambiguous_names_stay_unresolved_like_japanese(data):
    # 日本語でも1か所に決まらない語（象潟・遊佐・鳥海山）は英語でも場所を決めない
    for q in ("Kisakata", "Yuza town", "Mt. Chokai"):
        assert site_names(q, data) == site_names({"Kisakata": "象潟", "Yuza town": "遊佐",
                                                  "Mt. Chokai": "鳥海山"}[q], data)


# --- 監査の5件（英語） ------------------------------------------------------------


def test_s044_solo_early_morning_shishigahana(data):
    assert "GATE-SOLO-5" in ids(S044, data)
    # 場所の無い「一人で早朝に散策」は、春・秋の早朝のクマ
    assert ids("I want to go for a walk alone early in the morning.", data) == ["GATE-BEAR-4"]


def test_e02_kuwanokidai_no_signal(data):
    got = ids(E02, data)
    assert got[0] == "GATE-FAC-4" and "GATE-BEAR-2" in got
    assert ids("Is there cell signal at Kuwanokidai Wetland?", data)[0] == "GATE-FAC-4"


def test_d06_paddle_with_kids(data):
    assert ids(D06, data) == ["GATE-AGE-2"]
    assert ids("We want to try SUP with our children at Takeshimagata", data) == ["GATE-AGE-2"]


def test_e04_tobishima_winter_day_trip(data):
    got = required_caveats(E04, "", OCT, data)
    assert got[0].rule_id == "GATE-FERRY-2" and got[0].level == "stop"
    assert "GATE-FERRY-2" in ids(E04, data, now=JAN)
    assert "GATE-FERRY-2" not in ids(E04, data, now=JUL)  # 4〜9月は複数便


def test_e06_shishigahana_entry(data):
    assert ids(E06, data) == ["GATE-DAY-5", "GATE-BEAR-2"]
    assert ids(E06, data, answer="Entry is until 2 pm and you must be out by 4 pm.") == ["GATE-BEAR-2"]


def test_solo_climb(data):
    assert ids("I want to climb Mt. Chokai alone and reach the summit at Shinzan.", data)[0] == "GATE-SOLO-1"


# --- 出さない場合 ------------------------------------------------------------------


@pytest.mark.parametrize("q", [
    "What is the history of Shishigahana Wetland?",
    "Why is it called Agariko-daiō?",
    "What does the name Tobishima mean?",
    "What is Chokai marimo?",
    "How much is the guide fee per person?",
    "What are the opening hours of Takeshimagata Canoe Park?",
])
def test_factual_questions_get_none(q, data):
    assert ids(q, data) == []


def test_history_with_plan_to_go_still_gets_caveat():
    assert is_doing_question("I want to learn the history of Shishigahana Wetland before I visit")
    assert not is_doing_question("Tell me the history of Shishigahana Wetland")


def test_already_present_in_english_answer(data):
    assert ids(D06, data, answer="Children in 3rd grade or younger must be accompanied by a parent.") == []
    assert ids(E04, data, answer="In winter there is one sailing a day, so you only get about 3 hours on the island. "
                                 "Sailings may be cancelled due to weather.") == []
    assert ids(E04, data, answer="We recommend staying overnight on the island.") == ["GATE-FERRY-1"]
    ans = "There is no cell reception in the mountains. Check Kumadas and carry a bear bell."
    assert ids(E02, data, answer=ans) == []
    # 入山14時と単独の自粛がもうあれば、次の段の早朝のクマ
    assert ids(S044, data, answer="Entry closes at 14:00. Please do not enter alone.") == ["GATE-BEAR-4"]


def test_signal_mention_alone_is_not_enough():
    # 「電波」の語と、離れたところの no だけでは圏外の注意が入っているとはみなさない
    assert not is_present("GATE-FAC-4", "Mobile signal details: see the visitor center. No parking fee.")
    assert is_present("GATE-FAC-4", "Your phone may not get a signal there.")
    assert is_present("GATE-FAC-4", "Cell signal is unreliable on the trail.")


def test_winter_no_bear(data):
    for q in (E06, E02, S044, "I want to visit Maruike-sama"):
        assert not [r for r in ids(q, data, now=JAN) if r.startswith("GATE-BEAR")], q


# --- 英語の文 ------------------------------------------------------------------------

_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"]


def test_every_emittable_rule_has_an_english_lead(data):
    assert {rid for rid, _ in CATALOG} <= set(EN_LEADS)


@pytest.mark.parametrize("rid", sorted(EN_LEADS))
def test_english_lead_keeps_numbers_and_months(rid, data):
    """規則の文の数（％・倍・時・時間・年生）と月が英語の文にもそのまま出る。"""
    r = data.rules[rid]
    ja = r.what + r.do
    lead = EN_LEADS[rid]
    for n in re.findall(r"(\d+(?:\.\d+)?)(?=％|%|時間|時|年生|倍)", ja):
        assert re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", lead), (rid, n)
    for m in re.findall(r"(\d+)月", ja):
        assert _MONTHS[int(m) - 1] in lead, (rid, m)


@pytest.mark.parametrize("rid", sorted(EN_LEADS))
def test_english_lead_counts_as_present(rid):
    """足した英語の文が、次に同じ答えを見たとき「すでにある」とみなされる（二重に足さない）。"""
    assert is_present(rid, EN_LEADS[rid])


def test_render_english(data):
    out = render_caveats(required_caveats(E06, "", OCT, data), lang=EN)
    lines = out.splitlines()
    assert len(lines) == 2 and all(line.startswith("Caution: ") for line in lines)
    assert lines[0].startswith("Caution: Entry to the Shishigahana Wetland") and "14:00" in lines[0]
    assert "bear bell" in lines[1] and "bear advisory is currently in effect" in lines[1]
    assert lines[1].endswith("(Check: Bear sighting information (Kumadas, Akita Prefecture) https://kumadas.net/)")
    assert "【注意】" not in out and "確認先" not in out
    ferry = render_caveats(required_caveats(E04, "", OCT, data), lang=EN)
    assert "about 3 hours" in ferry and "sakata" in ferry
    # 日本語のターンは今までどおり
    assert render_caveats(required_caveats(E06, "", OCT, data)).startswith("【注意】")


# --- 第2回の監査（fact_audit_r2 3章）の英語版 --------------------------------------------

S061 = "Can I bring my dog to Shishigahana Wetland?"


def test_r2_bring_and_get_to_are_doing_words(data):
    """S061（犬を連れて行けるか）は日本語の S001 と同じく、入山14時とクマの注意。"""
    assert ids(S061, data) == ["GATE-DAY-5", "GATE-BEAR-2"]
    assert ids("獅子ヶ鼻湿原に犬を連れて入れますか", data) == ids(S061, data)
    assert is_doing_question("How do I get to Mototaki Falls?")
    assert is_doing_question("What is the access to Shishigahana Wetland from Kisakata Station?")


@pytest.mark.parametrize("q", [
    "Can I visit Shishigahana Wetland in December?",
    "Can I go to Shishigahana Wetland in winter?",
])
def test_r2_month_from_the_english_question(q, data):
    got = required_caveats(q, "", OCT, data)
    assert not [c for c in got if c.rule_id.startswith("GATE-BEAR") or c.note]


@pytest.mark.parametrize("q", [
    "What is the phone number of the Shishigahana management office? I want to call them.",
    "How much does a guide cost and what is the capacity?",
    "Why are there migratory birds on Tobishima?",
])
def test_r2_english_admin_and_non_doing_questions(q, data):
    assert ids(q, data) == []


def test_r2_english_helmet_recommended_is_not_enough(data):
    q = "I want to hire a guide to climb to the summit of Mt. Chokai."
    base = "There is no cell signal in the mountains. Check Kumadas and carry a bear bell. "
    assert "GATE-VOL-1" in ids(q, data, answer=base + "A helmet is recommended near the summit.")
    assert "GATE-VOL-1" not in ids(q, data, answer=base + "Helmets are required around the summit and Shinzan.")
