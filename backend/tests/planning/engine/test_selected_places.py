"""Selected places share coordinates with the existing origin/travel flow."""

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.geo.places import search_places
from app.usecases.planning.core.origin import resolve_place, stated_origin
from app.usecases.planning.core.travel import origin_minutes
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day


@pytest.mark.parametrize(
    "query,label",
    [
        ("本荘キャンパス", "秋田県立大学 本荘キャンパス"),
        ("カダーレ", "文化交流館カダーレ"),
        ("かだーれ", "文化交流館カダーレ"),
        ("にかほ市役所", "にかほ市役所"),
        ("由利本荘市役所", "由利本荘市役所"),
    ],
)
def test_named_places(query, label):
    found = search_places(query)
    assert found and any(label in row["label"] for row in found)
    expected_first = label  # 別名カダーレの先頭一致は駐車場（表示名の先頭一致）より施設本体を上に
    assert found[0]["label"] == expected_first
    assert found[0]["lat"] and found[0]["lon"]


def test_short_and_exact_label_priority():
    assert search_places("か") == []
    assert search_places("象潟")[0]["label"] == "象潟"


def test_chat_and_selected_osm_id_travel():
    data = get_planning_data()
    origin = stated_origin("秋田県立大学本荘キャンパスから", data)
    assert origin.kind == "place" and origin.ref.startswith("osm:")
    match = search_places("本荘キャンパス")[0]
    assert (origin.lat, origin.lon) == (match["lat"], match["lon"])
    selected = resolve_place(origin.ref, data)
    assert (selected.lat, selected.lon) == (origin.lat, origin.lon)
    minutes, estimated = origin_minutes(data, selected, next(iter(data.sites)))
    assert minutes > 0


@pytest.mark.parametrize("query", ["はらいがわ", "ﾊﾗｲｶﾞﾜ", "ＨＡＲＡＩＧＡＷＡ"])
def test_readings_and_width(query):
    assert search_places(query)[0]["id"] == "ORG-0014"


def test_alias_label_survives_id_selection():
    data = get_planning_data()
    found = search_places("にかほ市役所")[0]
    assert resolve_place(found["id"], data).label == "にかほ市役所"


def test_nearby_names_are_deduplicated(monkeypatch):
    from types import SimpleNamespace

    from app.usecases.geo import places

    rows = [
        dict(
            name="試験施設", name_kana="", name_en="", kind="amenity=community_centre", lat=39.0, lon=140.0, osm="way/1"
        ),
        dict(
            name="試験施設",
            name_kana="",
            name_en="",
            kind="amenity=community_centre",
            lat=39.001,
            lon=140.0,
            osm="node/2",
        ),
        dict(
            name="試験施設",
            name_kana="",
            name_en="",
            kind="amenity=community_centre",
            lat=39.01,
            lon=140.0,
            osm="node/3",
        ),
    ]
    monkeypatch.setattr(places, "_osm", lambda _: (rows, []))
    assert len(search_places("試験施設", data=SimpleNamespace(origins=[]))) == 2


@pytest.mark.asyncio
async def test_chat_origin_is_saved_in_plan_state():
    from datetime import datetime

    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload, Question
    from app.usecases.planning.core.dates import JST
    from tests.support.planning_fakes import fair, state

    now = datetime(2026, 11, 3, 8, tzinfo=JST)
    st = state(now.date(), party_size=2, has_car=True, start_time=600, end_time=960, effort="normal")
    st.intake = True
    st.asked = ["values", "experience", "stay", "agentq_stop_requested"]
    shown = PlanPayload(status="need_question", plan_state=st, question=Question(key="origin", text="?", options=[]))
    result = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_payload=shown,
            user_text="秋田県立大学本荘キャンパスから",
            now=now,
            weather=fair(now.date()),
            lang="ja",
            intake_questions=True,
        ),
        Settings(question_writer=False, intake_questions=True),
    )
    assert result.plan_state.origin.ref.startswith("osm:")
    assert result.plan_state.origin.label == "秋田県立大学 本荘キャンパス"


