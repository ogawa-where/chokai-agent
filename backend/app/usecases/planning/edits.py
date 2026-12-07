"""表示中のプランへの直し。試し組みで成立した案だけを返す。"""
import json
import re
from dataclasses import dataclass
from typing import Literal

from app.schemas.plan import Dismissed, PlanAction, PlanPayload, Question, QuestionOption
from app.usecases.i18n import msg_text, t
from app.usecases.planning.context import PlanContext
from app.usecases.planning.edit_parse import EditSpec
from app.usecases.planning.engine import plan
from app.usecases.planning.gates import evaluate
from app.usecases.planning.origin import return_point
from app.usecases.planning.plan_view import (
    _by_period,
    _Named,
    activities,
    clock,
    describe_change,
    minutes,
    period,
    title,
)
from app.usecases.planning.preferences import _push_history, apply_action
from app.usecases.planning.render import rule_text
from app.usecases.planning.travel import origin_minutes, round5
from app.usecases.planning.turn_args import PlanTurn


@dataclass
class EditOutcome:
    status: Literal['applied', 'offered', 'refused']
    payload: PlanPayload
    text: str
    reason: str
    options: list[tuple[str, EditSpec | None]]


def push_edit(state, target, status, change, text):
    """直しの記録（events の edit_requested・edit_result の元）。text はこのターンの返答の文（古い記録と見分ける）。"""
    _push_history(state, 'edit', target, status, json.dumps({**change, 'text': text}, ensure_ascii=False))


def is_edit_turn(p) -> bool:
    """payload がこのターンの直しの結果か（返答は直しの文だけ）。前のターンの記録が残っているだけなら False。"""
    if not (p.plan_state.history and p.plan_state.history[-1].kind == 'edit' and p.change_note) or p.suggest_new_conversation:
        return False
    try:
        return json.loads(p.plan_state.history[-1].change or '{}').get('text') == p.change_note
    except ValueError:
        return False


def _prepare(spec, state, shown, data):
    st = state.model_copy(deep=True)
    old = activities(shown)
    if shown.mode == 'rain' and st.weather_mode == 'auto':
        st.weather_mode = 'rain'
    d = st.day
    d.short_activities = list(dict.fromkeys([*d.short_activities, *spec.short_ids]))
    if spec.counts:
        d.counts = dict(spec.counts)
    if spec.op != 'keep' and shown.area and len({data.site_of(data.activities[a]).area for a in old if a in data.activities}) > 1:
        d.edit_area = shown.area.id
    # 計画52：体験の削除でも、表示中のお昼の希望を引き継ぐ。
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    if lunch:
        d.lunch_spot = lunch.spot_id
    d.include = {a: 'any' for a in old if not (spec.op in ('remove', 'replace', 'keep') and (a == spec.target or spec.op == 'keep'))}
    d.want_tags = []
    if spec.op == 'extend' and spec.keep:
        d.edit_area = shown.area.id if shown.area else None
        d.include = dict.fromkeys(spec.keep, 'any')
        if spec.target and spec.when:
            d.include[spec.target] = spec.when
    def dismiss(a):
        if a:
            st.dismissed = [x for x in st.dismissed if x.id != a] + [Dismissed(id=a)]
    if spec.op in ('add', 'move') and spec.target in data.activities:
        d.include[spec.target] = spec.when or 'any'
    if spec.op == 'add_one' or (spec.op == 'add' and spec.target not in old):
        slots = {f'{s.slot}#{i}': s.activity_id for i, s in enumerate(old.values())}
        if spec.when in ('morning', 'afternoon'):
            d.counts = {p: sum(s.slot == p for s in old.values()) for p in ('morning', 'afternoon')}
        if len(old) < 4:
            key = f'count_{spec.when}' if spec.op == 'add_one' and spec.when in ('morning', 'afternoon') else 'count_total'
            st = apply_action(st, PlanAction(kind='set_condition', key=key, value='+1'), today=st.conditions.visit_date.value, data=data, current_area=shown.area.id if shown.area else None, current_slots=slots).state
            d = st.day
        d.want_tags = spec.tags
    if spec.op == 'add' and spec.tags:
        d.want_tags = spec.tags
    if spec.op in ('remove', 'replace'):
        if spec.op == 'replace' and spec.with_id:
            # 名指しの交換は、利用者自身による固定解除も含む。
            st.pinned = {k: v for k, v in st.pinned.items() if v != spec.target}
            d.edit_protected = [a for a in (d.edit_protected if d.edit_protected is not None else state.day.include) if a != spec.target]
        dismiss(spec.target)
        if spec.op == 'replace':
            if spec.with_id:
                d.include[spec.with_id] = old[spec.target].slot if spec.target in old else 'any'
            else:
                d.want_tags = spec.tags
    if spec.op == 'keep':
        d.include = dict.fromkeys(spec.keep, 'any')
        for a in old:
            if a not in spec.keep:
                dismiss(a)
    if spec.op == 'shorten' and spec.target in data.activities:
        d.short_activities = list(dict.fromkeys([*d.short_activities, spec.target]))
    if spec.op in ('extend', 'shorten') and spec.until is not None:
        st.conditions.end_time.value = spec.until
        st.conditions.end_time.status = 'confirmed'
        d.evening_until = spec.until if spec.op == 'extend' else None
    st.dismissed = [x for x in st.dismissed if x.id not in d.include]
    return st


