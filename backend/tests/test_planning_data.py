"""T6 データの検査（docs/21 §9.1）と起動時の検査（§4.1）。"""
from __future__ import annotations

import itertools
import json
import math
import re
import shutil

import pytest

from app.catalog.activity_store import DataIntegrityError, get_planning_data, load_planning_data
from app.core.settings import get_settings


def _km(a, b) -> float:
    r = 6371.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def test_every_referenced_rule_has_text():
    d = get_planning_data()
    for a in d.activities.values():
        for rid in a.rule_ids:
            r = d.rules[rid]
            assert r.what and r.do, (a.id, rid)
            assert r.level in ("stop", "caution", "check")


def test_every_site_has_point_area_zone_and_municipality():
    d = get_planning_data()
    for a in d.activities.values():
        for sid in a.site_ids:
            s = d.sites[sid]
            assert -90 < s.lat < 90 and -180 < s.lon < 180
            assert s.area in d.areas
            assert s.zone in ("summit", "mountain", "foothill", "coast", "island", "town")
            assert s.municipality and s.prefecture in ("秋田県", "山形県")


def test_sites_in_an_area_are_within_20km():
    """同じ地域の2点は直線20km以内（§2.3［仮説］）。"""
    d = get_planning_data()
    for area in d.areas:
        sites = [s for s in d.sites.values() if s.area == area]
        for a, b in itertools.combinations(sites, 2):
            assert _km(a, b) <= 20.0, (area, a.id, b.id, round(_km(a, b), 1))


def test_every_activity_has_interest_tags_and_only_one_lacks_a_site():
    d = get_planning_data()
    assert len(d.activities) + len(d.skipped) == 76
    assert d.skipped == ("ACT-0503",)  # にかほ DE スノートレッキング（場所が無い）
    for a in d.activities.values():
        assert a.primary_tag in d.tag_labels


def test_rule_links_resolve():
    d = get_planning_data()
    for r in d.rules.values():
        if r.check_link_id:
            assert d.links[r.check_link_id]["url"].startswith("http")
        for lid in (r.params.get("check_link_ids_by_pref") or {}).values():
            assert lid in d.links


def _copy_data(tmp_path):
    src = get_settings().knowledge_data_dir
    dst = tmp_path / "data"
    shutil.copytree(src, dst)
    return dst


def test_startup_check_fails_on_missing_rule_text(tmp_path):
    dst = _copy_data(tmp_path)
    p = dst / "gate_rules.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    for r in data["rules"]:
        if r["id"] == "GATE-BEAR-2":
            r["text"]["what"] = ""
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="GATE-BEAR-2"):
        load_planning_data(dst)


def test_startup_check_fails_on_missing_site_point(tmp_path):
    dst = _copy_data(tmp_path)
    p = dst / "site_geo.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data["sites"] = [s for s in data["sites"] if s["id"] != "SITE-0004"]
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="SITE-0004"):
        load_planning_data(dst)


# --- データの整合（2026-10-12 のデータ整備：facilities の status・クマの随時情報・航路・関心タグ・定型文） ---


def _raw(name):
    return json.loads((get_settings().knowledge_data_dir / name).read_text(encoding="utf-8"))


def test_facility_status_is_tracked_and_points_at_real_activities():
    """休止中の施設は status（TrackedValue）と、成り立たなくなる体験の一覧を持つ（GATE-FAC-1）。"""
    d = get_planning_data()
    acts = {a["id"] for a in _raw("activities_seed.json")["activities"]}
    with_status = [f for f in d.facilities if "status" in f]
    assert len(with_status) >= 5
    for f in with_status:
        st = f["status"]
        assert st["value"] in ("operating", "suspended", "closed"), f["id"]
        assert st["sources"] and st["verified_at"], f["id"]
        assert f["site_id"] in d.sites, f["id"]
        for aid in f.get("affects_activity_ids", []):
            assert aid in acts, (f["id"], aid)


