"""ふつうの答えに添える安全上の注意（usecases/caveats.py）。

eval/stage2/fact_audit.md 3章「安全上の注意の抜け」の5件と、出さない場合（歴史の問い・答えにすでにある・冬）。
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.crud.activity_store import get_planning_data
from app.usecases.caveats import MAX_CAVEATS, is_doing_question, render_caveats, required_caveats
from app.usecases.planning.dates import JST

OCT = datetime(2026, 10, 12, 10, 0, tzinfo=JST)
JAN = datetime(2027, 1, 15, 10, 0, tzinfo=JST)
JUL = datetime(2026, 7, 20, 10, 0, tzinfo=JST)

E02 = ("桑ノ木台湿原に行きたいのですが、シャトルバスはいつ運行していて予約はどうすればいいですか。"
       "歩くとどれくらいかかるかと、ガイドをお願いする場合の料金も知りたいです。")
D06 = "竹島潟カヌーパークで二人乗りのカヌーを借りたいのですが、料金はいくらですか。"
E04 = "飛島に日帰りで行ってみたいのですが、船は1日に何便あって運賃はいくらですか。島では何が見られますか。"
E06 = ("獅子ヶ鼻湿原のあがりこ大王を見に行きたいです。どのくらいの大きさの木ですか。入山できる時間の決まりはありますか。"
       "車がないのですが公共交通でも行けますか。")
S044 = "一人で早朝に散策したいのですが"


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


def ids(question: str, data, answer: str = "", now: datetime = OCT) -> list[str]:
    return [c.rule_id for c in required_caveats(question, answer, now, data)]


# --- 監査の5件 -----------------------------------------------------------------


def test_s044_solo_early_morning(data):
    """場所の無い「一人で早朝に散策」: 春・秋の早朝のクマ（早朝の山歩きは避けるか複数で）。"""
    assert ids(S044, data) == ["GATE-BEAR-4"]
    # 場所が獅子ヶ鼻湿原なら、観光協会の早朝深夜・単独入山の自粛（15編 8.1、GATE-SOLO-5）
    got = ids("獅子ヶ鼻湿原を一人で早朝に散策したいのですが", data)
    assert "GATE-SOLO-5" in got
    c = next(c for c in required_caveats("獅子ヶ鼻湿原を一人で早朝に散策したいのですが", "", OCT, data)
             if c.rule_id == "GATE-SOLO-5")
    assert "単独入山の自粛" in c.what


def test_e02_kuwanokidai_no_signal(data):
    got = required_caveats(E02, "", OCT, data)
    assert [c.rule_id for c in got][0] == "GATE-FAC-4"
    assert "圏外" in got[0].what
    assert "GATE-BEAR-2" in [c.rule_id for c in got]


def test_d06_canoe_guardian(data):
    got = required_caveats(D06, "", OCT, data)
    assert [c.rule_id for c in got] == ["GATE-AGE-2"]
    assert "小学3年生以下" in got[0].what and "保護者" in got[0].do


def test_e04_tobishima_daytrip_winter_schedule(data):
    got = required_caveats(E04, "", OCT, data)
    assert got[0].rule_id == "GATE-FERRY-2" and got[0].level == "stop"
    assert "約3時間" in got[0].what
    assert got[0].link_url and "sakata" in got[0].link_url
    # 4〜9月は複数便のため、日帰りの注意は出さない
    assert "GATE-FERRY-2" not in ids(E04, data, now=JUL)


def test_e06_agariko_bear(data):
    got = ids(E06, data)
    assert got == ["GATE-DAY-5", "GATE-BEAR-2"]
    # 入山14時がもう答えにあれば、クマだけ
    ans = "獅子ヶ鼻湿原は入山14時まで、16時までに下山です。"
    assert ids(E06, data, answer=ans) == ["GATE-BEAR-2"]
    bear = next(c for c in required_caveats(E06, ans, OCT, data))
    assert bear.link_url == "https://kumadas.net/"
    assert bear.note and "出没注意報" in bear.note  # notices.json NTC-0013（10月1日〜31日）


# --- 出さない場合 ------------------------------------------------------------------


@pytest.mark.parametrize("q", [
    "あがりこ大王の名前の由来を教えてください",
    "鳥海山大物忌神社の歴史は？",
    "獅子ヶ鼻湿原の鳥海マリモとは何ですか",
    "ガイド料は1人いくらですか",
    "竹嶋潟カヌーパークの営業時間は？",
])
def test_factual_questions_get_none(q, data):
    assert ids(q, data) == []


def test_history_with_plan_to_go_still_gets_caveat(data):
    assert is_doing_question("獅子ヶ鼻湿原の歴史を知ってから行きたい")
    assert not is_doing_question("獅子ヶ鼻湿原の歴史を教えて")


def test_already_present_in_answer(data):
    assert ids(D06, data, answer="小学3年生以下のお子さんは保護者の同伴が必要です。") == []
    assert ids(E04, data, answer="10〜3月は1日1航海で、島での滞在は約3時間です。") == ["GATE-FERRY-1"]
    assert ids(E04, data, answer="10〜3月は1日1航海で、島での滞在は約3時間です。天候で欠航もあります。") == []
    ans = "山中は携帯電話が圏外です。クマダスで出没を確認し、鈴を持ってください。"
    assert ids(E02, data, answer=ans) == []


def test_winter_no_bear(data):
    for q in (E06, E02, S044, "丸池様に行きたい"):
        assert not [r for r in ids(q, data, now=JAN) if r.startswith("GATE-BEAR")], q


# --- 選び方・表示 ------------------------------------------------------------------


def test_priority_and_limit(data):
    got = required_caveats("獅子ヶ鼻湿原に一人で行きたい", "", OCT, data)
    assert len(got) <= MAX_CAVEATS
    assert [c.rule_id for c in got] == ["GATE-DAY-5", "GATE-SOLO-5"]  # stop が先
    # 同じ系統（クマ）は1件だけ
    assert len([c for c in required_caveats(S044, "", OCT, data) if c.rule_id.startswith("GATE-BEAR")]) == 1


def test_solo_climb_and_kids_paddle(data):
    assert ids("一人で鳥海山の山頂に登りたい", data)[0] == "GATE-SOLO-1"
    assert ids("子どもと竹嶋潟でカヌーをしたい", data) == ["GATE-AGE-2"]


def test_text_is_verbatim_rule_text(data):
    for q in (E02, D06, E04, E06, S044):
        for c in required_caveats(q, "", OCT, data):
            r = data.rules[c.rule_id]
            assert (c.what, c.do, c.level) == (r.what, r.do, r.level)


def test_render(data):
    assert render_caveats([]) == ""
    out = render_caveats(required_caveats(E06, "", OCT, data))
    lines = out.splitlines()
    assert len(lines) == 2 and all(line.startswith("【注意】") for line in lines)
    assert "獅子ヶ鼻湿原（中島台レクリエーションの森）は入山14時まで" in lines[0]
    assert lines[1].endswith("（確認先: クマ出没情報（クマダス・秋田県） https://kumadas.net/）")
    # 確認先の無い規則は括弧を付けない
    assert "確認先" not in render_caveats(required_caveats(D06, "", OCT, data))