def _satisfied(spec, before, after, data):
    old, new = activities(before), activities(after)
    if (spec.target and spec.target not in data.activities) or after.status != 'ok':
        return False
    if spec.op in ('add', 'add_one', 'move', 'extend', 'shorten') and not set(old) <= set(new):
        return False
    if spec.op == 'extend' and spec.keep and not set(spec.keep) <= set(new):
        return False
    def matches(a, when):
        return a in new and (not when or when == 'any' or period(new[a], 'en') == when)
    tagged = any(a not in after.plan_state.day.include and bool({data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(spec.tags)) for a in new)
    if spec.op in ('add', 'move'):
        return matches(spec.target, spec.when)
    if spec.op == 'add_one':
        in_period = (spec.when not in ('morning', 'afternoon')
                     or sum(period(x, 'en') == spec.when for x in new.values()) > sum(period(x, 'en') == spec.when for x in old.values()))
        return set(old) <= set(new) and len(new) > len(old) and (not spec.tags or tagged) and in_period
    if spec.op == 'remove':
        return spec.target not in new
    if spec.op == 'replace':
        return spec.target not in new and (spec.with_id in new if spec.with_id else bool(set(new)-set(old)) and (not spec.tags or tagged))
    if spec.op == 'keep':
        return set(spec.keep) <= set(new) and not (set(old)-set(spec.keep)) & set(new)
    if spec.op == 'extend' and spec.target and not matches(spec.target, spec.when):
        return False
    if spec.op == 'shorten' and spec.target in old and spec.target in new:
        return minutes(new[spec.target].end) - minutes(new[spec.target].start) < minutes(old[spec.target].end) - minutes(old[spec.target].start)
    return spec.until is not None and (after.return_leg is None or minutes(after.return_leg.time) <= spec.until)


def run_edit(spec, state, shown, now, weather, data, lang='ja'):
    if spec.op == 'lunch':
        # 計画52：従来のボタン適用側からも昼食の操作を再生する。
        from app.usecases.planning.edit_ops import run_plan_edit
        from app.usecases.planning.edit_read import PlanEditOp
        turn = PlanTurn(plan_payload=shown, plan_state=state, now=now, weather=weather, lang=lang)
        run_plan_edit([PlanEditOp(op='set_lunch', target=spec.target)], turn)
        return turn.edit
    old = activities(shown)
    already = spec.op == 'add' and spec.target in old
    st = _prepare(spec, state, shown, data)
    def build(s):
        return plan(s, now, weather, data=data, lang=lang)
    result = build(st)
    options = []
    reason = 'already' if already else 'time_window'
    if not already and _satisfied(spec, shown, result, data):
        status, payload, text = 'applied', result, describe_change(shown, result, data, lang, spec.op)
    else:
        start = clock(state.conditions.start_time.value or 540)
        end = clock(PlanContext.build(data, state, now, weather).end)
        if already:
            s = old[spec.target]
            text = f'{title(s, data, lang)} is already in your plan ({s.start}–{s.end}).' if lang == 'en' else f'{s.title}はもうプランに入っています（{s.start}〜{s.end}）。'
            # 計画71 第2周：もう入っている場所に、延ばす・替える案を添えない（入っているのに入れる案は矛盾）
            payload = shown.model_copy(deep=True)
            payload.plan_state = state.model_copy(deep=True)
            payload.plan_state.day.edit_area = None
            payload.question = None
            payload.addon_offer = None
            payload.first_ok = False
            payload.change_note = text
            push_edit(payload.plan_state, f'{spec.op}:{spec.target}', 'offered', {'reason': 'already', 'options': []}, text)
            return EditOutcome('offered', payload, text, 'already', [])
        subject = title(old[spec.target], data, lang) if spec.target in old else title(_Named(spec.target, data.activities[spec.target].name(lang)), data, lang) if spec.target in data.activities else ('another experience' if lang == 'en' else 'もう1つ')
        # 雨の日版は屋根のある体験に絞っている。時間の窓ではなく雨を理由に言う（正直な1節）
        text = t('edit.rain' if shown.mode == 'rain' else 'edit.time_window', lang, start=start, end=end, target=subject)
        reason = 'rain' if shown.mode == 'rain' else reason
        if spec.op == 'move' and spec.target in old and shown.mode != 'rain':
            # 移す：今あるものは「入りません」ではない。夕方は日の終わりを延ばす要る、ほかは時間帯に合わない
            key = 'edit.move_evening' if spec.when == 'evening' else 'edit.move_period'
            label = (spec.when if lang == 'en' else t(f'slot.{spec.when}', lang)) if spec.when in ('morning', 'afternoon') else ''
            text = t(key, lang, target=subject, end=end, period=label)
            if spec.when == 'morning' and (state.conditions.start_time.value or 540) >= 720:
                text = t('edit.no_morning', lang, start=start)
        text = text[:1].upper() + text[1:] if lang == 'en' else text
        excluded = next((x for x in [*result.excluded, *shown.excluded] if x.activity_id == spec.target), None)
        if excluded:
            rule = excluded.reason.rule_id
            reason = 'rain' if 'WX' in rule else 'season' if 'SEASON' in rule else 'closed' if any(k in rule for k in ('HOUR', 'CLOSE', 'FAC')) else 'time_window'
            if reason != 'time_window':
                text = excluded.reason.text.rstrip('。.') + ('。' if lang != 'en' else '.')
        if spec.target and spec.target not in data.activities:
            reason = 'not_found'
            text = t('edit.not_found', lang)
        elif spec.target and not already:
            ctx = PlanContext.build(data, st, now, weather)
            evaluated = evaluate(data.activities[spec.target], ctx, rain_mode=shown.mode == 'rain')
            if evaluated.block:
                hit = evaluated.block
                rule = hit.rule.id
                reason = 'rain' if 'WX' in rule else 'closed' if any(k in rule for k in ('FAC', 'HOUR', 'CLOSE')) else 'season'
                text = (msg_text(hit.what_key, hit.what_args, lang) if hit.what_key else hit.what if hit.what is not None else rule_text(hit.rule, lang)[0]).rstrip('。.') + ('.' if lang == 'en' else '。')
            elif state.origin:
                act = data.activities[spec.target]
                travel = round5(origin_minutes(data, state.origin, act.first_site)[0])
                window = ctx.end - (state.conditions.start_time.value or 540)
                duration = act.dmin or 60
                if duration <= window < duration + travel + (round5(origin_minutes(data, return_point(state), act.first_site)[0]) if return_point(state) else 0):
                    reason = 'travel'
                    text = t('edit.travel', lang, minutes=travel)
        trial_spec = EditSpec(op='add_one', tags=spec.tags) if already or (spec.op == 'extend' and spec.until is None) else spec
        trial = _prepare(trial_spec, state, shown, data)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        # 昼の体験を残し、屋内の体験を夕方へ動かす組を探索する。
        candidate = build(trial)
        if spec.op in ('add', 'add_one', 'move', 'extend') and _satisfied(trial_spec, shown, candidate, data) and candidate.return_leg:
            until = ((minutes(candidate.return_leg.time)+9)//10)*10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            candidate = build(trial)
            if _satisfied(trial_spec, shown, candidate, data):
                accept = EditSpec(op='extend', until=until, tags=trial_spec.tags, target=trial_spec.target, when=trial_spec.when)
                # 選択時にも同じ制約を再現するため、組めた体験を明示する。
                accept.keep = list(activities(candidate))
                options.append(('Extend' if lang == 'en' else '延ばす', accept))
                groups = _by_period(list(activities(candidate).values()), data, lang)
                names = ', '.join(' and '.join(n) + f' in the {p}' for p, n in groups.items()) if lang == 'en' else '、'.join(f'{p}に' + 'と'.join(n) for p, n in groups.items())
                text += f' If I extend the day until {clock(until)}, I can fit {names}.' if lang == 'en' else f'終わりを{clock(until)}まで延ばせば、{names}を入れられます。'
        # 延長しなくても入れ替えられる相手を、現在の1件ずつを外して探す。
        if spec.op in ('add', 'add_one') and not already and (not spec.target or spec.target in data.activities):
            for aid in old:
                if aid in spec.keep or len(options) >= 3:
                    continue
                replacement = EditSpec(op='replace', target=aid, with_id=spec.target, tags=spec.tags)
                alternative = build(_prepare(replacement, state, shown, data))
                if not _satisfied(replacement, shown, alternative, data):
                    continue
                added = set(activities(alternative)) - set(old)
                if not added:
                    continue
                new_id = next(iter(added))
                replacement.with_id = new_id
                verified = build(_prepare(replacement, state, shown, data))
                if not _satisfied(replacement, shown, verified, data):
                    continue
                name = title(activities(verified)[new_id], data, lang)
                options.append((f'Replace {title(old[aid], data, lang)} with {name}' if lang == 'en' else f'{title(old[aid], data, lang)}を{name}に替える', replacement))
                text += t('edit.replace_offer', lang, old=title(old[aid], data, lang), new=name)
        if len(options) < 3 and spec.op in ('add', 'add_one') and not already and (not spec.target or spec.target in data.activities):
            alternate = _prepare(spec, state, shown, data)
            # 現在の体験を固定すると別地域の探索を妨げるため、地域案だけは保持を解除する。
            alternate.day.include = {spec.target: spec.when or 'any'} if spec.target else {}
            alternate.excluded_areas = list(set(alternate.excluded_areas + ([shown.area.id] if shown.area else [])))
            alternative = build(alternate)
            if _satisfied(spec, shown, alternative, data) and alternative.area:
                # 選択時は keep で確かめた体験を保持し、旧行程を外す。
                option = EditSpec(op='keep', keep=list(activities(alternative)))
                verified = build(_prepare(option, state, shown, data))
                if _satisfied(option, shown, verified, data) and verified.area and verified.area.id == alternative.area.id:
                    options.append((t('edit.area_offer', lang, area=alternative.area.name), option))
        if spec.op in ('add', 'add_one') and not already:
            for dismissed in state.dismissed:
                if not dismissed.automatic or dismissed.id not in data.activities or dismissed.id in old:
                    continue
                restore = EditSpec(op='add', target=dismissed.id)
                trial = _prepare(restore, state, shown, data)
                candidate = build(trial)
                if not _satisfied(restore, shown, candidate, data) and state.day.evening_until:
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = build(trial)
                    if _satisfied(restore, shown, candidate, data) and candidate.return_leg:
                        restore = EditSpec(op='extend', target=dismissed.id, until=minutes(candidate.return_leg.time), keep=list(activities(candidate)))
                        candidate = build(_prepare(restore, state, shown, data))
                if _satisfied(restore, shown, candidate, data):
                    name = title(activities(candidate)[dismissed.id], data, lang)
                    options.insert(0, (f'Restore {name}' if lang == 'en' else f'先ほど外した{name}を戻す', restore))
        status = 'offered' if options or already else 'refused'

        # 問いは最後に1つ（延ばすだけ→延ばしますか？／替えるだけ→替えますか？／いくつか→どれにしますか？）
        kinds = {s.op for _, s in options if s is not None}
        if kinds:
            key = 'extend' if kinds == {'extend'} else 'replace' if kinds == {'replace'} else 'choose'
            text += t(f'edit.ask_{key}', lang)
        payload = shown.model_copy(deep=True)
        payload.plan_state = state.model_copy(deep=True)
        options.append(('Keep as is' if lang == 'en' else 'このままで', None))
        payload.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=s.dumps()) if s else PlanAction(kind='skip_question', key='edit')) for label, s in options])
    payload.plan_state.day.edit_area = None
    payload.addon_offer = None
    payload.first_ok = False
    if lang == 'en':
        text = re.sub(r'\.([A-Z])', r'. \1', text)
    payload.change_note = text
    push_edit(payload.plan_state, f'{spec.op}:{spec.target or ",".join(spec.tags)}', status, {'reason': reason, 'options': [x[0] for x in options]}, text)
    return EditOutcome(status, payload, text, reason, options)