def test_only_real_bear_warnings_have_type_bear_warning():
    """GATE-BEAR-3（出没警報）が見る type は、県の「出没警報」だけに付ける（強化期間・注意報は別の type）。"""
    for n in _raw("notices.json")["notices"]:
        if n["type"] == "bear_warning":
            assert "出没警報" in n["title"], n["id"]
        if "強化期間" in n["title"] or "注意報" in n["title"]:
            assert n["type"] != "bear_warning", n["id"]


def test_service_seasons_are_ordered_and_operating_services_have_a_season():
    d = get_planning_data()
    for s in d.services:
        for x in s.get("season") or []:
            assert x["start"] <= x["end"], (s["id"], x)
        if s.get("status") == "operating" and not s.get("year_round"):
            assert s.get("season"), s["id"]
    ferry = next(s for s in d.services if s["mode"] == "ferry")
    assert ferry["status"] == "operating"
    # 9月1日〜29日は公式に確認できないため期間に入れない（代船は8/31まで、定期船は9/30から）
    assert not any(x["start"] <= "2026-09-15" <= x["end"] for x in ferry["season"])
    assert any(x["start"] <= "2026-12-15" <= x["end"] for x in ferry["season"])


def test_interest_tags_are_two_at_most_and_justified():
    d = get_planning_data()
    raw = _raw("interest_tags.json")["activities"]
    for aid, t in raw.items():
        assert t["primary"] in d.tag_labels, aid
        if t.get("secondary"):
            assert t["secondary"] in d.tag_labels and t["secondary"] != t["primary"], aid
        assert t.get("why"), aid
    # 乗馬・ポニーは食の体験ではない（牧場は副タグで残す）
    for aid in ("ACT-0702", "ACT-0703"):
        assert raw[aid]["primary"] != "food" and raw[aid]["secondary"] == "food"


def test_rule_texts_do_not_lead_with_a_fixed_date_or_name_one_site_for_pets():
    """定型文は時期を問わず読める（「8月15日は…」のような書き出しにしない）。ペット禁止の文は場所を名指ししない。"""
    import re

    d = get_planning_data()
    for r in d.rules.values():
        for k in (r.what, r.do, r.why):
            assert not re.match(r"^\d{1,2}月\d{1,2}日は", k), (r.id, k)
    assert "獅子ヶ鼻" not in d.rules["GATE-MOBILITY-3"].what


def test_gate_fac_1_blocks_only_listed_activities():
    """休止中の施設は、その施設を使う体験（affects_activity_ids）だけを外す。同じ場所の他の体験は残す。"""
    from datetime import date

    from planning_fakes import NOW, fair, state

    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.gates import evaluate, facility_closed
    from app.usecases.planning.core.plan_context import PlanContext

    data = get_planning_data()
    closed = {a for f in data.facilities if facility_closed(f) for a in (f.get("affects_activity_ids") or [])}
    assert "ACT-1013" in closed
    d = date(2026, 10, 18)
    ctx = PlanContext.build(data, state(d), NOW, fair(d))
    for aid, act in data.activities.items():
        if aid in closed:
            continue
        ev = evaluate(act, ctx, rain_mode=False)
        assert ev.block is None or ev.block.rule.id != "GATE-FAC-1", aid


# ペット・車椅子の値は根拠つきでだけ埋める（docs/21 §4.3 MOBILITY、12編 2.13・3.8、11編 CONS-08）
# ACT-1001・ACT-1002 の prohibited は出典が無いまま当初から入っている値（2026-10-12 時点で施設公式・条例に記載を確認できず）
_PETS_UNSOURCED: set[str] = set()  # 2026-10-12: 出典の無い prohibited（ACT-1001・1002）は unknown に戻した


def _cites(a, field):
    return [s for s in a["sources"] if field in s.get("applies_to_fields", [])]


