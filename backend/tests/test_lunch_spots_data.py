"""アプリを import せずに、昼食データの契約を検証する"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "chokai_knowledge/data"
DOCUMENT = json.loads((DATA / "lunch_spots.json").read_text())
SPOTS = DOCUMENT["spots"]
SITES = {s["id"] for s in json.loads((DATA / "site_geo.json").read_text())["sites"]}
ACTIVITIES = {a["id"] for a in json.loads((DATA / "activities_seed.json").read_text())["activities"]}
VALUES = set(json.loads((DATA / "experience_tags.json").read_text())["dimensions"])
JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
FIELDS = {
    "id",
    "name",
    "kind",
    "site_id",
    "activity_ids",
    "experience",
    "food",
    "food_status",
    "hours",
    "closed_rule",
    "hours_status",
    "open_windows",
    "value_tags",
    "evidence",
    "sources",
}


def test_document_and_unique_ids():
    assert DOCUMENT["schema_version"] == "1.0.0"
    assert DOCUMENT["generated_at"] == "2026-10-26"
    assert DOCUMENT["_comment"]
    assert SPOTS
    ids = [s["id"] for s in SPOTS]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"LUNCH-\d{4}", id_) for id_ in ids)


@pytest.mark.parametrize("spot", SPOTS, ids=lambda s: s["id"])
def test_schema_and_references(spot):
    assert spot.keys() >= FIELDS
    assert spot["kind"] in {"michinoeki", "visitor_center", "farm", "lodge", "onsen", "food_experience", "restaurant"}
    assert spot["site_id"] in SITES
    assert isinstance(spot["activity_ids"], list)
    assert set(spot["activity_ids"]) <= ACTIVITIES
    assert spot["food_status"] in {"confirmed", "check"}
    assert spot["hours_status"] in {"confirmed", "check", "unconfirmed"}
    for field in ("name", "experience", "food"):
        assert {"ja", "en"} <= spot[field].keys()
        assert all(isinstance(spot[field][lang], str) and spot[field][lang] for lang in ("ja", "en"))
        assert not JAPANESE.search(spot[field]["en"])
    assert isinstance(spot["value_tags"], dict)
    assert set(spot["value_tags"]) <= VALUES
    assert all(type(v) is int and 0 <= v <= 2 for v in spot["value_tags"].values())
    assert spot["sources"]
    for source in spot["sources"]:
        assert {"id", "url"} <= source.keys()
        assert re.fullmatch(r"N\d{2}-\d+", source["id"])
        assert source["url"].startswith(("https://", "http://"))
    if spot["closed_rule"] is not None:
        rule = spot["closed_rule"]
        assert isinstance(rule, dict)
        assert set(rule) <= {
            "weekdays",
            "holiday_shift",
            "closed_ranges",
            "nth_weekdays",
            "extra",
            "open_weekdays_only",
            "unparsed",
        }
        assert all(type(d) is int and 0 <= d <= 6 for d in rule.get("weekdays", []))
    if spot["open_windows"] is not None:
        assert isinstance(spot["open_windows"], list) and spot["open_windows"]
        for window in spot["open_windows"]:
            assert {"start", "end", "basis"} <= window.keys()
            assert window["basis"] in {"typical", "planned", "actual"}


@pytest.mark.parametrize("spot", SPOTS, ids=lambda s: s["id"])
def test_evidence_and_hours(spot):
    assert spot["evidence"]
    supports = set()
    for evidence in spot["evidence"]:
        assert {"file", "quote", "supports"} <= evidence.keys()
        file = Path(evidence["file"])
        assert not file.is_absolute() and ".." not in file.parts
        assert file.parts[0] == "chokai_knowledge"
        assert file.suffix in {".md", ".json"}
        assert evidence["supports"] in {"food", "hours", "closed", "season", "experience", "location"}
        quote = evidence["quote"]
        assert isinstance(quote, str) and 0 < len(quote) <= 200
        assert quote in (ROOT / file).read_text()
        supports.add(evidence["supports"])
    assert {"food", "experience"} <= supports
    if spot["closed_rule"] is not None:
        assert "closed" in supports
    if spot["open_windows"] is not None:
        assert "season" in supports
    if spot["hours"] is None:
        assert spot["hours_status"] in {"check", "unconfirmed"}
    else:
        assert isinstance(spot["hours"], list) and spot["hours"]
        quoted_times = {
            f"{int(h):02}:{m}"
            for e in spot["evidence"]
            if e["supports"] == "hours"
            for h, m in re.findall(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", e["quote"])
        }
        for row in spot["hours"]:
            assert set(row) == {"open", "close", "months"}
            for field in ("open", "close"):
                assert re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", row[field])
                assert row[field] in quoted_times
            assert row["open"] < row["close"]
            if row["months"] is not None:
                assert isinstance(row["months"], list) and row["months"]
                assert all(type(m) is int and 1 <= m <= 12 for m in row["months"])
