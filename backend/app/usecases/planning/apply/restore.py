"""外した体験を候補に戻す（restore）と、外した体験の一覧を作る。"""

from __future__ import annotations

from datetime import date as Date

from app.schemas.plan import DismissedItem, HistoryEntry, PlanAction, PlanPayload, PlanState
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import HISTORY_MAX, ActionError, ActionResult

REASON_KEYS = ("not_interested", "too_hard", "visited", "none", "booking")
REASON_LABELS = {k: t(f"dismiss.{k}") for k in REASON_KEYS}


def apply_restore(
    state: PlanState,
    action: PlanAction,
    *,
    today: Date,
    data,
    current_area: str | None = None,
    current_slots: dict[str, str] | None = None,
    lang: str = "ja",
) -> ActionResult:
    """外した体験を候補に戻す。嗜好・体力の変化は戻さない（元の state は変えない）。"""
    # apply_action と同じ呼び方にそろえるための引数
    del today, current_area, current_slots
    aid = action.activity_id
    if not aid or all(d.id != aid for d in state.dismissed):
        raise ActionError(t("err.restore", lang))
    st = state.model_copy(deep=True)
    st.dismissed = [d for d in st.dismissed if d.id != aid]
    act = data.activities.get(aid)
    title = act.name(lang) if act is not None else aid
    seq = (st.history[-1].seq + 1) if st.history else 1
    st.history = [*st.history, HistoryEntry(seq=seq, kind="restore", target=aid)][-HISTORY_MAX:]
    return ActionResult(state=st, change_note=t("change.restored", lang, title=title))


def dismissed_items(state: PlanState, data, lang: str = "ja") -> list[DismissedItem]:
    """外した体験の一覧（新しい順）。データに無い ID は出さない。"""
    out: list[DismissedItem] = []
    for d in reversed(state.dismissed):
        act = data.activities.get(d.id)
        if act is None:
            continue
        out.append(
            DismissedItem(
                activity_id=d.id,
                title=act.name(lang),
                reason=d.reason,
                reason_label=t(f"dismiss.{d.reason}", lang) if d.reason in REASON_KEYS else "",
            )
        )
    return out


def attach_dismissed(payload: PlanPayload, data, lang: str = "ja") -> PlanPayload:
    """応答に外した体験の一覧を添える（何度呼んでも同じ）。"""
    payload.dismissed_items = dismissed_items(payload.plan_state, data, lang)
    return payload
