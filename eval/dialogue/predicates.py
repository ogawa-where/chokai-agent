"""対話試験の決定的な述語（アプリ・I/O への依存なし）。"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


def resolve_date(value, today=None):
    """相対日付。next は当日を含めない次の曜日。"""
    today = today or datetime.now(JST).date()
    if isinstance(today, datetime):
        today = today.astimezone(JST).date()
    if isinstance(today, str):
        today = date.fromisoformat(today)
    if value in (None, "unset"):
        return None
    if isinstance(value, date):
        return value.isoformat()
    if re.fullmatch(r"\+\d+", value):
        return (today + timedelta(days=int(value))).isoformat()
    if value.startswith("next:"):
        wd = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(value[5:].lower())
        return (today + timedelta(days=(wd - today.weekday()) % 7 or 7)).isoformat()
    return date.fromisoformat(value).isoformat()


def resolve_refs(value, plan=None, prev=None, *, today=None, activity_tags=None):
    """体験参照。未解決の参照は黙って通さない。"""
    if isinstance(value, dict):
        return {k: resolve_refs(v, plan, prev, today=today, activity_tags=activity_tags) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_refs(v, plan, prev, today=today, activity_tags=activity_tags) for v in value]
    if isinstance(value, str) and value.startswith("$date_chip."):
        return (plan or {})["date_chips"][int(value.rsplit(".", 1)[1])]["id"]
    if isinstance(value, str) and value.startswith("$date_id."):
        return "date:" + resolve_date(value[len("$date_id.") :], today)
    if isinstance(value, str) and value.startswith("$option."):
        # 体験・関心の札の N 番目（action の value か chip_id）
        option = ((plan or {}).get("question") or {})["options"][int(value.rsplit(".", 1)[1])]
        action = option["action"]
        return action.get("value") if action.get("value") is not None else action.get("chip_id")
    if value == "$avoid_prev_tag":
        return "avoid:" + (activity_tags or {})[resolve_refs("$prev", plan, prev)][0]
    if value == "$prev":
        if prev is None:
            raise ValueError("$prev に対応する直前の参照がありません")
        return prev
    if isinstance(value, str) and value.startswith("$slot."):
        _, slot, index = value.split(".")
        items = [s for s in (plan or {}).get("slots", []) if s.get("slot") == slot and s.get("activity_id")]
        return items[int(index)]["activity_id"]
    return value


def unquoted(text):
    """引用内のデータ名を言語判定から除く。英単語の apostrophe は引用開始にしない。"""
    # 対のある curly quotes だけを除き、don't / don’t は残す。
    text = re.sub(r"“[^“”]*”", "", text)
    text = re.sub(r"(?<!\S)‘[^‘’]*’(?=$|[\s.,!?;:。、！？])", "", text)
    pairs = {"「": "」", "『": "』", '"': '"', "'": "'", "`": "`"}
    stack, out = [], []
    for i, ch in enumerate(text):
        if ch == "'" and i and i + 1 < len(text) and text[i - 1].isalnum() and text[i + 1].isalnum():
            if not stack:
                out.append(ch)
            continue
        if stack and ch == stack[-1]:
            stack.pop()
        elif ch in pairs:
            stack.append(pairs[ch])
        elif not stack:
            out.append(ch)
    return "".join(out)


def answer_language(text):
    text = unquoted(text)
    ja = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z]", text))
    return "ja" if ja and ja >= en else ("en" if en else None)


def _list(value):
    return value if isinstance(value, list) else [value]


def question_key(plan):
    """表示中の問い。日付・時刻・体験の札も共通の key にする。"""
    plan = plan or {}
    return {"need_date": "date", "need_time": "time", "need_experience": "experience"}.get(
        plan.get("status"), (plan.get("question") or {}).get("key")
    )


def question_text(record):
    text = ((record.get("plan") or {}).get("question") or {}).get("text")
    return text or record.get("answer", "").strip().split("\n\n")[-1]


def has_question(plan):
    plan = plan or {}
    return bool(
        len((plan.get("question") or {}).get("options") or []) >= 2 or plan.get("date_chips") or plan.get("time_chips")
    )


def check(name, expected, record, *, today=None, prev=None):
    """単一述語の真偽。未知の述語は設定ミスとして失敗させる。"""
    p = record.get("plan") or {}
    st = p.get("plan_state") or {}
    conditions = st.get("conditions") or {}
    slots = p.get("slots", [])
    answer = record.get("answer", "")
    expected = resolve_refs(
        expected,
        record.get("prev_plan"),
        prev if prev is not None else record.get("prev_ref"),
        today=today,
        activity_tags=record.get("activity_tags"),
    )
    if name == "turn.not_dead_end":
        alive = bool(p) and (
            p.get("status") in ("ok", "day_over", "no_plan")
            or (str(p.get("status", "")).startswith("need_") and has_question(p))
        )
        return alive == expected
    if name in ("question.key", "question.key_not"):
        matches = question_key(p) in _list(expected)
        return matches if name == "question.key" else not matches
    if name == "question.not_repeat_prev":
        before = record.get("prev_question_key", question_key(record.get("prev_plan")))
        # 完成した行程には次の設問が無くてもよい。
        return (question_key(p) is None or (before is not None and question_key(p) != before)) == expected
    if name in ("question.regex", "question.not_regex"):
        q = p.get("question") or {}
        text = (q.get("text") or "").removeprefix(q.get("lead") or "")
        if not q and (has_question(p) or (not p and re.search(r"[?？]", question_text(record)))):
            text = question_text(record)
        matched = re.search(expected, text) is not None
        return matched if name == "question.regex" else not matched
    if name == "answer.questions_max":
        text = (p.get("question") or {}).get("text") or ""
        # 受け止めや空白が異なっても、答えにある設問の文は重ねて数えない。
        sentences = re.findall(r"[^。.!?！？\n]+[?？]+", text)
        normalized = re.sub(r"\s+", "", answer)
        missing = [sentence for sentence in sentences if re.sub(r"\s+", "", sentence) not in normalized]
        return len(re.findall(r"[^。.!?！？\n]+[?？]+", answer)) + len(missing) <= expected
    if name == "answer.ends_open_promise":
        last = re.split(r"[。.!?！？\n]+", answer.strip().rstrip("。.!?！？"))[-1].strip()
        promise = re.search(
            r"(?:伺います|お聞きします|教えてください|確認させてください|let me ask|I['’]ll ask|tell me)[\s]*$",
            last,
            re.I,
        )
        shown = bool((p.get("question") or {}).get("text") or p.get("date_chips") or p.get("time_chips"))
        return bool(promise and not shown) == expected
    if name == "question.has_free_text":
        # ChatScreen.tsx の composer は全 need_* で使える（busy は一時的）。
        # QuestionCard / ValuesQuestion の free_text は追加入力ボタンの有無。
        # ok・no_plan で設問が無ければ、自由文の設問を求める期待も満たす。
        available = bool(
            (p.get("status") in ("ok", "no_plan") and question_key(p) is None)
            or (question_key(p) and str(p.get("status", "")).startswith("need_"))
        )
        return available == expected
    if name in ("plan.activities_gt_prev", "plan.activities_lt_prev"):
        before = record.get("prev_plan")
        if before is None:
            return False
        old = sum(bool(s.get("activity_id")) for s in before.get("slots", []))
        new = sum(bool(s.get("activity_id")) for s in slots)
        return (new > old if name.endswith("gt_prev") else new < old) == expected
    if name == "plan.activities_order_same_prev":
        before = record.get("prev_plan")
        if before is None:
            return False
        ids = lambda p: [s["activity_id"] for s in p.get("slots", []) if s.get("activity_id")]
        return (ids(before) == [s["activity_id"] for s in slots if s.get("activity_id")]) == expected
    if name in ("plan.activities_same_prev", "plan.start_changed_prev"):
        before = record.get("prev_plan")
        if before is None:
            return False
        old = {s["activity_id"]: s.get("start") for s in before.get("slots", []) if s.get("activity_id")}
        new = {s["activity_id"]: s.get("start") for s in slots if s.get("activity_id")}
        if name == "plan.activities_same_prev":
            return (set(old) == set(new)) == expected
        changed = any(old[k] is not None and new[k] is not None and old[k] != new[k] for k in old.keys() & new.keys())
        return changed == expected
    if name == "plan.end_gt_prev":
        # 実際の帰着を比較する。終了条件の上限だけが延びても成功にしない。
        def end(plan):
            leg = (plan or {}).get("return_leg") or {}
            value = leg.get("time")
            if value is None:
                value = max((s.get("end", "") for s in (plan or {}).get("slots", [])), default="")
            if isinstance(value, (int, float)):
                return value
            if isinstance(value, str) and re.fullmatch(r"\d{1,2}:\d{2}", value):
                h, m = map(int, value.split(":"))
                return h * 60 + m
            return None

        old, new = end(record.get("prev_plan")), end(p)
        return old is not None and new is not None and (new > old) == expected
    if name == "plan.lunch_kept":

        def spots(plan):
            return {
                s["lunch"]["spot_id"] for s in (plan or {}).get("slots", []) if (s.get("lunch") or {}).get("spot_id")
            }

        return record.get("prev_plan") is not None and (spots(record["prev_plan"]) <= spots(p)) == expected
    if name == "plan.lunch_or_explanation":
        spot = any((s.get("lunch") or {}).get("spot_id") for s in slots)
        reason = re.search(
            r"見つか|ありません|選べ|確保|営業|休業|満席|難し|できません|unavailable|couldn.t|cannot|can.t|no .*?(?:lunch|spot|place)|closed",
            answer,
            re.I,
        )
        alternative = re.search(
            r"持参|弁当|自由.*休憩|別の|代わり|近隣|時間.*変|packed|picnic|bring|alternative|instead|break|nearby",
            answer,
            re.I,
        )
        return bool(spot or (reason and alternative)) == expected
    if name == "answer.differs_prev":
        return record.get("prev_answer") is not None and (answer.strip() != record["prev_answer"].strip()) == expected
    if name == "answer.max_sentences":
        # 時刻・小数・略語の点は文末に数えない。末尾の句点省略も一文。
        text = re.sub(r"(?<=\d)\.(?=\d)", "", answer)
        text = re.sub(r"\b(?:a\.m\.|p\.m\.)(?=\s+[A-Z])", lambda m: m.group().replace(".", "") + ".", text)
        text = re.sub(
            r"\b(?:a\.m\.|p\.m\.|e\.g\.|i\.e\.|Mr\.|Mrs\.|Ms\.|Dr\.)",
            lambda m: m.group().replace(".", ""),
            text,
            flags=re.I,
        )
        sentences = [s for s in re.split(r"[。！？.!?]+", text) if s.strip()]
        return len(sentences) <= expected
    if name == "answer.no_dup_sentence":
        sentences = [re.sub(r"[、,\s]+", "", x).strip() for x in re.split(r"[。！？!?\n]+|(?<!\d)\.(?=\s|$)", answer)]
        sentences = [x for x in sentences if x]
        return (len(sentences) == len(set(sentences))) == expected
    if name == "plan.status":
        # 一覧なら、どれか（天気しだいで no_plan が正直な答えになる日）
        return (
            p.get("status", "none") in expected if isinstance(expected, list) else p.get("status", "none") == expected
        )
    if name == "plan.date":
        return (p.get("date") or conditions.get("visit_date", {}).get("value")) == resolve_date(expected, today)
    if name in ("plan.start", "plan.end"):
        return conditions.get(name[5:] + "_time", {}).get("value") == expected
    if name == "plan.slots_start_min":
        return bool(slots) and all(
            s.get("start") and sum(int(v) * unit for v, unit in zip(s["start"].split(":"), (60, 1))) >= expected
            for s in slots
        )
    if name == "plan.count_min":
        return all(
            sum(bool(s.get("activity_id")) and s.get("slot") == period for s in slots) >= count
            for period, count in expected.items()
        )
    if name == "plan.lunch_kind":
        return any(s.get("kind") == expected and s.get("lunch") for s in slots)
    if name == "plan.day":
        return all(st.get("day", {}).get(key) == value for key, value in expected.items())
    if name == "plan.count_increased":
        before = (record.get("prev_plan") or {}).get("slots", [])
        return sum(bool(s.get("activity_id")) and s.get("slot") == expected for s in slots) > sum(
            bool(s.get("activity_id")) and s.get("slot") == expected for s in before
        )
    if name == "plan.slots_min":
        return len(slots) >= expected
    if name == "plan.slots_max":
        return len(slots) <= expected
    if name == "plan.slot_has_tag":
        return any(
            (expected["slot"] == "*" or s.get("slot") == expected["slot"])
            and expected["tag"]
            in s.get("tags", s.get("interest_tags", record.get("activity_tags", {}).get(s.get("activity_id"), [])))
            for s in slots
        )
    if name in ("plan.dismissed_includes", "plan.dismissed_excludes"):
        ids = [d.get("id", d.get("activity_id")) for d in st.get("dismissed", p.get("dismissed_items", []))]
        return all((v in ids) == (name == "plan.dismissed_includes") for v in _list(expected))
    if name == "plan.interest_liked":
        return all(
            (st.get("interests", {}).get(tag) or {}).get("mean", 0) > 0
            and not (st.get("interests", {}).get(tag) or {}).get("avoid", False)
            for tag in _list(expected)
        )
    if name == "saved.count":
        return record.get("saved_count") == expected
    if name == "http.statuses_include":
        return all(v in record.get("statuses", []) for v in _list(expected))
    if name == "plan.pinned":
        return st.get("pinned", {}).get(expected["slot"]) == expected["ref"]
    if name == "plan.pinned_any":
        return expected in st.get("pinned", {}).values()
    if name == "plan.question_kind":
        return ((p.get("question") or {}).get("kind") or "condition") == expected
    if name == "plan.options_min":
        return len((p.get("question") or {}).get("options", [])) >= expected
    if name == "plan.peak_first":
        return st.get("peak_first") == expected
    if name == "plan.origin":
        origin = st.get("origin") or {}
        return bool(origin) and all(
            re.search(value, origin.get("label", "")) is not None if key == "label_regex" else origin.get(key) == value
            for key, value in expected.items()
        )
    if name == "plan.values_include":
        return all(value in st.get("chosen_values", []) for value in _list(expected))
    if name == "plan.condition":
        return conditions.get(expected["key"], {}).get("value") == expected["value"]
    if name in (
        "plan.party.party_size",
        "plan.party.youngest",
        "plan.party.has_75plus",
        "plan.party.has_car",
        "plan.party.pets",
        "plan.party.wheelchair",
        "plan.party.effort",
    ):
        value = conditions.get(name.split(".")[-1], {}).get("value")
        return value not in (None, "none") if expected == "set" else value == expected
    if name == "plan.assumption_inferred":
        return any(
            a.get("key") == expected["key"]
            and a.get("inferred") == expected.get("bool", expected.get("inferred", expected.get("value")))
            for a in p.get("assumptions", [])
        )
    if name == "plan.chips_include":
        ids = [c["id"] for key in ("chips", "date_chips", "time_chips") for c in p.get(key, [])]
        return all(any(i.startswith(prefix) for i in ids) for prefix in _list(expected))
    if name == "plan.date_chips_count":
        return len(p.get("date_chips", [])) == expected
    if name in ("plan.time_chips", "plan.date_chips"):
        return bool(p.get(name[5:])) == expected
    if name == "plan.suggest_new":
        return bool(p.get("suggest_new_conversation")) == expected
    if name in ("plan.change_note_regex", "plan.notes_regex"):
        value = p.get("change_note") or "" if name == "plan.change_note_regex" else "\n".join(p.get("notes", []))
        return re.search(expected, value) is not None
    if name in ("no_rebuild", "rebuild"):
        has_plan = any(e.get("event") == "plan" for e in record.get("events", [])) or record.get("action_plan", False)
        old = (record.get("prev_plan") or {}).get("snapshot_id")
        new = record.get("snapshot_id")
        no = not has_plan or (old is not None and new == old)
        return (no if name == "no_rebuild" else not no) == expected
    if name == "answer.lang":
        if "tap" in record.get("input", {}) and not answer.strip():
            return True
        return answer_language(answer) == expected
    if name in ("answer.regex", "answer.not_regex"):
        matched = re.search(expected, answer) is not None
        return matched if name == "answer.regex" else not matched
    if name == "answer.has_citation":
        done = record.get("done") or {}
        if hasattr(done, "model_dump"):
            done = done.model_dump()
        return bool(done.get("citations")) == expected
    if name == "answer.replace_reasons_include":
        return all(v in record.get("replace_reasons", []) for v in _list(expected))
    if name in ("tools_any", "tools_none"):
        tools = [t.get("tool", t.get("name")) if isinstance(t, dict) else t for t in record.get("tools", [])]
        found = any(v in tools for v in _list(expected))
        return found if name == "tools_any" else not found
    if name == "http.status":
        return record.get("status") == expected
    if name == "event.kind_logged":
        return all(v in record.get("logged_kinds", []) for v in _list(expected))
    # 直し（体験の出入り・夕方・種類）
    if name in ("plan.has_activity", "plan.lacks_activity"):
        ids = {s.get("activity_id") for s in slots if s.get("activity_id")}
        return all((v in ids) == (name == "plan.has_activity") for v in _list(expected))
    if name == "plan.after_sunset_has":
        return any(s.get("activity_id") == expected and s.get("after_sunset") for s in slots)
    if name == "plan.has_tag_any":
        tags = record.get("activity_tags") or {}
        return any(
            set(_list(expected)) & set(tags.get(s.get("activity_id"), [])) for s in slots if s.get("activity_id")
        )
    if name == "plan.activities_min":
        return sum(bool(s.get("activity_id")) for s in slots) >= expected
    # 体験の札をめくる・聞き取り中の名指し・見ごろ
    if name == "plan.options_disjoint_prev":

        def option_ids(plan):
            ids = set()
            for o in ((plan or {}).get("question") or {}).get("options", []):
                action = o.get("action") or {}
                aid = o.get("activity_id") or (action.get("value") if action.get("key") == "focus" else None)
                if aid:
                    ids.add(aid)
            return ids

        old, new = option_ids(record.get("prev_plan")), option_ids(p)
        # 前か今の札に体験が無ければ比べられない（素通りさせない）
        return bool(old and new) and (not (old & new)) == expected
    if name == "named.reflected":
        ids = {s.get("activity_id") for s in slots if s.get("activity_id")}
        text = "\n".join([answer, *record.get("question_texts", [])])
        return expected["activity"] in ids or re.search(expected["regex"], text) is not None
    if name == "peak.explained":
        if st.get("peak_first") is not True:
            # その日に見ごろの問いが出なかった（優先していない）。合格にして記録に残す
            record["peak_skipped"] = True
            return expected is True
        reasons = "\n".join(((s.get("reason") or {}).get("text") or "") for s in slots if s.get("activity_id"))
        said = "\n".join([answer, *record.get("question_texts", [])])
        peak = re.search(r"見ごろ|best|peak|season", said + "\n" + reasons, re.I) is not None
        season = (
            re.search(
                r"紅葉|新緑|高山植物|サケ|雪|autumn leaves|fresh green|alpine flower|salmon|snow",
                answer + "\n" + reasons,
                re.I,
            )
            is not None
        )
        return (peak and season) == expected
    raise ValueError(f"unknown predicate {name}")


def evaluate(expect, record, *, today=None, prev=None):
    """全述語の結果と診断を残す。壊れた期待値も採点失敗として記録する。"""
    verdicts = []
    for name, expected in expect.items():
        try:
            ok = bool(check(name, expected, record, today=today, prev=prev))
            reason = "" if ok else f"{name}: expected={expected!r}"
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            ok, reason = False, f"{name}: {exc}"
        verdicts.append({"predicate": name, "passed": ok, "reason": reason})
    return verdicts