def test_pets_and_wheelchair_values_come_from_sources():
    """「同伴可」「車椅子で回れる」は出典があるときだけ。禁止も出典か注記を持つ。"""
    for a in _raw("activities_seed.json")["activities"]:
        pets = a["pets"]
        if pets in ("allowed", "leashed_only"):
            assert _cites(a, "pets"), a["id"]
        if pets == "prohibited" and a["id"] not in _PETS_UNSOURCED:
            assert _cites(a, "pets"), a["id"]
        acc = a["accessibility"]
        if acc.get("wheelchair") in ("accessible", "partial"):
            assert acc.get("note"), a["id"]
        if acc.get("assistance_dog") == "allowed":
            assert _cites(a, "accessibility") or _cites(a, "pets") or acc.get("note"), a["id"]
        # 2026-10-12 以降に足したペット・バリアフリー専用の出典は原文の引用を持つ
        for s in _cites(a, "pets") + _cites(a, "accessibility"):
            if s["retrieved_at"] >= "2026-10-12" and set(s["applies_to_fields"]) <= {"pets", "accessibility"}:
                assert s.get("quote"), (a["id"], s["url"])


def test_pets_and_wheelchair_spot_values():
    """出典で確かめた値（2026-10-12）。"""
    acts = {a["id"]: a for a in _raw("activities_seed.json")["activities"]}
    # 猛禽類保護センター：ペット入館不可・補助犬のみ可
    assert acts["ACT-0903"]["pets"] == "prohibited"
    assert acts["ACT-0903"]["accessibility"]["assistance_dog"] == "allowed"
    # 湧水めぐりは中島台の出つぼを含む：ペット禁止・段差のある木道
    assert acts["ACT-0907"]["pets"] == "prohibited"
    assert acts["ACT-0907"]["accessibility"]["wheelchair"] == "not_accessible"
    # 中島台（獅子ヶ鼻湿原）の体験はすべてペット禁止
    for aid, a in acts.items():
        if "SITE-0004" in a["site_ids"]:
            assert a["pets"] == "prohibited", aid
    # 象潟海水浴場は「遊泳区域内の入水は禁止・区域外は可」：同伴可とも禁止とも言い切らない
    assert acts["ACT-0307"]["pets"] == "unknown"
    assert _cites(acts["ACT-0307"], "pets")


def test_pets_plan_uses_only_confirmed_activities():
    """ペット同伴のプランには allowed／leashed_only の体験だけが入る。"""
    from datetime import date

    from planning_fakes import NOW, fair, state

    from app.usecases.planning.run import engine

    data = get_planning_data()
    for d in (date(2026, 10, 17), date(2027, 1, 16), date(2027, 7, 17)):
        p = engine.plan(state(d, pets=True), NOW, fair(d))
        for s in p.slots:
            if s.kind == "activity":
                assert data.activities[s.activity_id].raw.get("pets") in ("allowed", "leashed_only"), (d, s.activity_id)


# --- 検証ツール（chokai_knowledge/tools/validate_data.py）を同じテストで回す ---


def _validator():
    pytest.importorskip("jsonschema")
    import importlib.util

    path = get_settings().knowledge_data_dir.parent / "tools" / "validate_data.py"
    spec = importlib.util.spec_from_file_location("validate_data", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_validate_data_tool_passes(monkeypatch, capsys):
    """スキーマ（マスタ5種＋体験）・ID の重複・参照・出典ID がすべて通る（make validate と同じ）。"""
    mod = _validator()
    monkeypatch.setattr("sys.argv", ["validate_data.py", "--today", "2026-10-12"])
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "activities=76" in out


def test_validate_data_tool_catches_schema_and_reference_errors(tmp_path, monkeypatch, capsys):
    mod = _validator()
    dst = _copy_data(tmp_path)
    p = dst / "activities_seed.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    a = next(x for x in data["activities"] if x["id"] == "ACT-0307")
    a["open_windows"][0]["basis"] = "guessed"  # スキーマ違反
    a["gating_rule_ids"].append("GATE-NOPE-1")  # 参照切れ
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mod, "DATA", dst)
    monkeypatch.setattr("sys.argv", ["validate_data.py", "--today", "2026-10-12"])
    assert mod.main() == 1
    out = capsys.readouterr().out
    assert "ACT-0307" in out and "guessed" in out
    assert "GATE-NOPE-1" in out


# --- 海水浴場の期間（2026-10-12 に公式で再確認） ---


