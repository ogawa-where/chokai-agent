"""プランの登録・マイプラン。

登録は snapshot への参照と内容のハッシュ（saved_plans）。一覧・詳細は snapshot の payload をそのまま使う
（再計算しない：登録後にプランを直しても登録済みの内容は変わらない）。二重登録は内容のハッシュ
（日付＋枠の順に並べた体験 ID の列）で判定し、削除したものは再登録できる。Web フレームワークは知らない。
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import datetime

from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.core.errors import ChokaiError
from app.crud.repos import Repos, SavedPlanRow, SnapshotRow, UserRow
from app.schemas.plan import PlanPayload, Slot
from app.usecases.i18n import T as I18N
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import W_VALUE_SAVE, central_values, observe_value
from app.usecases.planning.core.dates import md_label
from app.usecases.records.conversations import ConversationNotFound, SnapshotNotFound, get_own_snapshot
from app.usecases.records.event_log import add_event_quietly
from app.usecases.records.state_merge import merge_state, split_state
from app.usecases.records.user_preferences import save_preferences

logger = logging.getLogger(__name__)

SLOT_ORDER = {"morning": 0, "lunch": 1, "afternoon": 2}


class NotSavable(ChokaiError, ValueError):
    """status が ok でない（need_date・day_over）プランは登録できない（routers は 422）。"""


class SavedPlanNotFound(ChokaiError, LookupError):
    """登録が無い・他人のもの（routers は 404。削除済みは復元のときだけ通す）。"""


class DuplicateSavedPlan(ChokaiError):
    """復元しようとした登録と同じ内容が、すでに登録されている（routers は 409）。"""


@dataclass(frozen=True)
class SaveResult:
    row: SavedPlanRow
    duplicate: bool


@dataclass(frozen=True)
class SavedView:
    """一覧・詳細に出す1件（行と、登録時の snapshot の payload）。"""

    row: SavedPlanRow
    payload: dict


def _activities(payload: PlanPayload) -> list[Slot]:
    """体験の枠を slot 順（午前→昼→午後）、同じ枠では order_in_slot 順に。"""
    acts = [s for s in payload.slots if s.kind == "activity"]
    return sorted(acts, key=lambda s: (SLOT_ORDER[s.slot], s.order_in_slot))


def content_hash(payload: PlanPayload) -> str:
    """内容のハッシュ（二重登録の判定）：sha256(「日付|体験ID@開始-終了 の列」)。

    明示した項目だけを使う（JSONB はキーの順を保たないので payload 全体の dump は使わない）。
    同じ体験でも並ぶ枠が違えば別の内容。出発・終了の時刻で枠の時刻が動いたプランも別の内容。
    """
    day = payload.date.isoformat() if payload.date is not None else ""
    items = ",".join(f"{s.activity_id or ''}@{s.start}-{s.end}" for s in _activities(payload))
    return hashlib.sha256(f"{day}|{items}".encode()).hexdigest()


def title_of(payload: PlanPayload, lang: str = "ja") -> str:
    """登録時の言語で、日付と短いテーマ・主な体験を組み合わせる。"""
    if payload.date is None:
        label = ""
    elif lang == "ja":
        label = f"{payload.date.month}/{payload.date.day}（{'月火水木金土日'[payload.date.weekday()]}）"
    else:
        label = md_label(payload.date, lang)
    data = get_planning_data()
    names = list(
        dict.fromkeys(
            data.activities[s.activity_id].name(lang) if s.activity_id in data.activities else s.title
            for s in _activities(payload)
        )
    )
    axis = ""
    if payload.theme:
        narrative = data.narratives.get(payload.theme.id, {})
        axis = narrative.get("title", {}).get(lang, "")
        if not axis and (lang != "en" or not re.search(r"[ぁ-んァ-ヶ一-龯]", payload.theme.text)):
            axis = payload.theme.text
    if not axis:
        axis = t("sep.clause", lang).join(names[:2])
    if not axis and payload.area:
        key = f"area.{payload.area.id}"
        axis = t(key, lang) if lang == "en" and key in I18N else payload.area.name
    return t("saved.title", lang, label=label, name=axis).strip()[:80]


def slots_summary(payload: dict, lang: str = "ja") -> list[str]:
    """一覧の「午前 ◯◯」「昼 ◯◯」「午後 ◯◯」（体験のある枠だけ、同じ枠の2件は「、」でつなぐ）。"""
    try:
        p = PlanPayload.model_validate(payload)
    except Exception as e:  # noqa: BLE001 - 古い payload で一覧を落とさない
        logger.warning("登録済みプランの payload を読めないため枠の要約を省く: %s", e)
        return []
    by_slot: dict[str, list[str]] = {}
    for s in _activities(p):
        by_slot.setdefault(s.slot, []).append(s.title)
    return [f"{t(f'slot.{k}', lang)} {t('sep.clause', lang).join(v)}" for k, v in by_slot.items()]


async def _record_event(repos: Repos, user_id: int, conversation_id: int, kind: str, row: SavedPlanRow) -> None:
    """events に1件（save / unsave）。書けなくても登録・削除は止めない。"""
    await add_event_quietly(
        repos,
        logger,
        "events の書き込みに失敗: %s",
        user_id,
        conversation_id,
        kind,
        {"saved_id": row.id, "snapshot_id": row.snapshot_id},
    )


async def _own_snapshot(repos: Repos, user: UserRow, conversation_id: int, snapshot_id: int) -> SnapshotRow:
    """get_own_snapshot と同じ。ただし他人の会話も SnapshotNotFound にする（routers は 404）。"""
    try:
        return await get_own_snapshot(repos, user, conversation_id, snapshot_id)
    except ConversationNotFound as e:
        raise SnapshotNotFound(snapshot_id) from e


async def save(
    repos: Repos, user: UserRow, conversation_id: int, snapshot_id: int, now: datetime, lang: str = "ja"
) -> SaveResult:
    """snapshot をマイプランへ登録する。同じ内容が登録済みならその行を duplicate=True で返す。

    他人の会話・その会話に無い snapshot は SnapshotNotFound。status が ok でなければ NotSavable。
    """
    snap = await _own_snapshot(repos, user, conversation_id, snapshot_id)
    payload = PlanPayload.model_validate(snap.payload)
    if payload.status != "ok" or payload.date is None:
        raise NotSavable(t("err.not_savable", lang))
    digest = content_hash(payload)
    existing = await repos.find_saved_by_hash(user.id, digest)
    if existing is not None:
        return SaveResult(existing, True)
    # 登録と嗜好の更新は 1 つのトランザクション（登録だけ入って嗜好が古い状態を残さない）
    async with repos.transaction() as tx:
        try:
            row = await tx.save_plan(user.id, snap.conversation_id, snap.id, title_of(payload, lang), digest)
        except ValueError:  # 同時に同じ内容を登録した（一意制約）：先に入った行を返す
            existing = await tx.find_saved_by_hash(user.id, digest)
            if existing is None:
                raise
            return SaveResult(existing, True)
        await tx.lock_preferences(user.id)  # 読む前に取る
        state = merge_state(None, await tx.get_preferences(user.id))
        base = split_state(state)[0]
        data = get_planning_data()
        observations = []
        for slot in _activities(payload):
            if (
                slot.activity_id is None
            ):  # 体験の枠では起きない。None だと value_tags に当たらず、価値は 1 つも観測されない
                continue
            for value in central_values(data, slot.activity_id):
                observe_value(state, value, 2, W_VALUE_SAVE, "inferred", "save", record=False)
                observations.append(value)
        await save_preferences(tx, user.id, base, split_state(state)[0])
    for value in observations:
        await add_event_quietly(
            repos,
            logger,
            "value event write failed: %s",
            user.id,
            row.conversation_id,
            "value_observed",
            {"value": value, "v": 2, "w": W_VALUE_SAVE, "status": "inferred", "source": "save", "snapshot_id": snap.id},
        )
    await _record_event(repos, user.id, row.conversation_id, "save", row)
    return SaveResult(row, False)


async def _view(repos: Repos, row: SavedPlanRow) -> SavedView | None:
    """一覧・詳細の 1 件。snapshot が今のスキーマで読めなければ None（ログには id だけ。本文は出さない）。"""
    snap = await repos.get_snapshot(row.snapshot_id)
    if snap is None:
        return SavedView(row, {})
    try:
        payload = PlanPayload.model_validate(snap.payload).model_dump(mode="json")
    except ValidationError:
        logger.warning("登録済みプラン %s の snapshot %s が今のスキーマで読めない", row.id, row.snapshot_id)
        return None
    payload["snapshot_id"] = row.snapshot_id
    return SavedView(row, payload)


async def list_saved(repos: Repos, user: UserRow) -> list[SavedView]:
    """本人の登録済みプラン（削除済みを除く、新しい順）。読めない snapshot の 1 件は飛ばす。"""
    views = [await _view(repos, r) for r in await repos.list_saved(user.id)]
    return [v for v in views if v is not None]


async def get_saved(repos: Repos, user: UserRow, saved_id: int) -> SavedView | None:
    """本人の登録済みプラン1件。無い・他人・削除済みなら None。snapshot が読めなければ SnapshotNotFound（routers は 404）。"""
    row = await repos.get_saved(saved_id)
    if row is None or row.user_id != user.id or row.deleted_at is not None:
        return None
    view = await _view(repos, row)
    if view is None:
        raise SnapshotNotFound(row.snapshot_id)
    return view


async def delete(repos: Repos, user: UserRow, saved_id: int, now: datetime) -> SavedPlanRow | None:
    """登録を消す（論理削除）。他人・無い id なら None。削除済みをもう一度消しても同じ行を返す（冪等）。"""
    row = await repos.get_saved(saved_id)
    if row is None or row.user_id != user.id:
        return None
    if row.deleted_at is None:
        await repos.delete_saved(row.id, now)
        await _record_event(repos, user.id, row.conversation_id, "unsave", row)
    return row


async def rename(repos: Repos, user: UserRow, saved_id: int, *, title: str | None, restore: bool) -> None:
    """題の変更・復元。他人・無い id は SavedPlanNotFound（削除済みは復元のときだけ通す）。同じ内容の登録があれば復元は DuplicateSavedPlan。"""
    row = await repos.get_saved(saved_id)
    if row is None or row.user_id != user.id or (row.deleted_at is not None and not restore):
        raise SavedPlanNotFound(saved_id)
    if restore:
        existing = await repos.find_saved_by_hash(user.id, row.content_hash)
        if existing is not None and existing.id != saved_id:
            raise DuplicateSavedPlan(saved_id)
    # 復元と題の変更は 1 つのトランザクション（復元だけ入って題が古いままの状態を残さない）
    async with repos.transaction() as tx:
        if restore:
            await tx.restore_saved(saved_id)
        if title is not None:
            await tx.rename_saved(saved_id, title.strip())
