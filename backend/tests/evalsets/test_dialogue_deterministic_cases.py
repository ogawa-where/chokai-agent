"""対話試験の JSONL 駆動 L1。外部 LLM/HTTP は使わない"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import date, datetime, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from eval.dialogue.predicates import JST, evaluate, resolve_date

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanPayload, PlanState
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.date_proposals import proposes_date
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support import planning_fakes as fake
from tests.support.chat_fakes import ScriptedChatModel, collect, store


def load_cases():
    """ケース未到着でも seed は収集する。空のファイルも許容"""
    cases = []
    for filename in ("l1_cases.jsonl",) if (ROOT / "eval/dialogue/l1_cases.jsonl").exists() else ("l1_seed.jsonl",):
        path = ROOT / "eval/dialogue" / filename
        if path.exists():
            cases.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return cases


CASES = load_cases()


def build_state(case, today):
    raw = case.get("state", {})
    if isinstance(raw, dict) and any(
        k in raw for k in ("conditions", "interests", "pinned", "dismissed", "prompted_time", "version")
    ):
        st = PlanState.model_validate(raw)
    else:
        day = raw.get("day", raw.get("date", raw.get("visit_date", case.get("date"))))
        day = resolve_date(day, today)
        cond = {
            k: v
            for k, v in raw.items()
            if k not in ("date", "day", "visit_date") and k in type(PlanState().conditions).model_fields
        }
        cond.update(case.get("conditions", {}))
        st = fake.state(date.fromisoformat(day) if day else None, **cond)
    return st


def setup(case):
    today = date.fromisoformat(case.get("today", "2026-10-11"))
    minutes = case.get("now_minutes", 600)
    now = datetime.combine(today, time(minutes // 60, minutes % 60), JST)
    if case.get("now"):
        now = datetime.fromisoformat(case["now"])
        if now.tzinfo is None:
            now = now.replace(tzinfo=JST)
    st = build_state(case, today)
    day = st.conditions.visit_date.value or today
    weather_spec = case.get("weather", "fair")
    weather_name = weather_spec.get("kind", "fair") if isinstance(weather_spec, dict) else weather_spec
    kwargs = {k: v for k, v in weather_spec.items() if k != "kind"} if isinstance(weather_spec, dict) else {}
    weather = getattr(fake, "warning_all" if weather_name == "warning" else weather_name)(day, now=now, **kwargs)
    shown_spec = case.get("shown")
    shown = None
    if shown_spec and shown_spec != "none":
        if isinstance(shown_spec, dict):
            shown = PlanPayload.model_validate(shown_spec)
        else:
            shown = plan(st, now, weather, lang=case.get("lang", "ja"))
            if shown_spec in ("ok", "need_date", "need_time", "day_over"):
                shown = shown.model_copy(update={"status": shown_spec})
    turn = PlanTurn(
        plan_state=st,
        plan_payload=shown,
        user_text=case.get("user_text", case.get("say", "")),
        now=now,
        weather=weather,
        lang=case.get("lang", "ja"),
    )
    return today, now, st, weather, turn


def match(actual, expected):
    """構造の部分照合。配列は明示順、regex は共有述語を使う。"""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and match(actual[k], v) for k, v in expected.items())
    return actual == expected


@pytest.mark.parametrize(
    "case",
    CASES or [pytest.param(None, marks=pytest.mark.skip(reason="L1 ケース未到着"))],
    ids=[c["kind"] + ":" + c["id"] for c in CASES] or ["no-cases"],
)
def test_dialogue_l1(case, store):
    """全失敗に id と仕様上の why を添える"""
    try:
        _run_case(case, store)
    except Exception as exc:  # noqa: BLE001 - 失敗に case の id と why を添えて pytest.fail にする
        pytest.fail(f"{case['id']} — {case.get('why', '(why 未指定)')}\n{type(exc).__name__}: {exc}", pytrace=True)


def _run_case(case, store):
    today, now, st, weather, turn = setup(case)
    expected = case.get("expect", {})
    kind = case["kind"]
    if kind == "apply_args":
        known = {
            "status",
            "date",
            "start",
            "end",
            "dropped",
            "hints",
            "warnings",
            "question",
            "wants_another",
            "proposes_date",
            "condition",
            "condition_status",
            "chips_include",
            "interest_liked",
            "interest_not_liked",
            "date_chips_between",
            "notes_regex",
        }
        for key in expected:
            assert key in known, f"unknown predicate {key}"
        args = PlanDayArgs.model_validate(case.get("args", {}))
        applied = apply_args(
            args,
            st,
            turn.user_text,
            today,
            get_planning_data(),
            now_minutes=case.get("now_minutes", now.hour * 60 + now.minute),
            lang=turn.lang,
            shown_status=turn.plan_payload.status if turn.plan_payload else None,
            **{k: case[k] for k in ("date_from_text", "time_from_text") if k in case},
        )
        turn.weather = fake.fair(applied.state.conditions.visit_date.value or today, now=now)
        payload = asyncio.run(run_plan_day(args, turn))
        c = applied.state.conditions.model_dump(mode="json")
        actual = {
            "status": payload.status,
            "start": c["start_time"]["value"],
            "end": c["end_time"]["value"],
            "date": c["visit_date"]["value"],
            "dropped": applied.dropped,
            "hints": len(applied.hints),
            "question": turn.question,
            "wants_another": payload.suggest_new_conversation,
            "warnings": len(applied.warnings),
            "condition_status": {key: value["status"] for key, value in c.items()},
            "proposes_date": proposes_date(turn.user_text, today),
            "condition": {key: value["value"] for key, value in c.items()},
        }
        for key, value in expected.items():
            if key == "date":
                value = resolve_date(value, today)
            if key in ("start", "end") and value == "sunset":
                from app.usecases.planning.core.dates import sun_times

                sunset = sun_times(applied.state.conditions.visit_date.value or today).sunset
                ok = actual[key] in (sunset, min(1020, sunset))
            elif key == "dropped":
                ok = (
                    not applied.dropped
                    if not value
                    else all(any(item.startswith(prefix) for item in applied.dropped) for prefix in value)
                )
            elif key == "chips_include":
                ok = all(any(chip.id.startswith(prefix) for chip in applied.chips) for prefix in value)
            elif key in ("interest_liked", "interest_not_liked"):
                interests = applied.state.interests
                ok = all(
                    (tag in interests and interests[tag].mean > 0 and not interests[tag].avoid)
                    == (key == "interest_liked")
                    for tag in value
                )
            elif key == "date_chips_between":
                ok = bool(payload.date_chips) and all(
                    value[0] <= chip.date.isoformat() <= value[1] for chip in payload.date_chips
                )
            elif key == "notes_regex":
                ok = re.search(value, "\n".join(payload.notes)) is not None
            else:
                assert key in actual, f"unknown predicate {key}"
                ok = match(actual[key], value)
            assert ok, f"{key}: actual={actual.get(key, payload.model_dump(mode='json'))!r}, expected={value!r}"
        return
    if kind == "plan":
        known = {
            "status",
            "mode",
            "slots_min",
            "slots_max",
            "activities_min",
            "activities_max",
            "slots_absent",
            "slot_has_tag",
            "no_slot_tag",
            "tag_max",
            "activity_absent",
            "pinned_in",
            "excluded_rule_ids_include",
            "excluded_rule_ids_any",
            "notices_regex",
            "chips_include",
            "chips_exclude",
            "slots",
            "excluded_rule_ids",
            "notices",
        }
        for key in expected:
            assert key in known, f"unknown predicate {key}"
        action = PlanAction.model_validate(case["action"]) if case.get("action") else None
        payload = plan(st, now, weather, action, lang=turn.lang)
        p = payload.model_dump(mode="json")
        notices = p["day_checks"] + [n for s in p["slots"] for n in s["notices"] + s["access_notes"]]
        for key, value in expected.items():
            if key in ("slots_min", "slots_max", "slot_has_tag"):
                record = {
                    "plan": p,
                    "activity_tags": {
                        a.id: [a.primary_tag, a.secondary_tag] for a in get_planning_data().activities.values()
                    },
                }
                verdicts = evaluate({"plan." + key: value}, record, today=today)
                assert all(v["passed"] for v in verdicts), verdicts
                continue
            if key == "notices_regex":
                assert re.search(value, "\n".join(f"{n['rule_id']} {n['what']}" for n in notices)), (
                    f"notices_regex: {value!r}"
                )
                continue
            activities = [s for s in p["slots"] if s.get("activity_id")]
            tags = {a.id: a.primary_tag for a in get_planning_data().activities.values()}
            if key in ("activities_min", "activities_max"):
                ok = len(activities) >= value if key.endswith("min") else len(activities) <= value
            elif key == "slots_absent":
                ok = all(s["slot"] not in value for s in p["slots"])
            elif key == "no_slot_tag":
                ok = all(tags[s["activity_id"]] != value for s in activities)
            elif key == "tag_max":
                ok = all(sum(tags[s["activity_id"]] == tag for s in activities) <= n for tag, n in value.items())
            elif key == "activity_absent":
                ok = all(s["activity_id"] not in value for s in activities)
            elif key == "pinned_in":
                ok = all(
                    any(s["slot"] == slot and s["activity_id"] == aid for s in activities)
                    for slot, aid in value.items()
                )
            elif key == "excluded_rule_ids_any":
                ok = any(e["reason"]["rule_id"] in value for e in p["excluded"])
            elif key in ("chips_include", "chips_exclude"):
                ids = [c["id"] for kind in ("chips", "date_chips", "time_chips") for c in p[kind]]
                ok = all(any(cid.startswith(prefix) for cid in ids) == (key == "chips_include") for prefix in value)
            else:
                ok = None
            if ok is not None:
                assert ok, f"{key}: expected={value!r}, slots={p['slots']!r}"
                continue
            if key == "slots":
                actual = len(p["slots"]) if isinstance(value, int) else p["slots"]
                if isinstance(value, list) and all(isinstance(v, str) for v in value):
                    actual = [s["slot"] for s in p["slots"]]
                if isinstance(value, dict):
                    actual = {slot: [s for s in p["slots"] if s["slot"] == slot] for slot in value}
            elif key in ("excluded_rule_ids", "excluded_rule_ids_include"):
                actual = [e["reason"]["rule_id"] for e in p["excluded"]]
                assert set(value) <= set(actual), f"{key}: {actual!r} does not contain {value!r}"
                continue
            elif key == "notices":
                actual = (
                    [n["rule_id"] for n in notices]
                    if isinstance(value, list) and all(isinstance(v, str) for v in value)
                    else notices
                )
                if isinstance(value, list) and all(isinstance(v, str) for v in value):
                    assert set(value) <= set(actual), f"{key}: {actual!r}"
                    continue
            else:
                assert key in p, f"unknown predicate {key}"
                actual = p[key]
            assert match(actual, value), f"{key}: actual={actual!r}, expected={value!r}"
        return
    if kind != "chat_turn":
        raise ValueError(f"未知の kind: {kind}")
    script = case.get("script", case.get("llm_script"))
    if script is None:
        script = [{"tool_calls": [{"name": "plan_day", "id": "call_p", "args": case.get("args", {})}]}]
    script = [
        (
            {
                "tool_calls": [{"name": step["tool"], "args": step.get("args", {}), "id": step.get("id", f"call_{i}")}],
                **({"preamble": step["preamble"]} if "preamble" in step else {}),
            }
            if "tool" in step
            else {"content": step["text"]}
            if "text" in step
            else step
        )
        for i, step in enumerate(script)
    ]
    events = asyncio.run(
        collect(
            messages=case.get("messages", [{"role": "user", "content": turn.user_text}]),
            llm=ScriptedChatModel(script=script),
            store=store,
            plan_turn=turn,
            plan_state=st,
            plan_payload=turn.plan_payload,
        )
    )
    from eval.dialogue_runner import normalize

    record = normalize(200, events, turn.plan_payload.model_dump(mode="json") if turn.plan_payload else None)
    # done にツール名は無い。開始イベントをすべて記録する
    record["tools"] = started_tools(events)
    predicates = {}
    for key, value in expected.items():
        if key in ("events", "events_order"):
            actual = [e["event"] for e in events]
            if key == "events_order":
                iterator = iter(actual)
                assert all(any(event == wanted for event in iterator) for wanted in value), (
                    f"events_order: {actual!r}, expected={value!r}"
                )
            else:
                assert actual == value, f"events: actual={actual!r}, expected={value!r}"
        elif key == "no_rebuild":
            assert (not any(e["event"] == "plan" for e in events)) == value, "no_rebuild: plan event present"
        elif key == "answer":
            assert record["answer"] == value
        else:
            predicates[key] = value
    verdicts = evaluate(predicates, record, today=today)
    assert all(v["passed"] for v in verdicts), verdicts


def started_tools(events):
    """done に載せるのでなく、同じターンで開始した計画・検索ツールを順に保持する"""
    return [e["data"]["tool"] for e in events if e["event"] == "tool_start"]


def test_plan_and_search_tool_names_are_collected():
    """done に名前がなくても、後続の検索を取り落とさない（pure test）"""
    events = [
        {"event": "tool_start", "data": {"tool": "plan_day"}},
        {"event": "tool_start", "data": {"tool": "search_knowledge"}},
        {"event": "done", "data": {"tool_calls": 2}},
    ]
    assert started_tools(events) == ["plan_day", "search_knowledge"]