def test_beach_swimming_windows_match_official_pages():
    """象潟は遊泳期間 7/18〜8/16（8/16 で終了＝実績）。7/1〜8/31 はキャンプ場の期間で遊泳ではない。"""
    acts = {a["id"]: a for a in _raw("activities_seed.json")["activities"]}
    expect = {"ACT-0306": ("2026-07-17", "2026-08-16"), "ACT-0307": ("2026-07-18", "2026-08-16"),
              "ACT-0308": ("2026-07-18", "2026-08-16")}
    for aid, (s, e) in expect.items():
        (w,) = acts[aid]["open_windows"]
        assert (w["start"], w["end"]) == (s, e), aid
        assert _cites(acts[aid], "open_windows"), aid
    k = acts["ACT-0307"]
    assert k["open_windows"][0]["basis"] == "actual"
    assert "2026-07-26" in k["open_windows"][0]["exceptions"]
    assert "別物" in k["notes"]  # キャンプ場の期間を遊泳期間として読ませない


def test_kisakata_beach_is_out_after_the_season_ended():
    from datetime import date

    from app.usecases.planning.core.gates import season_check

    a = get_planning_data().activities["ACT-0307"]
    assert season_check(a, date(2026, 8, 16))[0] == "ok"
    assert season_check(a, date(2026, 8, 20))[0] == "out"  # キャンプ場は開いていても泳げない
    assert season_check(a, date(2026, 7, 26))[0] == "out"  # トライアスロンで終日遊泳不可


# --- データの鮮度（起動時の警告と /health の data） ---


def test_data_freshness_lists_expired_and_expiring_items():
    from datetime import date

    from app.catalog.activity_store import data_freshness

    d = get_planning_data()
    f = data_freshness(d, date(2026, 10, 12))
    assert f.checked_at == "2026-10-12"
    expired, soon = set(f.ids("expired")), set(f.ids("expiring_soon"))
    # 年の期間しか持たない体験で、期間が終わったもの（翌年の日程が未登録）
    assert {"ACT-0307", "ACT-1101", "ACT-0204"} <= expired
    # 例年の期間（year:null）を持つ体験は、年の期間が終わっても切れない
    assert "ACT-0605" not in expired | soon and "ACT-1008" not in expired | soon
    # 60日以内に年の期間が終わる（鉾立ビジターセンター 10/31、滝の小屋 10/12 当日）
    assert {"ACT-0904", "ACT-1004", "ACT-1005", "ACT-1006"} <= soon
    assert not expired & soon
    # 有効期限 2027-03-31 は 60日以内に入った日から「間もなく」、過ぎたら「切れた」
    f2 = data_freshness(d, date(2027, 2, 1))
    assert "ACT-0605" in f2.ids("expiring_soon")
    assert "ACT-0904" in f2.ids("expired")  # 年の期間（〜10/31）が先に切れている
    f3 = data_freshness(d, date(2027, 4, 1))
    assert {"ACT-0605", "ACT-0904"} <= set(f3.ids("expired"))
    assert not set(f3.ids("expired")) & set(f3.ids("expiring_soon"))
    reasons = {(i.id, i.kind) for i in f3.expired}
    assert ("ACT-0605", "valid_until") in reasons


def test_data_freshness_is_logged_at_startup(caplog):
    import logging
    from datetime import date

    from app.catalog.activity_store import log_data_freshness

    with caplog.at_level(logging.WARNING, logger="app.catalog.activity_store"):
        log_data_freshness(get_planning_data(), date(2026, 10, 12))
    text = caplog.text
    assert "切れている" in text and "60日以内に切れる" in text
    assert "ACT-0904" in text and "年の期間の終わり 2026-10-31" in text


# --- 判定規則と確認先の英訳（計画6 Task 1。設計書 field-experiment-design §7.1／Review Focus 2） ---


def _outside_parens(t: str) -> str:
    """括弧の中（固有名詞に添えた日本語）を除いた文。英訳の日本語は括弧の中だけに置く。"""
    while True:
        t2 = re.sub(r"\([^()]*\)", "", t)
        if t2 == t:
            return t
        t = t2


