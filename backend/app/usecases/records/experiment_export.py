"""保存済み行から実験用の表を作る。"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.crud.repos import (
    PLAN_NOTE_KIND,
    ConversationRow,
    EventRow,
    MessageRow,
    Repos,
    SavedPlanRow,
    SnapshotRow,
    UserRow,
)

JST = ZoneInfo("Asia/Tokyo")
EVENT_KINDS = (
    "origin_set",
    "destination_set",
    "plan",
    "chip",
    "remove",
    "set_condition",
    "recompute",
    "pin",
    "unpin",
    "restore",
    "undo",
    "save",
    "unsave",
    "route",
    "lunch_chosen",
    "activity_count",
    "timeline_tap",
)
REMOVE_REASONS = ("not_interested", "too_hard", "visited", "none")
PARTICIPANT_COLUMNS = (
    "login_id",
    "lang",
    "registered_at",
    "first_seen",
    "last_seen",
    "active_minutes",
    "conversations",
    "user_turns",
    "unanswered_turns",
    "plan_turns",
    "question_turns",
    "turns_to_first_plan",
    "snapshots",
    *(f"ev_{k}" for k in EVENT_KINDS),
    *(f"remove_{k}" for k in REMOVE_REASONS),
    "proposed_activities",
    "proposed_ids",
    "dismissed_ids",
    "saved_plans",
    "saved_activity_ids",
    "last_plan_status",
    "last_plan_date",
    "interests_initial",
    "interests_final",
    "values_selected",
    "values_selected_via",
    "values_final",
    "value_observations",
    "value_sources",
    "first_plan_central",
    "first_plan_value_tags",
    "first_plan_covered",
    "last_plan_central",
    "last_plan_covered",
)
TURN_COLUMNS = (
    "deleted",
    "login_id",
    "conversation_id",
    "turn_no",
    "asked_at",
    "user_text",
    "answered_at",
    "assistant_text",
    "plan",
    "plan_status",
    "snapshot_id",
    "tools",
    "citations",
    "replace_reasons",
    "lang",
    "llm_profile",
    "llm_model",
)
PLAN_COLUMNS = (
    "deleted",
    "login_id",
    "conversation_id",
    "seq",
    "snapshot_id",
    "created_at",
    "trigger",
    "kind",
    "status",
    "date",
    "mode",
    "area",
    "morning",
    "afternoon",
    "slots_other",
    "excluded",
    "dismissed",
    "saved",
    "undo_of",
)
EVENT_COLUMNS = (
    "login_id",
    "conversation_id",
    "event_id",
    "created_at",
    "kind",
    "snapshot_id",
    "trigger",
    "action_kind",
    "target",
    "reason",
    "detail",
    "position",
    "spot_id",
    "near",
    "source",
    "total",
    "morning",
    "afternoon",
    "pace",
    "lunch_spot_id",
    "packed",
)


@dataclass(frozen=True)
class ParticipantData:
    """参加者1人の読み出し済み行。"""

    user: UserRow
    conversations: list[ConversationRow]
    messages: dict[int, list[MessageRow]]
    snapshots: list[SnapshotRow]
    saved: list[SavedPlanRow]
    events: list[EventRow]
    preferences: dict | None


def fmt_jst(d: datetime | None) -> str:
    """タイムゾーンなしの日時は UTC とみなし、JST の秒までに整える。"""
    if d is None:
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.astimezone(JST).strftime("%Y-%m-%d %H:%M:%S")


def participant_columns(with_names: bool = False) -> tuple[str, ...]:
    """氏名の指定に応じた列順を返す。"""
    return (PARTICIPANT_COLUMNS[0], "display_name", *PARTICIPANT_COLUMNS[1:]) if with_names else PARTICIPANT_COLUMNS


async def load_participant(repos: Repos, user: UserRow) -> ParticipantData:
    """Repos から参加者の行を読み出す。"""
    conversations = await repos.list_conversations(user.id)
    messages = {c.id: await repos.list_messages(c.id) for c in conversations}
    return ParticipantData(
        user,
        conversations,
        messages,
        await repos.list_user_snapshots(user.id),
        await repos.list_user_saved(user.id),
        await repos.list_events(user.id),
        await repos.get_preferences(user.id),
    )


async def load_participants(
    repos: Repos,
    since: datetime | None,
    until: datetime | None,
    login_ids: list[str] | None,
) -> list[ParticipantData]:
    """登録日時の範囲・IDで絞り登録順に読み出す。"""
    users = await repos.list_users(since, until, login_ids)
    return [await load_participant(repos, u) for u in sorted(users, key=lambda u: (u.created_at, u.id))]


def _value(value):
    return "" if value is None else value


def _join(values):
    return ";".join(str(v) for v in values if v is not None and v != "")


def _unique(values):
    return list(dict.fromkeys(v for v in values if v is not None and v != ""))


def _snapshots(d):
    return sorted(d.snapshots, key=lambda s: (s.created_at, s.id))


def _activity_ids(snapshot):
    return [s.get("activity_id") for s in snapshot.payload.get("slots", [])]


def _turn_pairs(d):
    for conv in sorted(d.conversations, key=lambda c: c.id):
        messages = sorted(d.messages.get(conv.id, []), key=lambda m: (m.created_at, m.id))
        pending = None
        number = 0
        for message in messages:
            if message.role == "user":
                if message.meta.get("kind") == PLAN_NOTE_KIND:
                    continue
                if pending is not None:
                    yield conv.id, number, pending, None
                    pending = None
                number += 1
                pending = message
            elif (
                message.role == "assistant"
                and pending is not None
                and message.meta.get("kind") not in ("plan_question", "plan_reply")
            ):
                yield conv.id, number, pending, message
                pending = None
        if pending is not None:
            yield conv.id, number, pending, None


def turn_rows(d: ParticipantData) -> list[dict[str, object]]:
    """操作メモを除いた発話と回答の表を作る。"""
    snapshots = {s.id: s for s in d.snapshots}
    rows = []
    for conv_id, number, user, assistant in _turn_pairs(d):
        meta = assistant.meta if assistant else {}
        snapshot_id = meta.get("snapshot_id")
        snapshot = snapshots.get(snapshot_id)
        row = dict.fromkeys(TURN_COLUMNS, "")
        row.update(
            deleted=next(c.deleted_at is not None for c in d.conversations if c.id == conv_id),
            login_id=d.user.login_id,
            conversation_id=conv_id,
            turn_no=number,
            asked_at=fmt_jst(user.created_at),
            user_text=user.content,
            lang=d.user.lang,
        )
        if assistant is not None:
            row.update(
                llm_profile=meta.get("llm_profile", ""),
                llm_model=meta.get("llm_model", ""),
                answered_at=fmt_jst(assistant.created_at),
                assistant_text=assistant.content,
                plan=bool(meta.get("plan")),
                plan_status=_value(snapshot.payload.get("status")) if snapshot else "",
                snapshot_id=_value(snapshot_id),
                tools=_join(t.get("tool") for t in meta.get("tools", [])),
                citations=len(meta.get("citations", [])),
                replace_reasons=_join(meta.get("replace_reasons", [])),
            )
        rows.append(row)
    return rows


def _initial_interests(snap) -> str:
    """最初の snapshot の時点で n > 0 の関心タグ（初出順）。

    snapshot の state は会話の分だけで、関心（嗜好）は split_state で外れて入らない。
    表示した計画の payload["plan_state"] に合わさった状態が入っているので、そこから取る。
    """
    state = snap.payload.get("plan_state") or snap.state or {}
    return _join(k for k, v in (state.get("interests") or {}).items() if v.get("n", 0) > 0)


def participant_row(d: ParticipantData, with_names: bool = False) -> dict[str, object]:
    """参加者の累計と現在の登録・嗜好を集計する。"""
    pairs = list(_turn_pairs(d))
    snaps = _snapshots(d)
    by_id = {s.id: s for s in snaps}
    saved = [s for s in d.saved if s.deleted_at is None]
    counts = Counter(e.kind for e in d.events)
    reasons = Counter()
    dismissed = []
    for event in sorted(d.events, key=lambda e: e.id):
        if event.kind == "remove":
            snapshot = by_id.get(event.data.get("snapshot_id"))
            action = (snapshot.action or {}) if snapshot else {}
            reasons[action.get("reason") or "none"] += 1
            dismissed.append(action.get("activity_id"))
    proposed = _unique(v for s in snaps for v in _activity_ids(s))
    times = [m.created_at for ms in d.messages.values() for m in ms if m.role in ("user", "assistant")]
    times += [e.created_at for e in d.events] + [s.created_at for s in snaps]
    first, last = (min(times), max(times)) if times else (None, None)
    ok = next((s for s in snaps if s.payload.get("status") == "ok"), None)
    plan_count = sum(bool(a.meta.get("plan")) for _, _, _, a in pairs if a is not None)
    unanswered = sum(a is None for _, _, _, a in pairs)
    row = dict.fromkeys(participant_columns(with_names), "")
    row.update(
        login_id=d.user.login_id,
        lang=d.user.lang,
        registered_at=fmt_jst(d.user.created_at),
        first_seen=fmt_jst(first),
        last_seen=fmt_jst(last),
        active_minutes=round((last - first).total_seconds() / 60, 1) if times else "",
        conversations=len(d.conversations),
        user_turns=len(pairs),
        unanswered_turns=unanswered,
        plan_turns=plan_count,
        question_turns=len(pairs) - unanswered - plan_count,
        turns_to_first_plan=sum(u.created_at <= ok.created_at for _, _, u, _ in pairs) if ok else "",
        snapshots=len(snaps),
        proposed_activities=len(proposed),
        proposed_ids=_join(proposed),
        dismissed_ids=_join(_unique(dismissed)),
        saved_plans=len(saved),
        saved_activity_ids=_join(
            _unique(v for s in saved if s.snapshot_id in by_id for v in _activity_ids(by_id[s.snapshot_id]))
        ),
        last_plan_status=_value(snaps[-1].payload.get("status")) if snaps else "",
        last_plan_date=_value(snaps[-1].payload.get("date")) if snaps else "",
        interests_initial=_initial_interests(snaps[0]) if snaps else "",
        interests_final=_join(
            f"{k}:{v.get('mean', 0):.2f}" for k, v in (d.preferences or {}).get("interests", {}).items()
        ),
    )
    row.update(_values_summary(d, snaps))
    row.update({f"ev_{k}": counts[k] for k in EVENT_KINDS})
    row.update({f"remove_{k}": reasons[k] for k in REMOVE_REASONS})
    if with_names:
        row["display_name"] = d.user.display_name
    return row


def plan_rows(d: ParticipantData) -> list[dict[str, object]]:
    """表示された payload の枠・却下・登録を返す。"""
    saved = {s.snapshot_id for s in d.saved if s.deleted_at is None}
    rows = []
    for s in _snapshots(d):
        p = s.payload
        slots = p.get("slots", [])
        row = dict.fromkeys(PLAN_COLUMNS, "")
        row.update(
            deleted=any(c.id == s.conversation_id and c.deleted_at is not None for c in d.conversations),
            login_id=d.user.login_id,
            conversation_id=s.conversation_id,
            seq=s.seq,
            snapshot_id=s.id,
            created_at=fmt_jst(s.created_at),
            trigger=s.trigger,
            kind=(s.action or {}).get("kind") or "plan",
            **{k: _value(p.get(k)) for k in ("status", "date", "mode", "area")},
            morning=_join(x.get("activity_id") for x in slots if x.get("slot") == "morning"),
            afternoon=_join(x.get("activity_id") for x in slots if x.get("slot") == "afternoon"),
            slots_other=_join(x.get("activity_id") for x in slots if x.get("slot") not in ("morning", "afternoon")),
            excluded=len(p.get("excluded", [])),
            dismissed=len(p.get("dismissed_items", [])),
            saved=s.id in saved,
            undo_of=_value(s.undo_of),
        )
        rows.append(row)
    return rows


def event_rows(d: ParticipantData) -> list[dict[str, object]]:
    """操作を snapshot の action と結んで表にする。"""
    snapshots = {s.id: s for s in d.snapshots}
    rows = []
    for e in sorted(d.events, key=lambda e: e.id):
        data = e.data
        snapshot = snapshots.get(data.get("snapshot_id"))
        action = (snapshot.action or {}) if snapshot and data.get("action_kind") else {}
        detail = {k: v for k, v in data.items() if k not in ("snapshot_id", "trigger", "action_kind", "undo_of")}
        row = dict.fromkeys(EVENT_COLUMNS, "")
        row.update(
            login_id=d.user.login_id,
            conversation_id=_value(e.conversation_id),
            event_id=e.id,
            created_at=fmt_jst(e.created_at),
            kind=e.kind,
            **{k: _value(data.get(k)) for k in ("snapshot_id", "trigger", "action_kind")},
            target=action.get("activity_id") or action.get("chip_id") or action.get("key") or "",
            reason=action.get("reason") or "",
            detail=json.dumps(detail, ensure_ascii=False) if detail else "",
        )
        for field in (
            "position",
            "spot_id",
            "near",
            "source",
            "total",
            "morning",
            "afternoon",
            "pace",
            "lunch_spot_id",
            "packed",
        ):
            row[field] = _value(data.get(field))
        rows.append(row)
    return rows


def summary_markdown(rows: list[dict], *, generated_at: datetime, filters: dict[str, str]) -> str:
    """研究者用の合計・参加者表・列の短縮説明を作る。"""
    total = lambda key: sum(r[key] for r in rows)
    lines = [
        "# 実験データ書き出し",
        "",
        f"生成日時: {fmt_jst(generated_at)} JST",
        "絞り込み: " + ("、".join(f"{k}: {v}" for k, v in filters.items()) or "なし"),
        "",
        f"参加者: {len(rows)}・会話: {total('conversations')}・発話: {total('user_turns')}・snapshot: {total('snapshots')}・登録: {total('saved_plans')}",
        "",
        "| login_id | lang | 発話 | プラン | 却下 | 登録 | 所要分 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        values = [
            r[k] for k in ("login_id", "lang", "user_turns", "plan_turns", "ev_remove", "saved_plans", "active_minutes")
        ]
        lines.append("| " + " | ".join(str(v).replace("|", "\\|").replace("\n", " ") for v in values) + " |")
    lines += [
        "",
        "列の説明:",
        "- user_turns: 操作メモを除く発話。unanswered_turns: 回答がない発話。plan_turns: プラン・聞き返しの回答。",
        "- snapshots: 表示したプランの履歴。ev_*: 操作件数。remove_*: 却下操作の理由別累計（undo 後も含む）。",
        "- proposed_ids / dismissed_ids: 提案・却下した体験。saved_plans / saved_activity_ids: 削除されていない登録。",
        "- turns_to_first_plan: 最初の完成プランまでの発話数。active_minutes: 最初から最後の記録までの分。",
        "- interests_initial / interests_final: 最初の snapshot の関心タグ／現在の嗜好値。時刻は JST、複数値は ; 区切り。",
    ]
    return "\n".join(lines) + "\n"


VALUE_PLAN_COLUMNS = (
    "login_id",
    "conversation_id",
    "snapshot_id",
    "created_at",
    "trigger",
    "chosen_values",
    "central_ids",
    "value_tags",
    "covered_any",
    "covered_all",
    "theme_kind",
    "theme_id",
)


def _state(s):
    return s.payload.get("plan_state") or s.state or {}


def _tags(s):
    return {
        slot["activity_id"]: slot["value_tags"]
        for slot in s.payload.get("slots", [])
        if slot.get("activity_id") and slot.get("value_tags") is not None
    }


def _coverage(s, selected):
    tags = _tags(s)
    return {v: int(any(t.get(v) == 2 for t in tags.values())) for v in selected}


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _values_summary(d, snaps):
    selected, via = [], ""
    by_id = {s.id: s for s in snaps}
    for e in sorted(d.events, key=lambda e: (e.created_at, e.id)):
        if e.kind == "question_answered" and e.data.get("key") == "values":
            via = e.data.get("via") or "text"
            snap = by_id.get(e.data.get("snapshot_id"))
            if snap is None:
                snap = next((s for s in snaps if s.created_at >= e.created_at), None)
            if snap:
                selected = _state(snap).get("chosen_values", [])
            break
    if not via:
        for snap in snaps:
            history = _state(snap).get("history", [])
            marker = next((h for h in history if h.get("kind") == "choose" and h.get("reason") == "values"), None)
            if marker:
                selected = _state(snap).get("chosen_values", [])
                via = (
                    "tap"
                    if snap.action
                    else (
                        "text"
                        if any(
                            (s.payload.get("question") or {}).get("key") == "values" for s in snaps if s.id < snap.id
                        )
                        else "words"
                    )
                )
                break
    observations = [e for e in d.events if e.kind == "value_observed"]
    sources = Counter(e.data.get("source", "") for e in observations)
    plans = [s for s in snaps if s.payload.get("status") == "ok"]
    result = dict(
        values_selected=_join(selected) if selected else "omakase" if via else "",
        values_selected_via=via,
        values_final=_json({k: v.get("mean", 0) for k, v in (_state(snaps[-1]).get("values") or {}).items()})
        if snaps
        else "{}",
        value_observations=len(observations),
        value_sources=_join(f"{k}:{v}" for k, v in sorted(sources.items())),
    )
    for prefix, snap in [("first", plans[0] if plans else None), ("last", plans[-1] if plans else None)]:
        result[prefix + "_plan_central"] = _join(_activity_ids(snap)) if snap else ""
        result[prefix + "_plan_covered"] = (
            _join(f"{k}:{v}" for k, v in _coverage(snap, selected).items()) if snap else ""
        )
    result["first_plan_value_tags"] = _json(_tags(plans[0])) if plans else "{}"
    return result


def value_plan_rows(d: ParticipantData) -> list[dict[str, object]]:
    rows = []
    for s in _snapshots(d):
        if s.payload.get("status") != "ok":
            continue
        chosen = _state(s).get("chosen_values", [])
        covered = _coverage(s, chosen)
        theme = s.payload.get("theme") or {}
        rows.append(
            dict(
                login_id=d.user.login_id,
                conversation_id=s.conversation_id,
                snapshot_id=s.id,
                created_at=fmt_jst(s.created_at),
                trigger=s.trigger,
                chosen_values=_join(chosen),
                central_ids=_join(_activity_ids(s)),
                value_tags=_json(_tags(s)),
                covered_any=int(any(covered.values())),
                covered_all=int(bool(chosen) and all(covered.values())),
                theme_kind=theme.get("kind") or "",
                theme_id=theme.get("id") or "",
            )
        )
    return rows