@pytest.mark.parametrize(
    "query,origin_id",
    [
        ("にかほ市役所", "ORG-0010"),
        ("羽後本荘", "ORG-0023"),
    ],
)
def test_reported_cross_source_duplicates(query, origin_id, monkeypatch):
    from app.usecases.geo import places

    osm, aliases = places._osm(str(places.get_settings().knowledge_data_dir))
    origin = next(o for o in get_planning_data().origins if o.id == origin_id)
    # The bundled city-hall OSM point is about 10 km away. Model the
    # reported same-place case within the specified 1 km radius.
    rows = [dict(o, lat=origin.lat + 0.006, lon=origin.lon) if o["osm"] == "way/755464752" else o for o in osm]
    monkeypatch.setattr(places, "_osm", lambda _: (rows, aliases))
    found = search_places(query, limit=50)
    assert found[0]["id"] == origin_id
    assert not any(row["id"].startswith("osm:") and query in row["label"] for row in found)


def test_chokaisan_label_precedes_station_alias():
    found = search_places("鳥海山", limit=50)
    assert found[0]["label"] == "鳥海山"
    assert found[0]["kind"] == "natural=volcano"
    assert found[0]["id"].startswith("osm:")
    assert next(i for i, row in enumerate(found) if row["id"] == "ORG-0024") > 0


def test_label_quality_precedes_source_priority(monkeypatch):
    from types import SimpleNamespace

    from app.usecases.geo import places

    origin = SimpleNamespace(
        id="ORG-test", label="別の施設", name_en="", kind="station", lat=39, lon=140, aliases=["試験"]
    )
    rows = [
        dict(name=name, kind="amenity=clinic", lat=39 + i * 0.02, lon=140, osm=f"node/{i}")
        for i, name in enumerate(["新試験場", "試験場", "試験"])
    ]
    monkeypatch.setattr(places, "_osm", lambda _: (rows, []))
    # 別名「試験」の先頭一致は表示名の先頭一致と同格（登録済みの出発地が先）。部分一致の新試験場は最後
    assert [r["label"] for r in search_places("試験", data=SimpleNamespace(origins=[origin]))] == [
        "試験",
        "別の施設",
        "試験場",
        "新試験場",
    ]


def test_deduplication_distance_and_normalization(monkeypatch):
    from types import SimpleNamespace

    from app.usecases.geo import places

    origin = SimpleNamespace(id="ORG-test", label="試験 駅", name_en="", kind="station", lat=39, lon=140, aliases=[])
    rows = [
        dict(name="試験", kind="railway=station", lat=lat, lon=140, osm=f"node/{i}")
        for i, lat in enumerate([39.007, 39.02, 39.024, 39.03])
    ]
    monkeypatch.setattr(places, "_osm", lambda _: (rows, []))
    found = search_places("試験", data=SimpleNamespace(origins=[origin]))
    assert {r["id"] for r in found} == {"ORG-test", "osm:node/1", "osm:node/3"}


def test_city_hall_query_returns_only_curated_origin():
    # OSM の「仁賀保市役所」(way/755464752) は実際の庁舎から約10km離れた点なので
    # 別名から外した。市役所の検索は ORG-0010 だけを返す。
    found = search_places("にかほ市役所")
    assert {row["id"] for row in found} == {"ORG-0010"}


def test_curated_origin_wins_equal_label_quality(monkeypatch):
    from types import SimpleNamespace

    from app.usecases.geo import places

    origin = SimpleNamespace(id="ORG-test", label="試験場", name_en="", kind="station", lat=39, lon=140, aliases=[])
    row = dict(name="試験場", kind="railway=station", lat=40, lon=140, osm="node/1")
    monkeypatch.setattr(places, "_osm", lambda _: ([row], []))
    assert [r["id"] for r in search_places("試験", data=SimpleNamespace(origins=[origin]))] == [
        "ORG-test",
        "osm:node/1",
    ]