def test_every_rule_has_text_en_right_after_text():
    """103件すべてに text_en（what・do・why）。what・do は空でない。why は原文に理由がある規則だけ
    （原文の why が空の規則に理由を足すと意味が変わるため、英訳も空にする）。"""
    rules = _raw("gate_rules.json")["rules"]
    assert len(rules) == 103
    for r in rules:
        en = r.get("text_en")
        assert isinstance(en, dict) and set(en) == {"what", "do", "why"}, r["id"]
        assert all(isinstance(en[k], str) for k in en), r["id"]
        assert en["what"].strip() and en["do"].strip(), r["id"]
        assert bool(en["why"].strip()) == bool(r["text"]["why"].strip()), r["id"]
        assert not re.search(r"[ぁ-ゖァ-ヺ一-龯]", _outside_parens(en["what"] + en["do"] + en["why"])), r["id"]
        keys = list(r)
        assert keys[keys.index("text") + 1] == "text_en", r["id"]


def test_every_check_link_has_label_en():
    links = _raw("check_links.json")["links"]
    assert len(links) == 31
    for link in links:
        assert isinstance(link.get("label_en"), str) and link["label_en"].strip(), link["id"]
        assert not re.search(r"[ぁ-ゖァ-ヺ一-龯]", _outside_parens(link["label_en"])), link["id"]
        keys = list(link)
        assert keys[keys.index("label") + 1] == "label_en", link["id"]


def test_loaded_rules_and_links_carry_english():
    d = get_planning_data()
    assert d.rules["GATE-DAY-5"].text_en and "14:00" in d.rules["GATE-DAY-5"].text_en["what"]
    assert all(r.text_en for r in d.rules.values())
    assert all(link.get("label_en") for link in d.links.values())


# 旧 caveats.EN_LEADS（Task 2 で消した）の12件。text_en の what（状況）＋ do（指示）にそのまま入っている
_OLD_EN_LEADS = {
    "GATE-BEAR-1": "This place is inside a bear no-entry area set by Akita Prefecture. "
                   "Cancel this activity, and do not enter even by switching to another course.",
    "GATE-BEAR-2": "April to November is the season when Asian black bears appear in the mountains and satoyama "
                   "(village woodlands). Check recent sightings on Kumadas, carry a bear bell, and move in a group.",
    "GATE-BEAR-4": "In spring and autumn, bear sightings concentrate in the early morning and evening, "
                   "which also overlaps with the wild-vegetable and mushroom seasons. "
                   "Avoid mountain walks in the early morning and evening, or move in a group.",
    "GATE-FERRY-1": "The Tobishima ferry may be cancelled due to weather, and the number of sailings changes by season "
                    "(one sailing per day from October to March). "
                    "Before you go, check the day's information from the Sakata City ferry office.",
    "GATE-FERRY-2": "From October to March the Tobishima ferry runs one sailing per day, and your time on the island "
                    "is about 3 hours. Plan to stay overnight on the island instead of a day trip.",
    "GATE-DAY-5": "Entry to the Shishigahana Wetland (Nakajimadai Recreation Forest) trail is until 14:00 "
                  "and you must be out by 16:00. Do not plan to enter in the afternoon.",
    "GATE-SOLO-1": "In mountain accidents, the rate of death or going missing is 15.3% for solo climbers, "
                   "about 2.8 times that of groups (5.5%). If you are alone, find a companion or arrange a guide.",
    "GATE-SOLO-5": "The Nikaho City Tourism Association asks visitors to refrain from entering Shishigahana Wetland "
                   "alone or in the early morning or late at night. "
                   "Do not enter alone, or in the early morning or late at night.",
    "GATE-FAC-4": "In the mountains, plan on the assumption that your cell phone will have no signal. "
                  "Before you go, share with someone the time by which you will report that you are back down, "
                  "and the steps for calling for help if that time passes.",
    "GATE-SNOW-2": "Right after snowfall, or when the temperature rises sharply, snow-covered slopes are at risk of "
                   "avalanches. At those times, stop any activity on snow-covered slopes.",
    "GATE-AGE-2": "Children in 3rd grade of elementary school or younger need a guardian with them to take part in "
                  "paddle sports. If a child in 3rd grade or younger takes part, a guardian must accompany them.",
    "GATE-VOL-1": "Mt. Chokai is an active volcano. Around the summit and Shinzan, bringing and wearing a helmet is "
                  "required. Bring and wear a helmet, and get a briefing about volcanic gases.",
}


