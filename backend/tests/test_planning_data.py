"""T6 データの検査（docs/21 §9.1）と起動時の検査（§4.1）。"""
from __future__ import annotations

import itertools
import json
import math
import shutil

import pytest

from app.core.settings import get_settings
from app.crud.activity_store import DataIntegrityError, get_planning_data, load_planning_data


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
