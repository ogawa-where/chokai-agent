"""計画52：表示中の行程をコードで検証して直す共通の入口。"""
from __future__ import annotations

import re
import logging
import unicodedata
from datetime import datetime
from typing import Literal, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.plan import PlanPayload, PlanState, PlanAction, Question, QuestionOption
from app.usecases.planning.edit_parse import EditSpec, EditContext, _mentions, _tags, parse_edit, resolve_reference
from app.usecases.planning.edits import activities, _prepare, _satisfied, run_edit, describe_change, push_edit, EditOutcome, clock, title

if TYPE_CHECKING:
    from app.usecases.plan_day import PlanTurn
    from app.core.settings import Settings

OpName = Literal['add', 'remove', 'replace', 'move', 'set_start', 'set_end', 'extend_evening', 'more', 'fewer', 'set_lunch', 'keep_only']


class PlanEditOp(BaseModel):
    op: OpName
    target: str | None = None
    with_: str | None = Field(None, alias='with')
    kind: str | None = None
    when: Literal['morning', 'afternoon', 'evening'] | None = None
    time: str | None = None
    count: int | None = Field(None, ge=1, le=3)
    model_config = ConfigDict(populate_by_name=True)


class PlanEditResult(BaseModel):
    status: Literal['applied', 'partial', 'offered', 'refused', 'unchanged']
    applied: list[str] = Field(default_factory=list)
    not_applied: list[dict] = Field(default_factory=list)
    reply: str
    changed: bool


def compact_edit_reply(reply, lang):
    """変更の文だけを結び、理由や部分成立の文は独立させる。"""
    if lang == 'ja':
        reply = re.sub(r'^(帰りを[0-9:]+ごろまで)延ばしました。(?=[^。]+を入れました。)', r'\1延ばして、', reply)
    else:
        reply = re.sub(r'^(Extended your return to around [0-9:]+)\. Added ', r'\1 and added ', reply)
    sentences = [s.strip() for s in re.split(r'(?<=[。？])|(?<=[.!?])\s+', reply.strip()) if s.strip()]
    questions = [s for s in sentences if s.endswith(('?', '？'))]
    statements = [s for s in sentences if not s.endswith(('?', '？'))][:3 - bool(questions)]
    return (' ' if lang == 'en' else '').join(statements + questions[-1:])


def _context(shown, turn):
    return EditContext(shown_ids=list(activities(shown)), shown_titles={a: s.title for a, s in activities(shown).items()}, prev_assistant=turn.prev_assistant, prev_user=turn.prev_user)


def _reply_key(text):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text).casefold())


def distinct_edit_reply(text, previous, lang='ja'):
    """最終表示文で比較する。句読点や空白だけが違う返答も反復とみなす。"""
    if previous and _reply_key(text) == _reply_key(previous):
        return ('Changing the departure time or choosing another area may help; the current plan stays while you choose.' if lang == 'en' else '出発時刻や地域を変える方法があります。選び直す間は今のプランを残します。')
    return text


def _consent(text):
    return bool(re.search(r'(?:帰る?|帰り[がは]?)?遅くなって(?:も)?(?:良い|いい|大丈夫|構わない)|暗くなっても(?:平気|大丈夫|いい)|夜まで|遅くなっても|延ばして|伸ばして|(?:stay )?out late|don.t mind (?:being|getting back) late|late is fine|(?:getting |get )back (?:late|later) is (?:okay|ok|fine)|(?:fine|okay|ok) if we get back later|extend', text, re.I))


def _from_spec(spec):
    return PlanEditOp(op={'add_one': 'more', 'extend': 'extend_evening', 'shorten': 'set_end', 'keep': 'keep_only', 'lunch': 'set_lunch'}.get(spec.op, spec.op), target=','.join(spec.keep) if spec.op in ('keep', 'extend') and spec.keep else spec.target, with_=spec.with_id, kind=','.join(spec.tags) or None, when=spec.when if spec.when != 'any' else None, time=clock(spec.until) if spec.until is not None else None)


def ops_from_text(user_text: str, turn: PlanTurn) -> list[PlanEditOp]:
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning.dates import parse_time_text, sun_times
    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != 'ok':
        return []
    data = get_planning_data()
    text = user_text.casefold()
    out = []
    if re.search(r'減ら|少なく|絞って|多すぎる|ゆとりを|ゆったりにしたい|詰まっている|詰め込みすぎ|\bfewer\b|cut (?:down )?(?:the number of (?:places|stops)|a bit|back)|a bit less|drop one|trim the plan|make it (?:lighter|less packed)|too many places|scale back', text):
        out.append(PlanEditOp(op='fewer'))
    if re.search(r'もっと(?:いっぱい|たくさん|色々|多く|.*行きたい)|行き先を増や|回りたい|more (?:places|stops|destinations)|squeeze in (?:a couple )?more|visit more', text):
        out.append(PlanEditOp(op='more', count=2 if re.search(r'いっぱい|たくさん|a couple', text) else 1))
    if _consent(text):
        out.insert(0, PlanEditOp(op='extend_evening'))
    if re.search(r'(?:昼食|お昼).*(?:考えて|どこで食べる[？?]|決めて|景色のいいところで)|lunch spot please', text):
        out.append(PlanEditOp(op='set_lunch'))
    if re.search(r'work in.*(?:sea|coast)|海の近くも寄りたい', text):
        out.append(PlanEditOp(op='add', kind='sea'))
    if re.search(r'見送って.*代わりに', text):
        skipped = re.split(r'は?今回は見送って', text)[0]
        named = _mentions(skipped, data, _context(shown, turn))
        target = next((a for a in named if a in activities(shown)), None)
        if not target and re.search(r'馬|horse', skipped, re.I):
            target = next((a for a in activities(shown) if '馬' in data.activities[a].title), None)
        if target:
            out.append(PlanEditOp(op='replace', target=target, kind='other'))
    ordinal = re.search(r'swap the (first|second|third) stop.*indoors', text)
    if ordinal:
        out.append(PlanEditOp(op='replace', target=str(('first', 'second', 'third').index(ordinal[1]) + 1), kind='indoor'))
    parsed = parse_time_text(text, sun_times(shown.date)) if shown.date else None
    if parsed and re.search(r'出発|出たい|から|\b(?:start|leave|depart|around)\b', text):
        out.insert(0, PlanEditOp(op='set_start', time=user_text))
    elif parsed and re.search(r'帰りたい|まで|\b(?:until|back by|end)\b', text):
        out.insert(0, PlanEditOp(op='set_end', time=user_text))
    # 複数の名指し操作は節ごとに読み、種類と時間帯は既存の辞書を使う。
    for clause in re.split(r'[。;；]|(?<=外して)[、 ]*|(?:、|,|\band\b)(?=\s*(?:remove|add|move|replace|keep))', text):
        spec = None if out and any(o.kind in ('sea', 'other', 'indoor') for o in out) else parse_edit(clause, _context(shown, turn), data, turn.lang)
        if spec is None and any(o.op == 'remove' for o in out) and _tags(clause) and re.search(r'[123１２３]つ|[123１２３]か所|足して|追加', clause):
            count = re.search(r'[123１２３]', clause)
            out.append(PlanEditOp(op='add', kind=','.join(_tags(clause)), count=int(count.group()) if count else 1))
        if spec and not (spec.op in ('extend', 'shorten', 'add_one') and any(o.op in ('more', 'extend_evening', 'set_start', 'set_end') for o in out)):
            op = _from_spec(spec)
            if op not in out:
                out.append(op)
    if not out:
        from app.usecases.plan_day import _day_shape_actions, _looks_like_time_proposal
        if parsed and _looks_like_time_proposal(user_text, sun_times(shown.date)):
            out.append(PlanEditOp(op='set_start' if parsed[0] is not None else 'set_end', time=user_text))
        for key, value in _day_shape_actions(user_text, data, shown.plan_state, {f'{s.slot}#{i}': a for i, (a, s) in enumerate(activities(shown).items())}):
            if key.startswith('count_'):
                when = key[6:] if key[6:] in ('morning', 'afternoon') else None
                current = sum(not when or s.slot == when for s in activities(shown).values())
                delta = 1 if value == '+1' else -1 if value == '-1' else int(value) - current
                if delta:
                    out.append(PlanEditOp(op='more' if delta > 0 else 'fewer', count=min(3, abs(delta)), when=when))
    return out