def guard_rebuild(shown, candidate, state, now, weather, data, lang='ja', *, allow_reset=False, allowed_removals=()):
    """成立済みの行程は、失敗した試し組みで置き換えない。代案は計画39の検証を通す。"""
    if allow_reset or shown is None or shown.status != 'ok' or candidate.status not in ('ok', 'no_plan', 'day_over'):
        return None
    protected = set(shown.plan_state.pinned.values()) | set(shown.plan_state.day.edit_protected or [])
    protected |= {a for a, s in activities(shown).items() if s.pinned}
    missing = (protected & set(activities(shown))) - set(activities(candidate)) - set(allowed_removals)
    if candidate.status == 'ok' and activities(candidate) and not missing:
        return None
    if missing and candidate.status == 'ok':
        names = (', ' if lang == 'en' else '、').join(title(activities(shown)[a], data, lang) for a in sorted(missing))
        reason = (f'The change would remove your chosen stop, {names}.' if lang == 'en'
                  else f'この変更では、選んだ{names}が入らなくなります。')
    elif candidate.status == 'day_over':
        reason = ('There is not enough time left for this itinerary.' if lang == 'en'
                  else 'この行程を回る時間が足りません。')
    else:
        reason = ('No experiences fit the requested time and conditions.' if lang == 'en'
                  else '指定の時間と条件では体験を組めません。')
    # 代案だけ探索し、成立した操作と質問を借りる。候補の行程は採用しない。
    outcome = run_edit(EditSpec(op='add_one'), state, shown, now, weather, data, lang)
    payload = shown.model_copy(deep=True)
    payload.question = outcome.payload.question if outcome.status != 'applied' else None
    options = outcome.options if outcome.status != 'applied' else []
    text = reason + (' I kept your current plan.' if lang == 'en' else '表示中のプランを残しました。')
    if options:
        labels = [label for label, _ in options[:2]]
        text = reason + ((' Your current plan stays; you can choose ' + ' or '.join(labels) + '.')
                         if lang == 'en' else '表示中のプランのまま、「' + '」か「'.join(labels) + '」を選べます。')
    if payload.question is None:
        payload.question = Question(kind='edit', key='edit', text='', free_text=False,
            options=[QuestionOption(label='Keep as is' if lang == 'en' else 'このままで',
                                    action=PlanAction(kind='skip_question', key='edit'))])
    payload.first_ok = False
    payload.addon_offer = None
    payload.change_note = text
    push_edit(payload.plan_state, 'rebuild', 'offered' if options else 'refused', {}, text)
    return EditOutcome('offered' if options else 'refused', payload, text, 'infeasible_rebuild', options)