def _norm_en(s: str) -> str:
    return " ".join(s.split())


def test_en_leads_are_the_rules_english_what_and_do():
    """caveats.py の EN_LEADS は Task 2 で消した。12件は text_en の what＋do にそのまま入っている（指示は do だけ）。"""
    from app.usecases import caveats

    rules = {r["id"]: r for r in _raw("gate_rules.json")["rules"]}
    assert not hasattr(caveats, "EN_LEADS")
    assert {rid for rid, _ in caveats.CATALOG} == set(_OLD_EN_LEADS)
    for rid, lead in _OLD_EN_LEADS.items():
        en = rules[rid]["text_en"]
        assert _norm_en(lead) in _norm_en(en["what"] + " " + en["do"]), rid
        assert en["do"] not in en["what"], rid


def test_english_keeps_every_number_of_the_rule():
    """原文の数（14時・16時・2,236m・7,700円…）が英訳のどこかに、認めた書き方で全部ある。"""
    from app.catalog.activity_store import text_en_errors

    for r in _raw("gate_rules.json")["rules"]:
        assert text_en_errors(r) == [], r["id"]


@pytest.mark.parametrize("ja, en, ok", [
    ("入山14時まで", "Entry is until 14:00", True),
    ("入山14時まで", "Entry is until 2 pm", True),
    ("入山14時まで", "Entry is until 2:00 p.m.", True),
    ("入山14時まで", "Entry is until 4 pm", False),
    ("4時25分ごろ", "around 4:25", True),
    ("11〜12月", "November to December", True),
    ("11〜12月", "Nov to Dec", True),
    ("11〜12月", "October to December", False),
    ("2,236m", "2,236 m", True),
    ("2,236m", "2236 m", True),
    ("2,236m", "2,263 m", False),
    ("7,700円", "¥7,700", True),
    ("100万円以下の罰金", "a fine of up to 1 million yen", True),
    ("100万円以下の罰金", "a fine of up to ¥1,000,000", True),
    ("100万円以下の罰金", "a fine of up to 100 yen", False),
    ("8割", "80%", True),
    ("1人での登山", "climbing alone", True),
    ("1日1航海", "one sailing per day", True),
    ("3週間", "three weeks", True),
    ("3週間", "two weeks", False),
    ("17:00〜翌8:00", "from 5 pm to 8:00 the next morning", True),
    ("17:00〜翌8:00", "from 17:00 to 8 am the next morning", True),
    ("17:00〜翌8:00", "from 16:00 to 8:00", False),
    ("5合目", "the 5th station", True),
    ("三人で", "with three people", True),
    ("三人で", "with two people", False),
    ("装備不十分", "insufficient gear", True),  # 十分は数ではない
    ("15.3％", "15.3%", True),
    ("15.3％", "15%", False),
    # 最終レビュー M1：時の am・pm と、分の単位を取り違えない
    ("9時に出発", "start at 9 am", True),
    ("9時に出発", "start at 9 a.m.", True),
    ("9時に出発", "start at 9:00", True),
    ("9時に出発", "start at 09:00", True),
    ("9時に出発", "start at 9 pm", False),
    ("9時に出発", "start at 9:00 pm", False),
    ("9時に出発", "start at 9:30", False),
    ("午後2時から", "from 2 pm", True),
    ("午後2時から", "from 2 am", False),
    ("入山14時まで", "Entry is until 2:30 pm", False),
    ("入山14時まで", "Entry is until 14 km", False),
    ("入山14時まで", "Entry is until 14:30", False),
    ("12時まで", "until noon", True),
    ("12時まで", "until 12 pm", True),
    ("12時まで", "until 12 am", False),
    ("0時まで", "until midnight", True),
    ("24時まで", "until 24:00", True),
    ("24時まで", "until 12 am", True),
    ("4時25分ごろ", "around 4:25 am", True),
    ("4時25分ごろ", "around 4:25 pm", False),
    ("4時25分ごろ", "around 4 am, 25 minutes", False),
    ("9時半に", "at 9:30", True),
    ("9時半に", "at 9 am", False),
    ("30分前", "30 minutes before", True),
    ("30分前", "30 min before", True),
    ("30分前", "a 30-minute walk", True),
    ("30分前", "30 hours before", False),
    ("30分前", "30 days before", False),
])
def test_number_check_normalises_units(ja, en, ok):
    from app.catalog.activity_store import en_number_gaps

    gaps = en_number_gaps({"what": ja, "do": "", "why": ""}, {"what": en, "do": "", "why": ""})
    assert (gaps == []) is ok, gaps


