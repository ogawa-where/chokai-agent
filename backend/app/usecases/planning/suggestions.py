"""成立を試してから、利用者の次の言い方を最大二つ選ぶ。"""
from __future__ import annotations

import logging

from app.schemas.plan import PlanAction, PlanPayload, Suggestion
from app.usecases.planning import edits, engine
from app.usecases.planning.context import PlanContext
from app.usecases.planning.edit_parse import EditSpec
from app.usecases.planning.preferences import tag_label

logger = logging.getLogger(__name__)


def _selected_kind(payload, previous):
    if previous is None or not payload.plan_state.history:
        return None
    last = payload.plan_state.history[-1]
    old_seq = max((h.seq for h in previous.plan_state.history), default=0)
    if last.seq <= old_seq:
        return None
    for suggestion in previous.suggestions:
        action = suggestion.action
        if action.kind == 'chip' and last.kind == 'chip' and last.target == action.chip_id:
            return suggestion.kind
        if action.kind == 'edit' and last.kind == 'edit':
            spec = EditSpec.loads(action.value)
            target = f'{spec.op}:{spec.target or ",".join(spec.tags)}'
            if last.target == target:
                return suggestion.kind
    return None


def suggest_next(payload: PlanPayload, previous: PlanPayload | None, now, weather, data, lang='ja') -> list[Suggestion]:
    """例外時も空にする。候補を作るために利用者の状態を変えない。"""
    try:
        return _suggest(payload, previous, now, weather, data, lang)
    except Exception:
        logger.warning('次の一手の候補を作れませんでした', exc_info=True)
        return []


def _suggest(p, previous, now, weather, data, lang):
    if p.status != 'ok' or p.question or p.suggest_new_conversation:
        return []
    if edits.is_edit_turn(p) and p.plan_state.history[-1].reason != 'applied':
        return []
    skipped = _selected_kind(p, previous)
    chips = {c.id for c in p.chips}
    out = []

    def add(kind, ja, en, action):
        if kind != skipped and kind not in {x.kind for x in out} and len(out) < 2:
            out.append(Suggestion(kind=kind, label=en if lang == 'en' else ja, action=action))

    def chip(kind, chip_id, ja, en):
        if chip_id in chips:
            add(kind, ja, en, PlanAction(kind='chip', chip_id=chip_id))

    if p.mode == 'fair':
        chip('rain_mode', 'rain_mode', '雨でも楽しめる案にしたい', 'Make a plan I can enjoy in the rain')
    if len(out) == 2:
        return out
    ctx = PlanContext.build(data, p.plan_state, now, weather)
    activities = [s for s in p.slots if s.activity_id]
    present = {tag for s in activities for tag in (data.activities[s.activity_id].primary_tag, data.activities[s.activity_id].secondary_tag)}
    # 空きの長い時間帯から試す。試し組みでは今の体験と帰着の上限を保つ。
    def occupied(period):
        return sum(edits.minutes(s.end)-edits.minutes(s.start) for s in p.slots if s.kind != 'free' and s.slot == period)
    periods = sorted(('morning', 'afternoon'), key=lambda x: (occupied(x), x != 'afternoon'))

    def verified(spec):
        st = edits._prepare(spec, p.plan_state, p, data)
        candidate = engine.plan(st, now, weather, data=data, lang=lang)
        return edits._satisfied(spec, p, candidate, data)

    for tag, interest in p.plan_state.interests.items():
        if len(out) >= 2 or any(x.kind == 'add_tag' for x in out):
            break
        if skipped == 'add_tag' or interest.mean <= 0 or interest.avoid or tag in present:
            continue
        if p.plan_state.chosen_values and not any(
                tag in (a.primary_tag, a.secondary_tag) and any(data.value_tags.get(a.id, {}).get(v, 0) > 0 for v in p.plan_state.chosen_values)
                for a in data.activities.values()):
            continue
        for period in periods:
            spec = EditSpec(op='add_one', tags=[tag], when=period)
            if verified(spec):
                label = tag_label(data, tag, lang)
                add('add_tag', f'{"午前" if period == "morning" else "午後"}に{label}を入れたい', f'Add {label} in the {period}', PlanAction(kind='edit', value=spec.dumps()))
                break
    if len(out) < 2 and skipped != 'add_one' and p.return_leg and ctx.base_end-edits.minutes(p.return_leg.time) >= 90:
        for period in periods:
            spec = EditSpec(op='add_one', when=period)
            if verified(spec):
                add('add_one', 'もう1か所寄りたい', 'Visit one more place', PlanAction(kind='edit', value=spec.dumps()))
                break
    travel = sum(s.travel_minutes or 0 for s in p.slots) + (p.departure.travel_minutes or 0 if p.departure else 0) + (p.return_leg.travel_minutes if p.return_leg else 0)
    if len(activities) >= 3 or p.plan_state.conditions.effort.value != 'easy' and travel >= 90:
        chip('slower', 'easier', 'もっとゆっくりにしたい', 'Take things more slowly')
    chip('other_area', 'other_area', '別の地域も見たい', 'Explore another area')
    return out


async def attach_suggestions(payload, previous, now, settings, lang='ja'):
    """保存する直前に付ける。気象は既存のキャッシュを共有する。"""
    payload.suggestions = []
    if payload.status != 'ok' or payload.question:
        return
    try:
        from app.crud.activity_store import get_planning_data
        from app.crud.jma_client import fetch_weather_context
        weather = await fetch_weather_context(settings=settings)
        payload.suggestions = suggest_next(payload, previous, now, weather, get_planning_data(settings), lang)
    except Exception:
        logger.warning('次の一手の候補を付けられませんでした', exc_info=True)
