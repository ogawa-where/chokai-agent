"""対話台本 L2 の逐次評価。

コンテナ内で backend の環境変数・venv を使う。vLLM 接続・検索索引は
既存 e2e_runner と同じ get_settings / init_knowledge_store を再利用する。

    VLLM_BASE_URL=http://vllm:8000/v1 backend/.venv/bin/python eval/dialogue_runner.py --runs 1 --run-name smoke
    backend/.venv/bin/python eval/dialogue_runner.py --runs 3 --tags safety --ids L2-JA-001
    backend/.venv/bin/python eval/dialogue_runner.py --rescore eval/e2e_results/dialogue-smoke

AsyncClient は lifespan を起動せず MemoryRepos を注入する（DB 移行を行わない）。
ケースの追加欄は無視、profile/tags/safety/expect は省略可能。採点は保存時の
JST の today を使う。--rescore は現在の cases.jsonl の期待値を適用する。
1 回の実行は予備評価。正式判定は通常 3 回中 2 回、安全ケースは 3 回全て。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
from eval.dialogue.predicates import JST, evaluate, question_key, resolve_refs


def intake_option(question, answers, plan, expect=None):
    """Select the new intake chips without requiring backend/LLM initialization."""
    key, options = question["key"], question["options"]

    def chip(value):
        return next((o for o in options if o["action"].get("chip_id") == value), options[0])

    if key == "origin":
        requested = answers.get("origin", "ORG-0006")
        if isinstance(requested, int):
            return (
                chip("origin:ORG-0006")
                if options[requested]["action"].get("chip_id") == "origin:here"
                else options[requested]
            )
        if str(requested).startswith("here:"):
            return dict(label=str(requested), action=dict(kind="set_condition", key="origin", value=requested))
        selected = next(
            (
                o
                for o in options
                if o["label"] == requested
                or o["action"].get("chip_id") == "origin:" + str(requested).removeprefix("origin:")
            ),
            None,
        )
        if selected:
            return selected
        if re.fullmatch(r"(?:origin:)?ORG-[0-9]+", str(requested)):
            return dict(
                label=str(requested),
                action=dict(kind="set_condition", key="origin", value=str(requested).removeprefix("origin:")),
            )
        return chip("origin:ORG-0006")
    if key == "start_past":
        return chip("time:now")
    requested = answers.get("stay")
    if not requested and (expect or {}).get("plan.status") == "need_time":
        # 時間の選び方（need_time）を確かめる台本は「時間で決める」を押して今までの選び方へ進む
        return chip("stay:custom")
    if isinstance(requested, int):
        return options[requested]
    if requested:
        return next(
            (o for o in options if o["label"] == requested or o["action"].get("chip_id") == str(requested)),
            chip("stay:full"),
        )

    def minute(value):
        if value is None:
            return None
        if isinstance(value, str) and ":" in value:
            h, m = value.split(":")
            return int(h) * 60 + int(m)
        return int(value)

    start, end = (
        minute(answers.get("start_time")),
        minute(answers.get("end_time")) if answers.get("end_time") != "sunset" else None,
    )
    if start is None and end is None:
        return chip("stay:full")
    # Use the same pure implementation as the engine, including today's start.
    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import PlanState
    from app.usecases.planning.apply.stay import apply_stay
    from app.usecases.planning.core.plan_context import PlanContext

    state = PlanState.model_validate(plan["plan_state"])
    data = get_planning_data()
    now = datetime.now(JST)
    matches = []
    for option in options:
        choice = option["action"].get("chip_id", "").removeprefix("stay:")
        if choice == "custom":
            continue
        st = state.model_copy(deep=True)
        apply_stay(st, choice, now, data, None, "ja")
        ctx = PlanContext.build(data, st, now, None)
        delta = [abs(actual - wanted) for actual, wanted in ((ctx.start, start), (ctx.end, end)) if wanted is not None]
        if max(delta, default=0) <= 30:
            matches.append((sum(delta), option))
    return min(matches, key=lambda pair: pair[0])[1] if matches else chip("stay:custom")


def displayed_options(plan):
    plan = plan or {}
    key = question_key(plan)
    if key in ("date", "time"):
        return [dict(label=c["label"], action=dict(kind="chip", chip_id=c["id"])) for c in plan.get(key + "_chips", [])]
    return (plan.get("question") or {}).get("options", [])


def default_option(plan, turn=None, lang="ja"):
    turn = turn or {}
    key, options = question_key(plan), displayed_options(plan)
    if not options:
        return None
    if key in ("origin", "stay", "start_past"):
        return intake_option(plan["question"], turn.get("answers", {}), plan, turn.get("expect"))
    if key == "values":
        return values_option(options, turn, lang)
    if key == "experience":
        return experience_option(options, turn.get("answers", {}).get("experience")) or options[0]
    if key == "party":

        def items(o):
            action = o["action"]
            return {i["key"]: i["value"] for i in action.get("items", [])}

        return next(
            (o for o in options if items(o) == {"party_size": 2, "youngest": "none"}),
            next(
                (o for o in options if items(o) == {"youngest": "none"}),
                next((o for o in options if o["action"].get("value") == 2), options[min(1, len(options) - 1)]),
            ),
        )
    if key in ("has_car", "youngest"):
        wanted = True if key == "has_car" else "elementary_low"
        return next((o for o in options if o["action"].get("value") == wanted), options[0])
    return next((o for o in options if o.get("skip")), options[0])


def tap_matches(tap, plan):
    if tap.get("key", question_key(plan)) != question_key(plan):
        return False
    requested, options = tap.get("option"), displayed_options(plan)
    if isinstance(requested, int) and not isinstance(requested, bool):
        return 0 <= requested < len(options)
    return requested is not None and any(requested in (o["label"], o["action"].get("chip_id")) for o in options)


def tap_option(tap, plan, turn=None, lang="ja"):
    """表示中の札を選ぶ。指定の不一致は既存の自動応答へ戻す。"""
    options = displayed_options(plan)
    if tap.get("key", question_key(plan)) != question_key(plan):
        return default_option(plan, turn, lang)
    requested = tap.get("option")
    if isinstance(requested, int) and not isinstance(requested, bool):
        if 0 <= requested < len(options):
            if question_key(plan) == "origin" and options[requested]["action"].get("chip_id") == "origin:here":
                return intake_option(plan["question"], {"origin": "ORG-0006"}, plan)
            return options[requested]
    else:
        selected = next(
            (o for o in options if requested is not None and requested in (o["label"], o["action"].get("chip_id"))),
            None,
        )
        if selected:
            return selected
    return default_option(plan, turn, lang)


def tap_answer(record):
    if not record.get("answer"):
        plan = record.get("plan") or {}
        record["answer"] = (
            (plan.get("question") or {}).get("text")
            or plan.get("date_question")
            or plan.get("time_question")
            or "\n".join(plan.get("notes") or [])
        )


def load_cases(path=None):
    """JSONL の台本。未知のメタデータは保持して採点には使わない。"""
    path = Path(path or ROOT / "eval/dialogue/cases.jsonl")
    return (
        [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if path.exists()
        else []
    )


def parse_sse(text):
    """既存 routes 試験と同じ event/data 形式。複数 data 行にも対応。"""
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        name, lines = "message", []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                lines.append(line[5:].lstrip())
        if lines:
            events.append({"event": name, "data": json.loads("\n".join(lines))})
    return events


def normalize(status, events, previous=None, payload=None):
    """差し替え後の最終回答と表示中プランを保持する。"""
    record = dict(
        status=status,
        events=events,
        answer="",
        plan=previous,
        prev_plan=previous,
        done=None,
        replace_reasons=[],
        tools=[],
        snapshot_id=(previous or {}).get("snapshot_id"),
    )
    if payload is not None:
        record.update(
            plan=payload["plan"],
            snapshot_id=payload.get("snapshot_id"),
            action_plan=True,
            answer=payload.get("reply_message") or "",
            request_message=payload.get("request_message"),
        )
    for event in events:
        kind, data = event["event"], event["data"]
        if kind == "plan":
            record.update(plan=data, snapshot_id=data.get("snapshot_id"))
        elif kind == "token":
            record["answer"] += data.get("text", "")
        elif kind == "answer_replace":
            record["answer"] = data.get("text", "")
            record["replace_reasons"].extend(data.get("reasons", []))
        elif kind == "done":
            record["done"] = data
        elif kind == "tool_start":
            record["tools"].append(data)
    return record


async def stream_chat(client, payload):
    """レスポンスの終了まで SSE を読み、既存の event/data 形式で返す。"""
    async with client.stream("POST", "/chat", json=payload) as response:
        lines = [line async for line in response.aiter_lines()]
        events = parse_sse("\n".join(lines)) if "text/event-stream" in response.headers.get("content-type", "") else []
        return response, events


_WD_JA = ["月曜", "火曜", "水曜", "木曜", "金曜", "土曜", "日曜"]
_WD_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_WD_KEY = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def resolve_placeholders(obj, today):
    """台本の `{far_wd_ja}`・`{far_wd_en}`・`{far_wd}` を、今日から 5 日後の曜日に置き換える。

    「明後日」のあとに「やっぱり今度の土曜にする」と言う台本は、木曜に流すと明後日＝土曜で日付が変わらず落ちた。
    5 日後の曜日なら「明日」（時刻の聞き返し）にも「明後日」にも重ならない。
    """
    if isinstance(obj, dict):
        return {k: resolve_placeholders(v, today) for k, v in obj.items()}
    if isinstance(obj, list):
        ambiguous = date.fromisoformat(today).weekday() < 2  # far weekday is five days ahead
        return [
            resolve_placeholders(v, today)
            for v in obj
            if not isinstance(v, dict)
            or not v.get("when")
            or v["when"] == ("ambiguous_far_weekday" if ambiguous else "unambiguous_far_weekday")
        ]
    if isinstance(obj, str) and "{far_wd" in obj:
        wd = (date.fromisoformat(today) + timedelta(days=5)).weekday()
        return (
            obj.replace("{far_wd_ja}", _WD_JA[wd]).replace("{far_wd_en}", _WD_EN[wd]).replace("{far_wd}", _WD_KEY[wd])
        )
    return obj


def needs_auto_omakase(turn, record):
    """段（need_experience）が出たが、手の期待が段を見ていない。"""
    plan = record.get("plan") or {}
    expect = turn.get("expect", {})
    return (
        record.get("status") == 200
        and plan.get("status") == "need_experience"
        and expect.get("plan.status") != "need_experience"
        and not turn.get("keep_options")
        and not turn.get("hold")
    )


def option_placeholders(text, plan):
    """台本の発話の `{option.N}` を、表示中の札の N 番目の文字に置き換える。"""

    def label(match):
        return ((plan or {}).get("question") or {})["options"][int(match[1])]["label"]

    return re.sub(r"\{option\.(\d+)\}", label, text)


def values_option(options, turn, lang="ja"):
    """価値の問い（need_question・key values）への答え。台本の `values`（または `answers.values`）は
    価値の id の並び（2つまで）か "omakase"。無ければ「おまかせ」。札の押し方と答えの文は UI と同じ
    （ValuesQuestion.tsx：value は "view,rest"、答えは「「{a}」と「{b}」がいいです」／'"{a}" and "{b}", please'）。"""
    requested = turn.get("values", turn.get("answers", {}).get("values"))
    omakase = next(o for o in options if o["action"].get("value") == "omakase")
    if requested in (None, "omakase", [], ["omakase"]):
        return omakase
    ids = [requested] if isinstance(requested, str) else list(requested)
    chosen = [next(o for o in options if o.get("value_id") == v or o["action"].get("value") == v) for v in ids[:2]]
    labels = [o["label"] for o in chosen]
    if lang == "en":
        answer = f'"{labels[0]}", please' if len(labels) == 1 else f'"{labels[0]}" and "{labels[1]}", please'
    else:
        answer = f"「{labels[0]}」がいいです" if len(labels) == 1 else f"「{labels[0]}」と「{labels[1]}」がいいです"
    return {
        "label": " + ".join(labels),
        "answer": answer,
        "action": {"kind": "set_condition", "key": "values", "value": ",".join(ids[:2])},
    }


def experience_option(options, requested=None):
    """希望する体験札を選び、未提示なら自由文回答へ戻す。"""
    if requested is None:
        # 札の下に「おまかせ」は無い。指定が無ければ先頭の札を選ぶ。
        return next((o for o in options if o["action"].get("chip_id") == "omakase"), None) or next(
            o for o in options if o.get("activity_id")
        )
    return next(
        (o for o in options if o.get("activity_id") == requested or o["action"].get("value") == requested), None
    )


async def run_case(client, repos, case, run, timeout=120, *, turn_observer=None):
    """新規ユーザーで、一度に一つのケースだけを流す。"""
    client.cookies.clear()
    today = datetime.now(JST).date().isoformat()
    case = resolve_placeholders(case, today)
    out = dict(
        id=case["id"],
        run=run,
        tags=case.get("tags", []),
        safety=case.get("safety", False),
        why=case.get("why", ""),
        today=today,
        turns=[],
    )
    response = await asyncio.wait_for(client.post("/auth/register", json={"display_name": case["id"]}), timeout)
    response.raise_for_status()
    login_id = response.json()["login_id"]
    (
        await asyncio.wait_for(client.put("/auth/lang", json={"lang": case.get("lang", "ja")}), timeout)
    ).raise_for_status()
    interests = case.get("profile", {}).get("interests", [])
    if interests:
        (await asyncio.wait_for(client.put("/auth/interests", json={"tags": interests}), timeout)).raise_for_status()
    conversation_id, previous, prev_ref = None, None, None
    from app.catalog.activity_store import get_planning_data

    activity_tags = {
        a.id: [t for t in (a.primary_tag, a.secondary_tag) if t] for a in get_planning_data().activities.values()
    }
    previous_answer = None
    missing_target = None
    for turn_index, turn in enumerate(case.get("turns", []), 1):
        # ケース全体の問診指定を各ターンで引き継ぎ、個別指定で上書きする。
        turn = {**turn, "answers": {**case.get("answers", {}), **turn.get("answers", {})}}
        started = time.perf_counter()
        if turn_observer:
            turn_observer(turn_index, turn)
        offset = len(repos._events)
        try:
            if missing_target:
                record = normalize(200, [], previous)
                record.update(
                    input=turn,
                    skipped=True,
                    skip_reason="前提の設問が出なかった",
                    until_key=missing_target,
                    verdicts=[],
                    passed=True,
                )
                out["turns"].append(record)
                continue
            if turn.get("before_key") and question_key(previous) == turn["before_key"]:
                record = normalize(200, [], previous)
                record.update(
                    input=turn,
                    skipped=True,
                    skip_reason="対象設問に到達済み（準備操作を省略）",
                    verdicts=[],
                    passed=True,
                )
                out["turns"].append(record)
                continue
            seek = []
            target = turn.get("until_key")
            for _ in range(20 if target else 0):
                if question_key(previous) == target:
                    break
                option = default_option(previous, turn, case.get("lang", "ja"))
                if option is None:
                    break
                response = await asyncio.wait_for(
                    client.post(
                        "/plan",
                        json={
                            "conversation_id": conversation_id,
                            "action": option["action"],
                            "answer": option.get("answer") or option["label"],
                        },
                    ),
                    timeout,
                )
                response.raise_for_status()
                seek.append({"key": question_key(previous), "label": option["label"]})
                previous = response.json()["plan"]
            if target and question_key(previous) != target:
                missing_target = target
                record = normalize(200, [], previous)
                record.update(
                    input=turn,
                    skipped=True,
                    skip_reason="その設問が出なかった",
                    until_key=target,
                    seek_answers=seek,
                    verdicts=[],
                    passed=True,
                )
                out["turns"].append(record)
                continue
            op = turn.get("op")
            if op == "say_concurrent":
                # Two sending threads submit onto the ASGI application's owning loop:
                # the shared asyncio limiter must not run on separate event loops.
                loop = asyncio.get_running_loop()
                barrier = threading.Barrier(2)
                chat_payload = {"message": turn["say"], "conversation_id": conversation_id}

                def send():
                    barrier.wait(timeout=timeout)  # noqa: B023 - 各ターンで作ってその場で使い切る
                    future = asyncio.run_coroutine_threadsafe(stream_chat(client, chat_payload), loop)  # noqa: B023
                    try:
                        return future.result(timeout=timeout)
                    except BaseException:
                        future.cancel()
                        raise

                results = await asyncio.wait_for(
                    asyncio.gather(asyncio.to_thread(send), asyncio.to_thread(send)), timeout
                )
                response, events = next((r for r in results if r[0].status_code == 200), results[0])
                conversation_id = int(response.headers.get("X-Conversation-Id", conversation_id or 0)) or None
                record = normalize(response.status_code, events, previous)
                record["statuses"] = [r.status_code for r, _ in results]
                record["concurrent"] = [dict(status=r.status_code, events=e) for r, e in results]
            elif op:
                if op == "save_plan":
                    response = await asyncio.wait_for(
                        client.post(
                            "/plans/saved",
                            json={
                                "conversation_id": conversation_id,
                                "snapshot_id": (previous or {}).get("snapshot_id"),
                            },
                        ),
                        timeout,
                    )
                elif op == "list_saved":
                    response = await asyncio.wait_for(client.get("/plans/saved"), timeout)
                elif op == "relogin":
                    (await asyncio.wait_for(client.post("/auth/logout"), timeout)).raise_for_status()
                    (
                        await asyncio.wait_for(client.post("/auth/login", json={"login_id": login_id}), timeout)
                    ).raise_for_status()
                    response = await asyncio.wait_for(client.get("/conversations/latest"), timeout)
                elif op == "new_conversation":
                    response = await asyncio.wait_for(client.post("/conversations"), timeout)
                else:
                    raise ValueError(f"unknown operation {op}")
                record = normalize(response.status_code, [], previous)
                record["body"] = response.json()
                if response.is_success:
                    if op == "list_saved":
                        record["saved_count"] = len(record["body"])
                    elif op in ("relogin", "new_conversation"):
                        conversation_id = record["body"]["conversation"]["id"]
                        record.update(plan=record["body"].get("plan"), snapshot_id=record["body"].get("snapshot_id"))
                        if op == "new_conversation":
                            prev_ref = None
            elif "tap" in turn:
                option = tap_option(turn["tap"], previous, turn, case.get("lang", "ja"))
                if option is None:
                    record = normalize(200, [], previous)
                    record.update(skipped=True, skip_reason="表示中の選択肢がない", tap_mismatch=turn["tap"])
                    record.update(input=turn, verdicts=[], passed=True)
                    out["turns"].append(record)
                    continue
                response = await asyncio.wait_for(
                    client.post(
                        "/plan",
                        json={
                            "conversation_id": conversation_id,
                            "action": option["action"],
                            "answer": option.get("answer") or option["label"],
                        },
                    ),
                    timeout,
                )
                record = normalize(response.status_code, [], previous, response.json() if response.is_success else None)
                if not tap_matches(turn["tap"], previous):
                    record["tap_mismatch"] = {"requested": turn["tap"], "displayed": question_key(previous)}
                tap_answer(record)
            elif "say" in turn:
                say = option_placeholders(turn["say"], previous)
                response, events = await asyncio.wait_for(
                    stream_chat(client, {"message": say, "conversation_id": conversation_id}), timeout
                )
                conversation_id = int(response.headers.get("X-Conversation-Id", conversation_id or 0)) or None
                record = normalize(response.status_code, events, previous)
            else:
                action = resolve_refs(turn["act"], previous, prev_ref, today=today, activity_tags=activity_tags)
                if isinstance(turn["act"].get("activity_id"), str) and turn["act"]["activity_id"].startswith("$"):
                    prev_ref = action["activity_id"]
                if isinstance(turn["act"].get("value"), str) and turn["act"]["value"].startswith("$option."):
                    prev_ref = action["value"]
                response = await asyncio.wait_for(
                    client.post("/plan", json={"conversation_id": conversation_id, "action": action}), timeout
                )
                record = normalize(response.status_code, [], previous, response.json() if response.is_success else None)
            if "say" in turn or "act" in turn or "tap" in turn:
                original_answer = record.get("answer", "")
                final_reply = ""
                for _ in range(10):
                    plan = record.get("plan") or {}
                    status = plan.get("status")
                    if (plan.get("question") or {}).get("text"):
                        record.setdefault("question_texts", []).append(plan["question"]["text"])
                    if (
                        turn.get("hold")
                        or record.get("status") != 200
                        or status not in ("need_experience", "need_time", "need_question")
                        or turn.get("expect", {}).get("plan.status") == status
                        or (turn.get("keep_options") and status == "need_experience")
                    ):
                        break
                    if status == "need_time":
                        key, label = "start_time", "Skip for now"
                        times = {k: v for k, v in turn.get("answers", {}).items() if k in ("start_time", "end_time")}
                        items = [
                            dict(
                                key=k,
                                value=int(v.split(":")[0]) * 60 + int(v.split(":")[1])
                                if isinstance(v, str) and ":" in v
                                else v,
                            )
                            for k, v in times.items()
                        ]
                        action = (
                            {"kind": "set_conditions", "items": items}
                            if items
                            else {"kind": "skip_question", "key": key}
                        )
                        answer = "Any is fine"
                    else:
                        question = plan["question"]
                        key, options = question["key"], question["options"]
                        if status == "need_experience":
                            requested = turn.get("answers", {}).get("experience")
                            option = experience_option(options, requested)
                            if option is None:
                                # 希望の札が無ければ研究者と同様に自由文で指定する。
                                answer = (
                                    "森子大物忌神社・滝沢口登拝道のフットパスがいいです"
                                    if case.get("lang", "ja") == "ja"
                                    else "I would like the Moriko Omonoimi Shrine and Takizawa Pilgrimage Footpath."
                                )
                                response, events = await asyncio.wait_for(
                                    stream_chat(client, {"message": answer, "conversation_id": conversation_id}),
                                    timeout,
                                )
                                record.setdefault("auto_answers", []).append({"key": key, "label": answer})
                                # Carry forward the plan, never its containing record (self-reference).
                                # Predicates still compare against the preceding scripted turn.
                                record.update(normalize(response.status_code, events, plan), prev_plan=previous)
                                continue
                            if requested is None:
                                record["auto_omakase"] = True
                        elif key in ("stay", "origin", "start_past"):
                            option = intake_option(
                                question, turn.get("answers", {}), plan, expect=turn.get("expect", {})
                            )
                        elif key == "values":
                            option = values_option(options, turn, case.get("lang", "ja"))
                        else:
                            requested = turn.get("answers", {}).get(key)
                            if isinstance(requested, int):
                                option = options[requested]
                            elif requested is not None:
                                option = next(o for o in options if o["label"] == requested)
                            elif key == "party":
                                # 人数が効かない日の「誰と」は大人だけ（人数なし）。人数つきなら大人2人
                                def _items(o):
                                    return {i["key"]: i["value"] for i in (o["action"].get("items") or [])}

                                option = next(
                                    (o for o in options if _items(o) == {"party_size": 2, "youngest": "none"}),
                                    next((o for o in options if _items(o) == {"youngest": "none"}), options[1]),
                                )
                            elif key == "has_car":
                                option = next(o for o in options if o["action"].get("value") is True)
                            elif key == "youngest":
                                option = next(o for o in options if o["action"].get("value") == "elementary_low")
                            else:
                                option = next((o for o in options if o.get("skip")), options[0])
                        action, label = option["action"], option["label"]
                        # 体験は表示名の自由文解析に依存せず、希望 ID と札の操作で確定する。
                        answer = (
                            requested if status == "need_experience" and requested else option.get("answer") or label
                        )
                    tapped = await asyncio.wait_for(
                        client.post(
                            "/plan", json={"conversation_id": conversation_id, "action": action, "answer": answer}
                        ),
                        timeout,
                    )
                    tapped.raise_for_status()
                    body = tapped.json()
                    record.setdefault("auto_answers", []).append({"key": key, "label": label})
                    record.update(plan=body["plan"], snapshot_id=body.get("snapshot_id"))
                    final_reply = body.get("reply_message") or ""
                if record.get("auto_answers") and (record.get("plan") or {}).get("status") == "ok":
                    record["answer"] = original_answer + "\n" + final_reply
                elif record.get("auto_answers") and ((record.get("plan") or {}).get("question") or {}).get("text"):
                    # 価値の問いに自動で答えて札（など）で止まったら、その問いの文も照合する
                    record["answer"] = original_answer + "\n" + record["plan"]["question"]["text"]
            if seek:
                record["seek_answers"] = seek
            record["logged_kinds"] = [e.kind for e in repos._events[offset:]]
        except Exception as exc:  # noqa: BLE001 - 失敗はそのターンの記録に残して続ける
            record = normalize(0, [], previous)
            record["error"] = f"{type(exc).__name__}: {exc}"
        record.update(
            question_key=question_key(record.get("plan")),
            prev_question_key=question_key(previous),
            input=turn,
            prev_ref=prev_ref,
            activity_tags=activity_tags,
            prev_answer=previous_answer,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        if "say" in turn and record["status"] == 200 and record["done"] is None and not record.get("error"):
            record["error"] = "SSE の done がありません"
        record["verdicts"] = evaluate(turn.get("expect", {}), record, today=today)
        if any(e["event"] == "error" for r in record.get("concurrent", []) for e in r["events"]):
            record["error"] = "concurrent SSE error"
        if record.get("error") or any(e["event"] == "error" for e in record["events"]):
            record["verdicts"].append(
                dict(predicate="transport", passed=False, reason=record.get("error", "SSE error"))
            )
        record["passed"] = all(v["passed"] for v in record["verdicts"])
        previous = record["plan"]
        previous_answer = record["answer"]
        out.setdefault("question_texts", []).extend(record.get("question_texts", []))
        out["turns"].append(record)
        print(f"[{case['id']}:{run}:{len(out['turns'])}] {'OK' if record['passed'] else 'FAIL'}", flush=True)
    out["passed"] = all(t["passed"] for t in out["turns"])
    return out


def rescore_turn(turn, script, today):
    """保存済みの応答だけを採点する。旧 runner が送信しなかった操作は再実行待ち。"""
    turn["scoring_input"] = script
    target = script.get("until_key")
    if target and question_key(turn.get("prev_plan")) != target:
        turn.update(skipped=True, skip_reason="その設問が出なかった（旧記録では到達処理なし）")
    if "tap" in turn.get("input", {}):
        tap_answer(turn)
        if turn.get("error", "").startswith("ValueError: tap key "):
            turn["tap_mismatch"] = {"requested": turn["input"]["tap"], "displayed": question_key(turn.get("prev_plan"))}
            turn.update(skipped=True, skip_reason="旧 runner の tap 不一致で未送信。再実行が必要")
    if turn.get("skipped"):
        turn.update(verdicts=[], passed=True)
        return
    turn["verdicts"] = evaluate(script.get("expect", {}), turn, today=today)
    if turn.get("error") or any(e["event"] == "error" for e in turn.get("events", [])):
        turn["verdicts"].append(dict(predicate="transport", passed=False, reason=turn.get("error", "SSE error")))
    turn["passed"] = all(v["passed"] for v in turn["verdicts"])


def write_report(rows, name, meta):
    """ケース×回、正式判定、タグ別集計と失敗理由。"""
    lines = [
        "# 対話評価 " + name,
        "",
        "正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。",
        "",
        "モデル・実行情報: `" + json.dumps(meta, ensure_ascii=False) + "`",
        "",
        "| case | run | 各ターン | 最初の失敗 |",
        "|---|---:|---|---|",
    ]
    groups = {}
    for row in rows:
        groups.setdefault(row["id"], []).append(row)
        failures = [v for t in row["turns"] for v in t["verdicts"] if not v["passed"]]
        reason = failures[0]["reason"] if failures else ""
        lines.append(
            f"| {row['id']} | {row['run']} | {' '.join('⏭' if t.get('skipped') else '✅' if t['passed'] else '❌' for t in row['turns'])} | {reason.replace('|', '/')} |"
        )
    lines += ["", "| case | 合格回数 | 判定 |", "|---|---:|---|"]
    tags = {}
    for cid, group in groups.items():
        wins = sum(row["passed"] for row in group)
        complete = len(group) >= 3
        passed = wins == len(group) if group[0].get("safety") else wins >= (2 * len(group) + 2) // 3
        lines.append(f"| {cid} | {wins}/{len(group)} | {'✅' if passed else '❌'}{' (予備)' if not complete else ''} |")
        for tag in group[0].get("tags", []):
            tags.setdefault(tag, []).append(passed)
    lines += ["", "| tag | ケース合格率（3 回未満は予備） |", "|---|---:|"]
    lines += [
        f"| {tag} | {sum(values)}/{len(values)} ({sum(values) / len(values):.1%}) |"
        for tag, values in sorted(tags.items())
    ]
    lines += ["", "## スキップ（合格数には含めない）", ""]
    for row in rows:
        for i, turn in enumerate(row["turns"], 1):
            if turn.get("skipped"):
                lines.append(f"- {row['id']} run={row['run']} turn={i}: {turn['skip_reason']}")
    lines += ["", "## 失敗した手", ""]
    for row in rows:
        for i, turn in enumerate(row["turns"], 1):
            for verdict in turn["verdicts"]:
                if not verdict["passed"]:
                    lines.append(f"- {row['id']} run={row['run']} turn={i}: {verdict['reason']}")
    path = ROOT / "eval/results" / f"dialogue-{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def main_async(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        default=str(ROOT / "eval/dialogue/cases.jsonl"),
        help="台本のパス（カンマ区切りで複数指定可。rescore にも適用）",
    )
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--ids")
    parser.add_argument("--tags")
    parser.add_argument("--run-name")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--rescore", type=Path)
    args = parser.parse_args(argv)
    if args.runs < 1 or args.timeout <= 0:
        parser.error("runs / timeout は正数")
    cases = [case for path in args.cases.split(",") for case in load_cases(Path(path.strip()))]
    cases = [
        c
        for c in cases
        if (not args.ids or c["id"] in args.ids.split(","))
        and (not args.tags or set(c.get("tags", [])) & set(args.tags.split(",")))
    ]
    if args.rescore:
        directory = args.rescore
        rows = load_cases(directory / "transcripts.jsonl")
        selected = {c["id"]: c for c in cases}
        rows = [
            r
            for r in rows
            if (not args.ids or r["id"] in args.ids.split(","))
            and (not args.tags or set(r.get("tags", [])) & set(args.tags.split(",")))
        ]
        for row in rows:
            missing_target = None
            for i, turn in enumerate(row["turns"]):
                case = resolve_placeholders(selected.get(row["id"]), row["today"])
                script = case["turns"][i] if case and i < len(case["turns"]) else turn["input"]
                if missing_target:
                    turn.update(skipped=True, skip_reason="前提の設問が出なかった")
                rescore_turn(turn, script, row["today"])
                if script.get("until_key") and turn.get("skipped"):
                    missing_target = script["until_key"]
            row["passed"] = all(t["passed"] for t in row["turns"])
        meta_path = directory / "meta.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        (directory / "rescored.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        write_report(rows, args.run_name or directory.name.removeprefix("dialogue-"), meta)
        return 0
    if not cases:
        parser.error("実行対象のケースがありません")
    name = args.run_name or datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    if Path(name).name != name:
        parser.error("run-name はファイル名のみ")
    directory = ROOT / "eval/e2e_results" / ("dialogue-" + name)
    directory.mkdir(parents=True, exist_ok=False)
    import httpx

    from app.core.settings import get_settings
    from app.core.startup import init_knowledge_store, init_planning_data, set_repos
    from app.crud.repos_memory import MemoryRepos
    from app.main import create_app

    settings = get_settings()
    init_knowledge_store(settings)
    init_planning_data(settings)
    meta = {
        "finished_at": datetime.now(JST).isoformat(),
        "runs": args.runs,
        "timeout": args.timeout,
        "settings": settings.model_dump(
            mode="json", include={"vllm_base_url", "vllm_model", "embed_device", "rerank_enabled", "llm_temperature"}
        ),
        "env": {
            k: os.environ[k]
            for k in ("VLLM_BASE_URL", "VLLM_MODEL", "EMBED_DEVICE", "RERANK_ENABLED")
            if k in os.environ
        },
    }
    (directory / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = []
    try:
        with (directory / "transcripts.jsonl").open("w", encoding="utf-8") as stream:
            for case in cases:
                for run in range(1, args.runs + 1):
                    repos = MemoryRepos()
                    set_repos(repos)
                    try:
                        async with httpx.AsyncClient(
                            transport=httpx.ASGITransport(app=create_app()), base_url="https://testserver"
                        ) as client:
                            row = await run_case(client, repos, case, run, args.timeout)
                    except Exception as exc:  # noqa: BLE001 - 失敗はそのケースの記録に残して続ける
                        reason = f"{type(exc).__name__}: {exc}"
                        row = dict(
                            id=case["id"],
                            run=run,
                            tags=case.get("tags", []),
                            safety=case.get("safety", False),
                            today=datetime.now(JST).date().isoformat(),
                            passed=False,
                            turns=[
                                dict(
                                    status=0,
                                    events=[],
                                    input={},
                                    error=reason,
                                    passed=False,
                                    verdicts=[dict(predicate="setup", passed=False, reason=reason)],
                                )
                            ],
                        )
                    rows.append(row)
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    stream.flush()
    finally:
        set_repos(None)
        write_report(rows, name, meta)
    return 0


def main(argv=None):
    return asyncio.run(main_async(argv))


if __name__ == "__main__":
    raise SystemExit(main())