def run_plan_edit(ops: list[PlanEditOp], turn: PlanTurn, settings: Settings | None = None, *, user_text: str = '') -> PlanPayload:
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning.engine import plan
    from app.usecases.planning.dates import JST, parse_time_text, sun_times
    from app.usecases.plan_day import Applied, PlanDayArgs, _apply_time_texts
    from app.usecases.planning.preferences import apply_action
    from app.usecases.planning.context import PlanContext
    from app.schemas.weather import WeatherContext

    shown = turn.latest or turn.plan_payload
    if shown is None:
        raise ValueError('A shown plan is required')
    data = get_planning_data(settings) if settings else get_planning_data()
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    weather = turn.weather or WeatherContext(fetched_at=now)
    text = user_text or turn.user_text
    read_ops = ops_from_text(text, turn)
    if read_ops and ops and read_ops != ops:
        logging.getLogger(__name__).info('edit_plan readers=%s llm=%s', read_ops, ops)
    ops = read_ops or ops
    ops = [PlanEditOp(op='set_lunch', target='packed' if o.op == 'remove' else o.with_) if o.target == 'L' and o.op in ('remove', 'replace') else o for o in ops]
    st = turn.current_state().model_copy(deep=True)
    old = activities(shown)
    if re.search(r'ゆったり|詰まっている', text):
        st.day.pace = 'slow'
    st.day.edit_area = shown.area.id if shown.area else None
    ctx = _context(shown, turn)
    lang = turn.lang
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    if lunch:
        st.day.lunch_spot = lunch.spot_id
    if st.day.edit_protected is None:
        st.day.edit_protected = list(set(st.day.include) | set(st.pinned.values()) | {a for a, s in old.items() if s.pinned})
    included = {a: 'any' for a in old}
    specs, valid, failures, time_notes = [], [], [], []
    consent = ('移しましょうか？' in turn.prev_assistant or 'Shall I move it to the evening?' in turn.prev_assistant) and bool(re.search(r'はい|yes', text, re.I)) or _consent(text) or any(o.op in ('extend_evening', 'set_end') for o in ops)

    def resolve(value, allow_kind=False):
        if not value:
            return None
        if value in data.activities:
            return value
        if value.isdigit():
            return list(old)[int(value)-1] if 0 < int(value) <= len(old) else None
        names = _mentions(value, data, ctx)
        if not names and allow_kind:
            tags = _tags(value)
            if tags:
                return next((a for a in old if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)), None)
        return names[0] if names else resolve_reference(value, ctx, data) if re.search(r'そこ|there|that|it', value) else None

    # 時刻を先に変更し、内容はまとめて一度だけ組む。
    for op in sorted(ops, key=lambda o: o.op not in ('set_start', 'set_end', 'extend_evening')):
        tags = [x for x in (op.kind or '').split(',') if x in ('mountain', 'wetland_forest', 'water', 'faith_history', 'food', 'onsen', 'snow', 'drive_cycle')] or _tags(op.kind or '')
        target = resolve(op.target, allow_kind=True)
        if op.op in ('add', 'replace') and (op.kind in ('sea', 'other', 'indoor') or op.kind and re.search(r'屋内|室内|\bindoor(?:s)?\b', op.kind, re.I)):
            # 海沿い・屋内などの施設属性は、実際に入る候補のIDへ解決する。
            from app.usecases.planning.travel import travel_minutes
            anchor = next((data.activities[a].first_site for a in old), None)
            candidates = sorted(data.activities.values(), key=lambda a: travel_minutes(data, anchor, a.first_site)[0] if anchor else 0)
            matching = []
            for activity in candidates:
                if activity.id in old:
                    continue
                if op.kind == 'sea':
                    if data.site_of(activity).zone != 'coast':
                        continue
                elif op.kind != 'other' and activity.indoor_outdoor != 'indoor':
                    continue
                matching.append(activity)
                trial_spec = EditSpec(op=op.op, target=target if op.op == 'replace' else activity.id, with_id=activity.id if op.op == 'replace' else None)
                trial = _prepare(trial_spec, st, shown, data)
                if op.kind == 'sea':
                    trial.day.edit_area = data.site_of(activity).area
                candidate = plan(trial, now, weather, data=data, lang=lang)
                if _satisfied(trial_spec, shown, candidate, data):
                    op = op.model_copy(update={'kind': None, 'with_': activity.id} if op.op == 'replace' else {'kind': None, 'target': activity.id})
                    target = resolve(op.target)
                    st.day.edit_area = trial.day.edit_area
                    break
            else:
                if op.kind == 'sea' and matching:
                    # 入らない場合も海沿いの名指し操作として扱い、成立を確認した代案だけを示す。
                    activity = matching[0]
                    op = op.model_copy(update={'kind': None, 'target': activity.id})
                    target = activity.id
                    st.day.edit_area = data.site_of(activity).area
                else:
                    failures.append({'op': op.op, 'reason': 'no_matching_place'})
                    continue
        if op.kind and not tags and op.op in ('add', 'more', 'replace'):
            failures.append({'op': op.op, 'reason': 'unresolved_kind'})
            continue
        if op.op == 'move' and not op.when:
            failures.append({'op': op.op, 'reason': 'missing_period'})
            continue
        if op.op == 'replace' and not resolve(op.with_) and not (_tags(op.with_ or '') or tags):
            failures.append({'op': op.op, 'reason': 'unresolved_replacement'})
            continue
        spec = None
        if op.op in ('set_start', 'set_end') or op.op == 'extend_evening' and op.time:
            key = 'start' if op.op == 'set_start' else 'end'
            applied = Applied(state=st)
            def act(k, value):
                nonlocal st
                if k == 'end_time' and consent:
                    st.day.evening_until = min(value, 1290)
                try:
                    st = apply_action(st, PlanAction(kind='set_condition', key=k, value=value), today=now.date(), data=data, current_area=shown.area.id if shown.area else None, current_slots={}).state
                    if k == 'end_time' and consent:
                        st.conditions.end_time.value = min(value, 1290)
                    applied.state = st
                    return True
                except ValueError:
                    return False
            time_phrase = op.time or text
            resolved_time = parse_time_text(time_phrase, sun_times(st.conditions.visit_date.value or now.date()))
            if key == 'end' and resolved_time and resolved_time[1] is None and resolved_time[0] is not None:
                time_phrase = 'until ' + clock(resolved_time[0])
            _apply_time_texts(PlanDayArgs(**{key + '_text': time_phrase}), applied, now.date(), now.hour*60+now.minute, act, lang=lang)
            value = getattr(st.conditions, key + '_time').value
            if value is None or value == getattr(shown.plan_state.conditions, key + '_time').value:
                failures.append({'op': op.op, 'reason': 'unresolved_or_unchanged_time'})
                continue
            if op.op == 'extend_evening' and op.target:
                included = {a: 'any' for a in op.target.split(',') if a in data.activities}
            if key == 'end':
                st.day.evening_until = value if value > PlanContext.build(data, st, now, weather).base_end else None
            time_notes.append((f'Set departure to {clock(value)}.' if key == 'start' else f'Set return to {clock(value)}.') if lang == 'en' else (f'出発を{clock(value)}にしました。' if key == 'start' else f'帰りを{clock(value)}までにしました。'))
        elif op.op == 'extend_evening':
            if any(x.op == 'more' for x in ops):
                valid.append(op)
                continue
            spec = EditSpec(op='add_one')
        elif op.op == 'fewer' and len(old) == 1:
            aid = next(iter(old))
            activity = data.activities[aid]
            if activity.dmin and activity.dmax and activity.dmin < activity.dmax and aid not in st.day.short_activities:
                spec = EditSpec(op='shorten', target=aid)
            else:
                failures.append({'op': op.op, 'reason': 'single_stop'})
                continue
        elif op.op == 'fewer':
            protected = set(st.day.edit_protected or []) | set(st.pinned.values())
            removable = sorted(old, key=lambda a: (a in protected, -int(old[a].start.replace(':', ''))))
            removable = [a for a in removable if (a not in protected or len(old) == 1) and (not op.when or old[a].slot == op.when)][:(op.count or 1)]
            if not removable:
                failures.append({'op': op.op, 'reason': 'pinned'})
                continue
            for aid in removable:
                included.pop(aid, None)
            spec = EditSpec(op='keep', keep=list(included))
        elif op.op == 'keep_only':
            keep = [resolve(v.strip(), allow_kind=True) for v in (op.target or '').split(',')]
            keep = [a for a in keep if a]
            if keep:
                included = {a: 'any' for a in keep}
                spec = EditSpec(op='keep', keep=keep)
        elif op.op == 'more' or op.op == 'add' and not target and tags:
            spec = EditSpec(op='add_one', tags=tags, when=op.when)
        elif op.op in ('add', 'remove', 'replace', 'move') and target:
            spec = EditSpec(op=op.op, target=target, with_id=resolve(op.with_), tags=_tags(op.with_ or '') or tags, when=op.when)
            if op.op in ('remove', 'replace'):
                included.pop(target, None)
            if op.op in ('add', 'move'):
                included[target] = op.when or 'any'
            if spec.with_id:
                included[spec.with_id] = 'any'
                st.day.edit_protected.append(spec.with_id)
            if op.op == 'add':
                st.day.edit_protected.append(target)
        elif op.op == 'set_lunch':
            spot = lunch.spot_id if op.target == 'L' and lunch else op.target if op.target in data.lunch_spots else None
            if not spot and op.target:
                spot = next((x.id for x in data.lunch_spots.values() if any(op.target.casefold() in name.casefold() for name in x.name.values())), None)
            if op.target and op.target != 'packed' and not spot:
                failures.append({'op': op.op, 'reason': 'unresolved_lunch'})
                continue
            if op.target == 'packed':
                st.day.lunch_packed = True
                st.day.lunch_spot = None
            if spot:
                st.day.lunch_spot = spot
            elif not lunch:
                st.day.lunch_search_extra = 30
            valid.append(op)
            continue
        if spec:
            prepared = _prepare(spec, st, shown, data)
            st = prepared
            if spec.op == 'add_one' and (op.count or 1) > 1:
                for _ in range((op.count or 1) - 1):
                    st = _prepare(spec, st, shown, data)
            if spec.op == 'keep':
                included = dict(st.day.include)
            specs.append((op, spec))
        elif op.op not in ('set_start', 'set_end', 'extend_evening'):
            failures.append({'op': op.op, 'reason': 'unresolved_target'})
            continue
        valid.append(op)
    if not valid and ops and (fallback := ops_from_text(text, turn)) and fallback != ops:
        return run_plan_edit(fallback, turn, settings, user_text=text)
    st.day.include = included
    requested_removals = set(old) - set(included)
    if any(o.op in ('fewer', 'remove', 'keep_only') for o in valid) and not any(o.op in ('more', 'add') for o in valid):
        st.day.counts = {p: sum(old[a].slot == p for a in included if a in old) for p in ('morning', 'afternoon')}
        st.day.addon = None
    result = plan(st, now, weather, data=data, lang=lang) if valid else shown.model_copy(deep=True)
    time_removals = set()
    if time_notes and (result.status != 'ok' or not activities(result) or not set(included) <= set(activities(result))):
        # 時間に収まる利用者の選択を優先し、外れたものは却下にしない。
        from itertools import combinations
        chosen = set(st.pinned.values()) | set(st.day.edit_protected or [])
        priorities = sorted(included, key=lambda a: a not in chosen)
        rebuilt = None
        subsets = [kept for size in range(len(priorities), -1, -1) for kept in combinations(priorities, size)]
        subsets.sort(key=lambda kept: (-len(set(kept) & chosen), -len(kept)))
        for kept in subsets:
            for area in (shown.area.id if shown.area else None, None):
                trial = st.model_copy(deep=True)
                trial.day.include = {a: included[a] for a in kept}
                trial.pinned = {p: a for p, a in trial.pinned.items() if a in kept}
                trial.day.counts = {}
                trial.day.edit_area = area
                candidate = plan(trial, now, weather, data=data, lang=lang)
                if candidate.status == 'ok' and activities(candidate) and set(kept) <= set(activities(candidate)):
                    rebuilt = candidate
                    break
            if rebuilt:
                break
        if rebuilt:
            result = rebuilt
            time_removals = set(old) - set(activities(result))
    if result.status != 'ok' and time_notes:
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in sorted(included, key=lambda a: (a in protected, -int(old[a].start.replace(':', '')) if a in old else 0)):
            if aid in protected:
                continue
            st.day.include.pop(aid, None)
            result = plan(st, now, weather, data=data, lang=lang)
            if result.status == 'ok':
                break
    options = []
    refusal_text = ''
    lunch_requested = any(o.op == 'set_lunch' for o in valid)
    scenic_lunch = lunch_requested and bool(re.search(r'景色|scenic|view', text, re.I))
    if lunch_requested:
        from app.usecases.planning.travel import travel_minutes
        anchor = next((data.activities[a].first_site for a in old), None)
        ranked = sorted(data.lunch_spots.values(), key=lambda x: travel_minutes(data, anchor, x.site_id)[0] if anchor else 0)
        if scenic_lunch:
            ranked = [x for x in ranked if x.value_tags.get('view', 0) or re.search(r'景色|眺|展望|海|view|scen', str(x.experience), re.I)]
        current_scenic = scenic_lunch and lunch and any(x.id == lunch.spot_id for x in ranked)
        for spot in ranked:
            if lunch and spot.id == lunch.spot_id:
                continue
            trial = st.model_copy(deep=True)
            trial.day.lunch_spot = spot.id
            trial.day.lunch_search_extra = 30
            candidate = plan(trial, now, weather, data=data, lang=lang)
            found = next((s.lunch for s in candidate.slots if s.lunch and s.lunch.spot_id == spot.id), None)
            from app.usecases.planning.lunch import on_route
            if candidate.status != 'ok' or not found or not set(included) <= set(activities(candidate)) or not on_route(candidate, spot, PlanContext.build(data, trial, now, weather)):
                continue
            options.append((found.name or spot.id, EditSpec(op='lunch', target=spot.id)))
            if (scenic_lunch and not current_scenic and len(options) == 1
                    or not lunch and not any(s.lunch and s.lunch.spot_id for s in result.slots)):
                result = candidate
            if len(options) >= 2:
                break
        if not options:
            options.append(('Bring a packed lunch' if lang == 'en' else 'お弁当を持っていく', EditSpec(op='lunch', target='packed')))
    if lunch_requested and not specs and not time_notes:
        selected_lunch = next((s.lunch for s in result.slots if s.lunch and (s.lunch.spot_id or s.lunch.packed)), None)
        explicit_lunch = next((o for o in valid if o.op == 'set_lunch' and o.target), None)
        if not selected_lunch or lunch and not explicit_lunch and (not scenic_lunch or current_scenic):
            result = shown.model_copy(deep=True)
    baseline = shown.model_copy(deep=True)
    baseline.slots = [s for s in baseline.slots if not s.activity_id or s.activity_id in included]
    def base_for(spec):
        return baseline if spec.op in ('add', 'add_one', 'move', 'extend', 'shorten') else shown
    def satisfied(spec, after):
        return _satisfied(spec, base_for(spec), after, data)
    # 複数追加は、昼に一つ入っただけでも残りを同意済みの夕方まで試す。
    requested_more = sum(o.count or 1 for o in valid if o.op == 'more')
    if consent and requested_more and len(activities(result)) < len(activities(baseline)) + requested_more:
        trial = st.model_copy(deep=True)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = plan(trial, now, weather, data=data, lang=lang)
        if (candidate.status == 'ok' and set(activities(baseline)) <= set(activities(candidate))
                and len(activities(candidate)) > len(activities(result)) and candidate.return_leg):
            h, m = map(int, candidate.return_leg.time.split(':'))
            until = ((h * 60 + m + 9) // 10) * 10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            verified = plan(trial, now, weather, data=data, lang=lang)
            if verified.status == 'ok' and set(activities(candidate)) <= set(activities(verified)):
                result = verified
    # 追加が入らなければ既存の延長試行を使う。同意がある場合だけ自動で採用する。
    for op, spec in specs:
        if spec.op in ('add_one', 'add', 'move') and (not satisfied(spec, result) or spec.op == 'add' and spec.target in old):
            outcome = run_edit(spec, st, base_for(spec), now, weather, data, lang)
            options = outcome.options
            refusal_text = re.sub(r'\.([A-Z])', r'. \1', outcome.text) if lang == 'en' else outcome.text
            extension = next((s for _, s in options if s and s.op == 'extend'), None)
            if consent and extension:
                outcome = run_edit(extension, st, base_for(spec), now, weather, data, lang)
            candidate = outcome.payload
            if all(satisfied(other, candidate) for _, other in specs if other.op != 'add_one'):
                result = candidate
        if not satisfied(spec, result) or spec.op == 'add_one' and len(activities(result)) - len(activities(baseline)) < (op.count or 1):
            failures.append({'op': op.op, 'reason': 'time_window_or_gate'})
    from app.usecases.planning.edits import guard_rebuild
    guarded = guard_rebuild(shown, result, st, now, weather, data, lang, allowed_removals=requested_removals | time_removals)
    if guarded:
        result = guarded.payload
        refusal_text = guarded.text
        options = guarded.options
        failures += [{'op': o.op, 'reason': 'no_feasible_plan'} for o in valid]
    if result.status != 'ok' or shown.area and result.area and shown.area.id != result.area.id and not time_notes:
        result = shown.model_copy(deep=True)
        failures += [{'op': o.op, 'reason': 'no_feasible_plan'} for o in valid]
    if lunch and result.status == 'ok' and not any(s.lunch and s.lunch.spot_id for s in result.slots):
        # 元のお昼だけが営業時間・移動に合わなくなったら、体験を保持して近くを探す。
        alternate = result.plan_state.model_copy(deep=True)
        alternate.day.lunch_spot = None
        alternate.day.lunch_search_extra = 30
        candidate = plan(alternate, now, weather, data=data, lang=lang)
        if candidate.status == 'ok' and set(activities(result)) <= set(activities(candidate)) and any(s.lunch and s.lunch.spot_id for s in candidate.slots):
            result = candidate
    changed = [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in result.slots] != [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in shown.slots] or result.plan_state.conditions != shown.plan_state.conditions
    if lang == 'en':
        reply = '; '.join(n.rstrip('.') for n in time_notes) + ('.' if time_notes else '')
    else:
        reply = '、'.join([*(n.removesuffix('しました。') for n in time_notes[:-1]), *time_notes[-1:]])
    if changed:
        shortened = next((spec.target for _, spec in specs if spec.op == 'shorten' and spec.target in activities(result)), None)
        if shortened:
            slot = activities(result)[shortened]
            reply += (f'Shortened {title(slot, data, lang)} to {data.activities[shortened].dmin} minutes.' if lang == 'en' else f'{title(slot, data, lang)}を{data.activities[shortened].dmin}分の短いコースにしました。')
        elif set(activities(result)) != set(old) or not time_notes and not lunch_requested:
            reply += (' ' if reply and lang == 'en' else '') + describe_change(shown, result, data, lang, 'remove' if any(o.op in ('remove', 'fewer') for o in valid) else 'time' if time_notes else None)
        if time_notes and set(activities(result)) == set(old):
            reply += (f' {"The stop stays" if len(old) == 1 else "Both stops stay" if len(old) == 2 else f"All {len(old)} stops stay"}, returning at {result.return_leg.time}.' if lang == 'en' else f'{len(old)}か所はそのままで、帰着は{result.return_leg.time}です。') if result.return_leg else ''
        if result.plan_state.day.evening_until and result.plan_state.day.evening_until != shown.plan_state.day.evening_until and not any(o.op == 'set_end' or o.op == 'extend_evening' and o.time for o in valid):
            until = result.return_leg.time if result.return_leg else clock(result.plan_state.day.evening_until)
            reply = re.sub(r'（帰着 [0-9:]+）| \(back at [0-9:]+\)', '', reply)
            reply = (f'Extended your return to around {until}. ' if lang == 'en' else f'帰りを{until}ごろまで延ばしました。') + reply
        new_lunch = next((s.lunch for s in result.slots if s.lunch and s.lunch.spot_id), None)
        if lunch and new_lunch and lunch.spot_id == new_lunch.spot_id and any(o.op in ('fewer', 'remove', 'set_lunch') for o in valid):
            reply += f' Lunch stays at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}.' if lang == 'en' else f'お昼は{lunch.name}のままです。'
        elif lunch and new_lunch and lunch.spot_id != new_lunch.spot_id:
            reply += f' Lunch moved to {new_lunch.name} to fit the route and opening hours.' if lang == 'en' else f'お昼は移動と営業時間に合う{new_lunch.name}に替えました。'
        elif new_lunch and any(o.op == 'set_lunch' for o in valid):
            reply += f' Lunch is at {new_lunch.name}, along your route.' if lang == 'en' else f'お昼を{new_lunch.name}にしました（行程の途中で寄れます）。'
        if lunch_requested and any(s.lunch and s.lunch.packed for s in result.slots) and not new_lunch:
            reply += ' Lunch will be a packed lunch.' if lang == 'en' else 'お昼はお弁当を持っていく形にしました。'
        evening = [title(s, data, lang) for s in result.slots if s.activity_id and s.after_sunset]
        if evening:
            for name in evening:
                if name in reply:
                    reply = reply.replace(name, name + (' (indoors, after sunset)' if lang == 'en' else '（屋内・日の入り後）'), 1)
            if not any(name in reply for name in evening):
                reply += ' After sunset: ' + ', '.join(evening) + ' (indoors).' if lang == 'en' else '日の入り後の' + 'と'.join(evening) + 'は屋内です。'
        if failures:
            context = PlanContext.build(data, result.plan_state, now, weather)
            added = len(set(activities(result)) - set(old))
            from app.usecases.planning.gates import evening_ok, evaluate
            remaining = [a for a in data.activities.values() if a.id not in activities(result) and (not result.area or data.site_of(a).area == result.area.id)]
            night = [a for a in remaining if not evaluate(a, context, rain_mode=result.mode == 'rain').block and evening_ok(a, context, context.base_end, context.base_end + (a.dmin or 60))]
            dismissed_night = [data.activities[d.id] for d in result.plan_state.dismissed if d.id in data.activities and evening_ok(data.activities[d.id], context, context.base_end, context.base_end + (data.activities[d.id].dmin or 60))]
            if consent and dismissed_night:
                from app.usecases.planning.edits import _Named
                for activity in dismissed_night[:2]:
                    restore = EditSpec(op='add', target=activity.id)
                    trial = _prepare(restore, result.plan_state, result, data)
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = plan(trial, now, weather, data=data, lang=lang)
                    if candidate.status != 'ok' or not set(activities(result)) < set(activities(candidate)) or not _satisfied(restore, result, candidate, data):
                        continue
                    name = title(_Named(activity.id, activity.title), data, lang)
                    arrival = candidate.return_leg.time if candidate.return_leg else clock(trial.day.evening_until)
                    # 確かめた延長時間を操作にも保存する。
                    restore = EditSpec(op='extend', keep=list(activities(candidate)), until=int(arrival.split(':')[0]) * 60 + int(arrival.split(':')[1]))
                    reply = reply.replace('ごろまで延ばしました。', 'ごろまで延ばして、')
                    reply = re.sub(r'^(Extended your return to around [0-9:]+)\. ([A-Z])', lambda m: m[1] + ' and ' + m[2].lower(), reply)
                    options = [(f'Restore {name}' if lang == 'en' else name + 'を戻す', restore)]
                    result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=options[0][0], action=PlanAction(kind='edit', value=restore.dumps()))])
                    reply += (f' One more stop fits if you restore the removed {name} in the evening (back around {arrival}); restore it?' if lang == 'en' else f'もう1か所は、先ほど外した{name}を夕方に戻せば入ります（帰着 {arrival}ごろ）。戻しますか？')
                    break
            elif consent and not night:
                reply += (f' Only {added} ' + ('stop' if added == 1 else 'stops') + f' could be added: no other nearby indoor venue is open after sunset ({clock(context.sun.sunset)}).' if lang == 'en' else f'日の入り（{clock(context.sun.sunset)}）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは{added}か所です。')
            else:
                reply += (f' Only {added} ' + ('stop' if added == 1 else 'stops') + f' could be added within {clock(context.start)}–{clock(context.end)}, including travel and opening hours.' if lang == 'en' else f'移動と営業時間を含めると{clock(context.start)}〜{clock(context.end)}に足せたのは{added}か所です。')
    else:
        reply = ('The current stops already fill the available time. Choose an alternative below.' if lang == 'en' else '今の時間と条件では、この直しを入れられません。下の候補から選べます。')
        if refusal_text:
            reply = refusal_text + (' Choose an option below.' if lang == 'en' else '下の候補から選べます。')
        if any(o.op == 'set_lunch' for o in valid):
            reply = (f'Lunch is already at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}.' if lang == 'en' else f'お昼は{lunch.name}です。') if lunch else ('No reachable lunch spot is open in this window. You can bring a packed lunch.' if lang == 'en' else 'この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。')
        if lunch_requested and lunch:
            spot = data.lunch_spots[lunch.spot_id]
            name = spot.name.get(lang, lunch.name)
            reason = spot.experience.get(lang, '')
            reason = (reason or '').strip().rstrip('。.')
            reply = (f'Lunch stays at {name}' + (f' ({reason})' if reason else '') + '.' if lang == 'en' else f'お昼は{name}のままです' + (f'（{reason}）' if reason else '') + '。')
        if lunch_requested and not any(spec and spec.target != 'packed' for _, spec in options):
            reply += (' No other reachable experience lunch spot was found nearby; you can bring a packed lunch.' if lang == 'en' else 'この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。')
        result = shown.model_copy(deep=True)
        result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=s.dumps()) if s else PlanAction(kind='skip_question', key='edit')) for label, s in options] or [QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))])
    if lunch_requested and options and not result.question:
        result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=spec.dumps())) for label, spec in options if spec])
    if not changed and result.question and all(x.action.kind == 'skip_question' for x in result.question.options) and len(old) > 1 and not any(o.op in ('more', 'add') for o in valid):
        # 何も変えられないときも、実際に成立した最小の削除案を一つ示す。
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in reversed(old):
            if aid in protected:
                continue
            alternative = EditSpec(op='remove', target=aid)
            candidate = plan(_prepare(alternative, shown.plan_state, shown, data), now, weather, data=data, lang=lang)
            if _satisfied(alternative, shown, candidate, data):
                result.question.options.insert(0, QuestionOption(label=('Remove ' + title(old[aid], data, lang)) if lang == 'en' else title(old[aid], data, lang) + 'を外す', action=PlanAction(kind='edit', value=alternative.dumps())))
                break
    wants_more = any(o.op in ('more', 'add') for o in valid)
    if wants_more and not any(o.kind or o.target for o in ops):
        options = [(label, spec) for label, spec in options if spec and spec.op not in ('remove', 'keep', 'replace')]
        if result.question:
            result.question.options = [o for o in result.question.options if o.action.kind == 'skip_question' or (o.action.kind == 'edit' and EditSpec.loads(o.action.value).op not in ('remove', 'keep', 'replace'))]
            if not result.question.options:
                result.question.options = [QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))]
    result.plan_state.day.edit_area = None
    result.first_ok = False
    result.addon_offer = None
    # カードに行程を表示するため、説明は問いも含めて最大三文に収める。
    if lang == 'en':
        reply = re.sub(r'\.([A-Z])', r'. \1', reply)
    if not changed and not lunch_requested:
        first = re.split(r'(?<=。)|(?<=\.)\s+', refusal_text or reply)[0]
        choices = [(label, spec) for label, spec in options if spec][:2]
        if choices:
            offer = (' You can choose ' + ' or '.join(label for label, _ in choices) + '.' if lang == 'en' else '「' + '」か「'.join(label for label, _ in choices) + '」なら選べます。')
            if any(spec.op == 'extend' for _, spec in choices):
                offer = (' Extending the day would make it fit. ' if lang == 'en' else '帰りを延ばせば入れられます。') + offer
            reply = first + offer
        else:
            labels = [o.label for o in result.question.options if o.action.kind != 'skip_question'] if result.question else []
            reply = first + ((' You can choose ' + ' or '.join(labels[:2]) + '.') if lang == 'en' else '「' + '」か「'.join(labels[:2]) + '」なら選べます。') if labels else first
    if wants_more and not changed and not options and not guarded and not any(o.kind or o.target for o in ops):
        context = PlanContext.build(data, result.plan_state, now, weather)
        from app.usecases.planning.gates import evaluate
        remaining = [a for a in data.activities.values() if a.id not in old
                     and (not shown.area or data.site_of(a).area == shown.area.id)
                     and not evaluate(a, context, rain_mode=shown.mode == 'rain').block]
        if not remaining:
            reply = (f'All available places in this area already fit within {clock(context.start)}–{clock(context.end)}; there are no more to add.' if lang == 'en' else f'この地域で、この時間（{clock(context.start)}〜{clock(context.end)}）に入る場所はもう全部入っています。')
    if not changed and re.search(r'work in.*(?:sea|coast)|海の近くも寄りたい', text, re.I):
        first, *tail = re.split(r'(?<=。)|(?<=\.)\s+', reply)
        reply = ('A coastal stop does not fit the travel time in this window.' if lang == 'en' else '海の近くの場所は、この時間では移動が合いません。') + (' ' if lang == 'en' else '') + (' ' if lang == 'en' else '').join(s.strip() for s in tail)
    if guarded and time_notes:
        reply = guarded.text
        if not result.question or not any(o.action.kind != 'skip_question' for o in result.question.options):
            start = shown.plan_state.conditions.start_time.value or 540
            label = f'Depart at {clock(start)}' if lang == 'en' else f'{clock(start)}出発のままにする'
            result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='set_condition', key='start_time', value=start))])
    recent = [e.get('reply', '') for e in shown.plan_state.edits[-3:]]
    recent += turn.recent_assistant[-3:] + [turn.prev_assistant, shown.change_note or '']
    single_fewer = len(old) == 1 and any(o.op == 'fewer' for o in ops) and not changed
    repeated = any(_reply_key(reply) == _reply_key(p) for p in recent if p)
    concrete = result.question and any(o.action.kind == 'edit' for o in result.question.options)
    if single_fewer or wants_more and not changed and (not concrete or repeated):
        from app.usecases.planning.gates import required_minutes
        candidates = sorted(data.activities.values(), key=lambda a: (
            bool(shown.area and data.site_of(a).area != shown.area.id), required_minutes(a), a.id))
        proposals = []
        for activity in candidates:
            if activity.id in old or activity.id in {d.id for d in st.dismissed}:
                continue
            if single_fewer and required_minutes(activity) >= required_minutes(data.activities[next(iter(old))]):
                continue
            if not single_fewer and len(old) >= 4:
                continue
            spec = EditSpec(op='replace', target=next(iter(old)), with_id=activity.id) if single_fewer else EditSpec(op='add', target=activity.id)
            trial = _prepare(spec, shown.plan_state, shown, data)
            trial.day.edit_area = shown.area.id if shown.area else data.site_of(activity).area
            candidate = plan(trial, now, weather, data=data, lang=lang)
            if not _satisfied(spec, shown, candidate, data) and wants_more:
                trial.day.evening_until = 1290
                trial.conditions.end_time.value = 1290
                candidate = plan(trial, now, weather, data=data, lang=lang)
                if _satisfied(spec, shown, candidate, data) and candidate.return_leg:
                    from app.usecases.planning.edits import minutes
                    spec = EditSpec(op='extend', until=minutes(candidate.return_leg.time), keep=list(activities(candidate)), counts=trial.day.counts)
                    replay = run_edit(spec, shown.plan_state, shown, now, weather, data, lang)
                    candidate = replay.payload
            shortened_ids = []
            if not single_fewer and not _satisfied(spec, shown, candidate, data):
                shortened_ids = [a for a in old if data.activities[a].dmin and data.activities[a].dmax and data.activities[a].dmin < data.activities[a].dmax and a not in shown.plan_state.day.short_activities]
                if shortened_ids:
                    trial.day.short_activities = list(dict.fromkeys([*trial.day.short_activities, *shortened_ids]))
                    candidate = plan(trial, now, weather, data=data, lang=lang)
                    if _satisfied(spec, shown, candidate, data) and candidate.return_leg:
                        from app.usecases.planning.edits import minutes
                        spec = EditSpec(op='extend', until=minutes(candidate.return_leg.time), keep=list(activities(candidate)), short_ids=shortened_ids, counts=trial.day.counts)
                        candidate = run_edit(spec, shown.plan_state, shown, now, weather, data, lang).payload
            if not activities(candidate) or not _satisfied(spec, shown, candidate, data):
                continue
            name = title(activities(candidate)[activity.id], data, lang)
            duration = required_minutes(activity)
            duration_text = f'{duration // 60}時間' if duration % 60 == 0 else f'{duration}分'
            label = f'{name} ({duration} min)' if lang == 'en' else f'{name}（{duration_text}）'
            if shortened_ids:
                names = (' and ' if lang == 'en' else 'と').join(title(old[a], data, lang) for a in shortened_ids)
                label = (f'Shorten {names} and add {label}' if lang == 'en' else f'{names}を短縮して{label}を追加')
            if any(label in p for p in recent):
                continue
            proposals.append((label, spec))
            break
        if proposals:
            options = proposals
            label, spec = proposals[0]
            arrival = candidate.return_leg.time if candidate.return_leg else max((s.end for s in activities(candidate).values()), key=lambda v: int(v.replace(":", "")))
            result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=spec.dumps()))])
            if single_fewer:
                reply = (f'There is only one stop now. You can replace it with {label} for a shorter visit. Replace it?' if lang == 'en' else f'今は1か所だけです。短めにするなら、{label}に替えられます。替えますか？')
            elif consent and len(old) < 2 and not guarded and not shortened_ids:
                result = candidate
                changed = True
                reply = (f'Extended your return to {arrival} and added {label}.' if lang == 'en' else f'帰りを{arrival}まで延ばして、{label}を入れました。')
            else:
                reply = (f'You can add {label} (back at {arrival}). Add it?' if lang == 'en' else f'{label}を足せます（帰着 {arrival}）。入れますか？')
                if consent and len(old) >= 2 and refusal_text:
                    first = re.split(r'(?<=。)|(?<=\.)\s+', refusal_text)[0]
                    reply = first + (' ' if lang == 'en' else '') + reply
        elif single_fewer:
            reply = ('There is only one stop now, and no shorter replacement fits this time window. You can change the departure time or area.' if lang == 'en' else '今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。')
        elif wants_more and concrete:
            choices = [o.label for o in result.question.options if o.action.kind == 'edit']
            reply = ('The verified option is ' + ' or '.join(choices) + '; it includes travel and opening hours. Shall I apply it?' if lang == 'en' else '移動と営業時間を確かめて成立した案は「' + '」か「'.join(choices) + '」です。この案で組み直しますか？')
        elif wants_more:
            context = PlanContext.build(data, result.plan_state, now, weather)
            window = f'{clock(context.start)}–{clock(context.end)}'
            explanation = (f'Within {window}, no additional stop anywhere in the park fits travel, opening hours and seasonal access, even with a later return.' if lang == 'en' else f'今の時間（{window}）から帰りを延ばして公園全域を調べても、移動・営業時間・季節の通行条件に合う追加の立ち寄り先がありません。')
            reply = (refusal_text.split('。')[0] + '。' + explanation if guarded and lang == 'ja' else refusal_text.split('.')[0] + '. ' + explanation if guarded else explanation)
    reply = compact_edit_reply(reply, lang)
    previous = recent
    if any(_reply_key(reply) == _reply_key(p) for p in previous if p):
        reply = distinct_edit_reply(reply, next(p for p in previous if p and _reply_key(reply) == _reply_key(p)), lang)
    # 帰路だけが日の入りを越える場合も同じ注意を一度だけ表示する。
    context = PlanContext.build(data, result.plan_state, now, weather)
    if result.return_leg and int(result.return_leg.time.split(':')[0]) * 60 + int(result.return_leg.time.split(':')[1]) > context.sun.sunset and not any(n.rule_id == 'PLAN-EVENING' for n in result.day_checks):
        from app.schemas.plan import Notice
        from app.usecases.i18n import t
        result.day_checks.append(Notice(rule_id='PLAN-EVENING', level='check', what=t('note.evening', lang, sunset=clock(context.sun.sunset)), do=''))
    failed = {f['op'] for f in failures}
    applied_ops = [o.op for o in valid if o.op not in failed] if changed else []
    if changed:
        for op in valid:
            added_count = len(set(activities(result)) - set(old))
            if op.op == 'more' and op.op in failed and added_count:
                applied_ops.append(f'more:{added_count}')
    if not changed:
        failures.extend({'op': o.op, 'reason': 'unchanged'} for o in valid if o.op not in failed)
    record = PlanEditResult(status='partial' if changed and failures else 'applied' if changed else 'offered' if result.question else 'unchanged', applied=applied_ops, not_applied=failures, reply=reply, changed=changed)
    result.change_note = reply
    result.edit_result = record.model_dump()
    result.__pydantic_private__ = dict(result.__pydantic_private__ or {}, _edit_tool_log={'request': {'source': 'text' if read_ops else 'llm', 'ops': [o.model_dump(mode='json', by_alias=True, exclude_none=True) for o in ops]}, 'result': record.model_dump(exclude={'reply', 'changed'})})
    result.plan_state.edits.append(record.model_dump())
    result.plan_state.edits = result.plan_state.edits[-10:]
    push_edit(result.plan_state, 'ops', record.status, record.model_dump(), reply)
    turn.edit = EditOutcome('applied' if changed else 'offered', result, reply, 'ops', options)
    turn.payloads.append(result)
    return result