def _doctor_day5(dst):
    p = dst / "gate_rules.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    r = next(x for x in data["rules"] if x["id"] == "GATE-DAY-5")
    r["text_en"]["what"] = r["text_en"]["what"].replace("14:00", "the afternoon")
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_startup_check_fails_when_english_drops_a_number(tmp_path):
    dst = _copy_data(tmp_path)
    _doctor_day5(dst)
    with pytest.raises(DataIntegrityError, match=r"GATE-DAY-5.*14"):
        load_planning_data(dst)


def test_startup_check_fails_on_empty_english_text(tmp_path):
    dst = _copy_data(tmp_path)
    p = dst / "gate_rules.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    next(x for x in data["rules"] if x["id"] == "GATE-BEAR-2")["text_en"]["do"] = " "
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="GATE-BEAR-2"):
        load_planning_data(dst)


def test_startup_check_skips_rules_without_english(tmp_path):
    """text_en の無い規則は検査しない（日本語のまま出す。Task 2）。"""
    dst = _copy_data(tmp_path)
    p = dst / "gate_rules.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    del next(x for x in data["rules"] if x["id"] == "GATE-DAY-5")["text_en"]
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert load_planning_data(dst).rules["GATE-DAY-5"].text_en is None


def test_validate_data_tool_catches_a_dropped_number(tmp_path, monkeypatch, capsys):
    mod = _validator()
    dst = _copy_data(tmp_path)
    _doctor_day5(dst)
    monkeypatch.setattr(mod, "DATA", dst)
    monkeypatch.setattr("sys.argv", ["validate_data.py", "--today", "2026-10-12"])
    assert mod.main() == 1
    out = capsys.readouterr().out
    assert "GATE-DAY-5" in out and "14" in out


# --- 関心タグの英語名（計画6 Task 5。オンボーディングのチップを英語で出す） ---


def test_interest_tags_have_english_labels_matching_the_dictionary():
    """label_en は全タグに非空で、文の中で使う辞書の tag.<id>（小文字始まり）と同じ語。"""
    from app.usecases.i18n import t

    for tag in _raw("interest_tags.json")["tags"]:
        en = tag.get("label_en", "")
        assert en.strip(), tag["id"]
        assert en[0].lower() + en[1:] == t(f"tag.{tag['id']}", "en"), tag["id"]


def _drop_tag_label_en(dst, tag_id="snow"):
    p = dst / "interest_tags.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    next(x for x in data["tags"] if x["id"] == tag_id)["label_en"] = " "
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_startup_check_fails_on_empty_tag_label_en(tmp_path):
    dst = _copy_data(tmp_path)
    _drop_tag_label_en(dst)
    with pytest.raises(DataIntegrityError, match=r"interest_tags snow: label_en"):
        load_planning_data(dst)


def test_validate_data_tool_catches_empty_tag_label_en(tmp_path, monkeypatch, capsys):
    mod = _validator()
    dst = _copy_data(tmp_path)
    _drop_tag_label_en(dst)
    monkeypatch.setattr(mod, "DATA", dst)
    monkeypatch.setattr("sys.argv", ["validate_data.py", "--today", "2026-10-12"])
    assert mod.main() == 1
    assert "interest_tags snow: label_en" in capsys.readouterr().out
