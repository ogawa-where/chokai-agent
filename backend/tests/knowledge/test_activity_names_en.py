"""英名は表示と別称だけに使い、日本語の正規名と成立判定を保つ。"""

import csv
import json
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.catalog.activity_store import DataIntegrityError, get_planning_data, load_planning_data
from app.core.settings import get_settings
from app.schemas.plan import HistoryEntry, Interest, PlanAction, PlanPayload, Question
from app.usecases.answer_check import check_answer, fact_name_groups, grounding_violations
from app.usecases.geo.route_legs import origin_candidates
from app.usecases.planning.apply.preferences import apply_action
from app.usecases.planning.apply.restore import apply_restore, dismissed_items
from app.usecases.planning.core.origin import resolve_place
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.value_mentions import mask_value_names
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.change_notes import outcome_notes
from app.usecases.planning.write.experience import decide
from app.usecases.planning.write.intake_cards import utterance
from app.usecases.planning.write.plan_summary import summarize_payload
from app.usecases.tools import ToolContext, _finalize
from tests.support.planning_fakes import NOW, fair, rain, state

D = get_planning_data()
DAY = date(2026, 10, 18)
JA = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff66-\uff9d々〆〇]")


def test_all_names_and_review_sources():
    root = get_settings().knowledge_data_dir
    counts = []
    for file, key, field in [
        ("activities_seed.json", "activities", "name"),
        ("site_geo.json", "sites", "name_en"),
        ("route_origins.json", "origins", "name_en"),
    ]:
        rows = json.loads((root / file).read_text())[key]
        counts.append(len(rows))
        for row in rows:
            en = row[field]["en"] if field == "name" else row[field]
            assert en.strip() and not JA.search(en), row["id"]
    assert counts == [76, 59, 25]  # 経路の候補（道の駅・市役所・登山口・駅）
    repo = root.parent.parent
    rows = list(csv.DictReader((repo / "docs/research/activity_names_en.csv").open()))
    assert len(rows) == 141 and len({(r["kind"], r["id"]) for r in rows}) == 141
    for row in rows:
        assert row["status"] in ("official", "composed")
        source, line = row["source"].rsplit(":", 1)
        evidence = (repo / source).read_text().splitlines()[int(line) - 1]
        assert evidence.strip()
        if row["status"] == "official":
            assert row["name_en"] in evidence


@pytest.mark.parametrize("en", [None, "", "Walk 元滝", "ﾓﾄﾀｷ Walk", "Walk 𠮷"])
def test_loader_rejects_missing_or_japanese_activity_name(tmp_path, en):
    root = tmp_path / "data"
    shutil.copytree(get_settings().knowledge_data_dir, root)
    path = root / "activities_seed.json"
    raw = json.loads(path.read_text())
    raw["activities"][0]["name"]["en"] = en
    path.write_text(json.dumps(raw, ensure_ascii=False))
    with pytest.raises(DataIntegrityError, match=r"ACT-0101.*name.en"):
        load_planning_data(root)


@pytest.mark.parametrize("weather", [fair, rain])
@pytest.mark.parametrize("day", [DAY + timedelta(days=30 * i) for i in range(12)])
def test_english_plan_names_and_origin_round_trip(weather, day):
    st = state(day, has_car=True)
    st.origin = resolve_place("ORG-0001", D, "ja")
    en = plan(st, NOW, weather(day), data=D, lang="en")
    ja = plan(st, NOW, weather(day), data=D, lang="ja")
    assert [s.activity_id for s in en.slots] == [s.activity_id for s in ja.slots]
    names = [s.title for s in en.slots] + [s.point.label for s in en.slots if s.point]
    names += [x.title for x in en.excluded] + [a.title for x in en.excluded for a in x.alternatives]
    names += [en.departure.label, en.return_leg.label]
    assert all(name and not JA.search(name) for name in names)
    for slot in en.slots:
        if slot.activity_id:
            assert slot.title == D.activities[slot.activity_id].title_en
            assert slot.title in summarize_payload(en, limit=10000, lang="en")
    assert en.departure.label == D.origins[1].name_en
    assert en.plan_state.origin.label == en.departure.label
    assert st.origin.label == ja.plan_state.origin.label
    assert resolve_place(en.departure.label, D, "en").ref == "ORG-0001"
    assert all(not JA.search(o.label) for o in origin_candidates(lang="en"))