def plan_context_block(payload: PlanPayload, state: PlanState, data, *, now, weather, lang: str = 'ja') -> str:
    from app.usecases.planning.context import PlanContext
    from app.usecases.planning.gates import evaluate, evening_ok
    from app.usecases.planning.scoring import base_score, weighted
    from app.usecases.planning.preferences import area_name
    from app.usecases.i18n import t
    ctx = PlanContext.build(data, state, now, weather)
    en = lang == 'en'
    lines = ['## Current plan (edit_plan)' if en else '## 表示中のプラン（edit_plan）']
    lines.append(f'{payload.date} / {("rain version / " if en else "雨の日版 / ") if payload.mode == "rain" else ""}{payload.departure.time if payload.departure else clock(ctx.start)} → {payload.return_leg.time if payload.return_leg else clock(ctx.end)} / ' + (f'day end {clock(ctx.base_end)}, sunset {clock(ctx.sun.sunset)}' if en else f'日の終わり {clock(ctx.base_end)}・日の入り {clock(ctx.sun.sunset)}') + f' / {area_name(data, payload.area.id, lang) if payload.area else ""}')
    origin = state.origin.label if state.origin else ('default origin' if en else '既定の出発地')
    if en and re.search(r'[ぁ-んァ-ヶ一-龥]', origin):
        origin = 'current location' if state.origin and state.origin.kind == 'here' else 'chosen origin'
    pace = state.day.pace or 'normal'
    transport = ('car' if state.conditions.has_car.value else 'public transport') if en else ('車' if state.conditions.has_car.value else '公共交通')
    lines.append(f'{origin} / {transport} / {state.conditions.party_size.value} ' + ('people / pace ' + pace if en else '人・ペース ' + {'slow': 'のんびり', 'normal': 'ふつう', 'full': 'しっかり'}[pace]))
    if payload.weather.available:
        lines.append((f'Rain probability {payload.weather.pop}%' if en else f'降水確率{payload.weather.pop}%') if payload.weather.pop is not None else '')
    n = 0
    for s in sorted(payload.slots, key=lambda s: int(s.start.replace(':', ''))):
        if s.activity_id:
            n += 1
            a = data.activities[s.activity_id]
            flags = [a.primary_tag, a.indoor_outdoor] if en else [t('tag.' + a.primary_tag, lang), '屋内' if a.indoor_outdoor == 'indoor' else '屋外']
            if s.pinned or s.activity_id in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include) or s.activity_id in state.pinned.values():
                flags.append('user chosen' if en else '利用者が選んだ')
            lines.append(f'{n} {s.start}–{s.end} {a.name(lang) if en else s.title} [{",".join(flags)}]')
        elif s.lunch:
            lines.append(f'L {s.start}–{s.end} ' + ('Lunch ' if en else 'お昼 ') + (data.lunch_spots[s.lunch.spot_id].name.get(lang, '') if s.lunch.spot_id in data.lunch_spots else ('packed lunch' if en else 'お弁当')))
    candidates = []
    restored = set()
    # 外した施設は延長への同意があるときだけ、最大二回の試し組みで復帰可能か確かめる。
    if state.day.evening_until:
        from app.usecases.planning.engine import plan
        for removed in state.dismissed[:2]:
            if removed.id not in data.activities or removed.id in activities(payload):
                continue
            spec = EditSpec(op='add', target=removed.id)
            trial = _prepare(spec, state, payload, data)
            trial.day.evening_until = 1290
            trial.conditions.end_time.value = 1290
            candidate = plan(trial, now, weather, data=data, lang=lang)
            if _satisfied(spec, payload, candidate, data):
                restored.add(removed.id)
    for a in data.activities.values():
        if a.id in activities(payload) or payload.area and data.site_of(a).area != payload.area.id and a.id not in restored:
            continue
        from dataclasses import replace
        if a.id not in restored and evaluate(a, replace(ctx, dismissed=frozenset()), rain_mode=payload.mode == 'rain').block:
            continue
        candidates.append((weighted(base_score(a, ctx), 0), a))
    candidates.sort(key=lambda x: (x[1].id in restored, x[0]), reverse=True)
    if candidates:
        lines.append(('Candidates: ' if en else '足せる候補：') + ' / '.join(a.name(lang) + ((' (removed)' if en else '（外した）') if a.id in {d.id for d in state.dismissed} else '') for _, a in candidates[:3]))
    night = [a for a in data.activities.values() if (not payload.area or data.site_of(a).area == payload.area.id) and evening_ok(a, ctx, ctx.base_end, ctx.base_end + (a.dmin or 60))]
    if state.day.evening_until or ctx.base_end < ctx.end or night:
        lines.append('After day end: open indoor town/coast venues only.' if en else '日の終わり後は、営業中の屋内施設（町・海沿い）だけ。')
    if payload.edit_result:
        last = payload.edit_result.get('reply', '')
        if en and re.search(r'[ぁ-んァ-ヶ一-龥]', last):
            last = payload.edit_result.get('status', '') + ': ' + ', '.join(payload.edit_result.get('applied', []))
        lines.append(('Last edit: ' if en else '直前の直し：') + last)
    return '\n'.join(lines)[:1400 if en else 700]