def test_english_experience_chips_and_matching_mask():
    st = state(DAY)
    st.interests = {"water": Interest(mean=2, n=1, status="confirmed")}
    result = decide(st, NOW, None, D, "en", area=None, place_label=None)
    chips = [o for o in result.question.options if o.activity_id]
    assert chips
    for chip in chips:
        title = D.activities[chip.activity_id].title_en
        assert chip.label == title and chip.answer == title + ", please"
        assert not JA.search(chip.label)
        assert not mask_value_names(title, D).strip()


def test_english_remove_restore_and_count_change_notes():
    before = plan(state(DAY), NOW, fair(DAY), data=D, lang="en")
    slot = next(s for s in before.slots if s.activity_id)
    aid = slot.activity_id
    removed = apply_action(
        before.plan_state,
        PlanAction(kind="remove", activity_id=aid),
        today=DAY,
        data=D,
        lang="en",
        current_area=None,
        current_slots={},
    )
    assert D.activities[aid].title_en in removed.change_note
    assert dismissed_items(removed.state, D, "en")[0].title == slot.title
    restored = apply_restore(removed.state, PlanAction(kind="restore", activity_id=aid), today=DAY, data=D, lang="en")
    assert slot.title in restored.change_note
    after = before.model_copy(deep=True)
    after.slots = [s for s in before.slots if s.activity_id != aid]
    note = outcome_notes(before, after, [("count_total", "-1")], {"morning": 0, "afternoon": 0}, D, "en")
    assert slot.title in note and not JA.search(note)


def test_answer_names_share_identity_but_other_activities_still_fail():
    payload = plan(state(DAY), NOW, fair(DAY), data=D)
    aid = next(s.activity_id for s in payload.slots if s.activity_id)
    activity = D.activities[aid]
    assert "name" not in check_answer(activity.title_en, payload, data=D).kinds
    outside = next(
        a for a in D.activities.values() if a.title not in payload.model_dump_json() and a.title_en != activity.title_en
    )
    assert "name" in check_answer(outside.title_en, payload, data=D).kinds
    assert not grounding_violations(
        activity.title_en, sources=activity.title, name_sources=activity.title, name_groups=fact_name_groups(D)
    )
    assert not grounding_violations(
        activity.title, sources=activity.title_en, name_sources=activity.title_en, name_groups=fact_name_groups(D)
    )


def test_search_outputs_attach_names_inside_budget_and_preserve_quotes():
    activity = D.activities["ACT-0106"]
    for lang in ("ja", "en"):
        ctx = ToolContext(plan_turn=PlanTurn(lang=lang))
        raw = {"hits": [{"chunk_text": activity.title}]}
        output = _finalize(raw, "hits", ctx)
        item = json.loads(output)["hits"][0]
        assert item["chunk_text"] == activity.title
        assert ("english_names" in item) == (lang == "en")
        if lang == "en":
            assert item["english_names"][activity.title] == activity.title_en
        assert len(output) <= ctx.settings.tool_result_max_chars


def test_intake_ack_and_duration_use_english_name():
    before = state(DAY)
    st = before.model_copy(deep=True)
    st.focus = "ACT-0106"
    st.history.append(HistoryEntry(seq=1, kind="choose", target=st.focus))
    payload = PlanPayload(
        status="need_question", plan_state=st, question=Question(key="effort", text="Walking?", options=[])
    )
    utterance(payload, before, NOW, None, D, "en")
    answer = payload.question.text
    assert D.activities[st.focus].title_en + " it is." in answer
    assert D.activities[st.focus].title_en + " takes about" in answer
    assert not JA.search(answer)


def test_same_site_does_not_authorize_another_activity():
    walk, snow = D.activities["ACT-0106"], D.activities["ACT-0502"]
    groups = fact_name_groups(D)
    assert ("name", snow.title_en) in grounding_violations(
        snow.title_en, sources=walk.title, name_sources=walk.title, name_groups=groups
    )
