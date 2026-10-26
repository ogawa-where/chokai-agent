"""Seeded, offline rule-based intake comparison. All user actions use engine.plan. Run: backend/.venv/bin/python eval/stage2/sim_intake.py --run-name plan36 --n 240"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
import multiprocessing as mp
from pathlib import Path
import random
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from value_coverage import D, DATES, now_for
from app.schemas.plan import PlanAction, PlanState, VALUE_IDS
from app.usecases.planning import assemble, intake, voi
from app.usecases.planning.context import PlanContext
from app.usecases.planning.engine import plan

OUT = Path(__file__).resolve().parent / 'results' / 'sim_intake'
FLOWS = ['A'] + [f'B-{mode}-{n}' for mode in ('any', 'feasibility') for n in (1, 2, 3)] + ['B35', 'C']
ORDER = ('has_car', 'youngest', 'has_75plus', 'wheelchair', 'party_size', 'effort', 'start_time', 'end_time')


def personas(n=240, seed=35):
    rng = random.Random(seed)
    tags = sorted({t for a in D.activities.values() for t in (a.primary_tag, a.secondary_tag) if t})
    rows = []
    for i in range(n):
        children = rng.random() < .25
        adults = rng.randint(1, 4)
        rows.append(dict(id=i, visit_date=rng.choice(DATES).isoformat(),
                         start_time=rng.choices([480, 540, 600, 780], [15, 45, 25, 15])[0],
                         end_time=rng.choices([None, 900, 960], [60, 20, 20])[0],
                         adults=adults, party_size=adults + int(children),
                         youngest=rng.choice(['preschool', 'elementary_low', 'elementary_high', 'junior_high_plus']) if children else 'none',
                         has_75plus=rng.random() < .10, wheelchair=rng.random() < .04,
                         has_car=rng.random() < .8,
                         effort=rng.choices(['easy', 'normal', 'hard'], [30, 45, 25])[0],
                         interests=rng.sample(tags, rng.randint(1, 2)),
                         values=rng.sample(list(VALUE_IDS), rng.randint(1, 2))))
    # Separate RNG preserves every plan35 date/time/party/value preference.
    origins = random.Random(seed + 3600)
    stations = {o.id: o for o in D.origins}
    sites = sorted(D.sites.values(), key=lambda site: site.id)
    for row in rows:
        choice = origins.random()
        if .5 <= choice < .85:
            row['origin'] = 'ORG-0001' if choice < .7 else 'ORG-0002'
        else:
            point = stations['ORG-0006'] if choice < .5 else origins.choice(sites)
            row['origin'] = f'here:{point.lat:.2f},{point.lon:.2f}'
    return rows


def stay_answer(p, person, now):
    from app.usecases.planning.stay import apply_stay
    truth = PlanContext.build(D, true_state(p.plan_state, person), now, None)
    candidates = []
    for option in p.question.options:
        choice = option.action.chip_id.split(':', 1)[1]
        if choice == 'custom':
            continue
        state = p.plan_state.model_copy(deep=True)
        apply_stay(state, choice, now, D, None, 'ja')
        ctx = PlanContext.build(D, state, now, None)
        ds, de = abs(ctx.start-person['start_time']), abs(ctx.end-truth.end)
        if max(ds, de) <= 30:
            candidates.append((ds+de, option.action))
    return min(candidates, key=lambda x: x[0])[1] if candidates else PlanAction(kind='chip', chip_id='stay:custom')


def action(key, value):
    return PlanAction(kind='set_condition', key=key, value='sunset' if key == 'end_time' and value is None else value)


def answer(p, person, flow):
    q = p.question
    key = q.key if q else 'visit_date' if p.status == 'need_date' else 'start_time'
    if key == 'stay':
        return stay_answer(p, person, now_for(date.fromisoformat(person['visit_date'])))
    if key == 'origin':
        return action('origin', person['origin']) if person['origin'].startswith('here:') else PlanAction(kind='chip', chip_id='origin:'+person['origin'])
    if key == 'start_past':
        return PlanAction(kind='chip', chip_id='time:now')
    if key == 'values':
        return action('values', ','.join(person['values']))
    if key == 'experience':
        opts = [o for o in q.options if o.activity_id and any(D.value_tags.get(o.activity_id, {}).get(v) == 2 for v in person['values'])]
        matched = [o for o in opts if {D.activities[o.activity_id].primary_tag, D.activities[o.activity_id].secondary_tag} & set(person['interests'])]
        return (matched or opts or [next(o for o in q.options if o.action.chip_id == 'omakase')])[0].action
    if key == 'start_time':
        items = [dict(key='start_time', value=person['start_time'])]
        if person['end_time'] is not None:
            items.append(dict(key='end_time', value=person['end_time']))
        return PlanAction(kind='set_conditions', items=items)
    if key == 'party':
        if flow == 'A':
            index = 3 if person['youngest'] != 'none' else min(person['adults'], 3)-1
            return q.options[index].action
        # One UI card only; overlapping attributes are disclosed by corrections.
        target = ('children' if person['youngest'] != 'none' else 'wheelchair' if person['wheelchair'] else 'older' if person['has_75plus'] else 'adults')
        if target == 'children':
            return next(o.action for o in q.options if o.label == '子どもも一緒')
        for attr, name in [('wheelchair', 'wheelchair'), ('has_75plus', 'older')]:
            if target == name:
                return next(o.action for o in q.options if any(x.key == attr for x in o.action.items or []))
        counts = [o for o in q.options if o.label in ('ひとり', '大人2人', '大人3人以上')]
        return counts[min(person['adults'], 3)-1].action
    if key == 'interest':
        return next((o.action for o in q.options if o.action.value == person['interests'][0]), next(o.action for o in q.options if o.skip or o.action.chip_id == 'omakase'))
    if key in person:
        return action(key, person[key])
    raise AssertionError((p.status, key))


def ids(p):
    return [s.activity_id for s in p.slots if s.activity_id]


def true_state(st, person):
    st = st.model_copy(deep=True)
    for key in ('visit_date', *ORDER):
        c = getattr(st.conditions, key)
        c.value = date.fromisoformat(person[key]) if key == 'visit_date' else person[key]
        c.status = 'confirmed'
    from app.usecases.planning.origin import resolve_place
    st.origin = resolve_place(person['origin'], D)
    return st


def fit(p, person):
    truth = true_state(p.plan_state, person)
    now = now_for(date.fromisoformat(person['visit_date']))
    ctx = PlanContext.build(D, truth, now, None)
    ev = assemble.Evaluator(ctx)
    usable = {a.id for a in D.activities.values() if assemble._usable(ev.all(assemble._mode_for(ctx, D.site_of(a).area))[a.id], ctx)}
    acts = ids(p)
    blocked = [a for a in acts if a not in usable]
    minutes = lambda s: int(s.split(':')[0])*60 + int(s.split(':')[1])
    outside = [s.activity_id for s in p.slots if s.activity_id and (minutes(s.start) < person['start_time'] or minutes(s.end) > ctx.end)]
    # Reconstruct travel from the true origin even when A/C/B35 never asked it.
    from app.usecases.planning.travel import origin_minutes, round5
    def site_id(slot):
        if slot.activity_id:
            return D.site_of(D.activities[slot.activity_id]).id
        if slot.point:
            return next((site.id for site in D.sites.values() if site.lat == slot.point.lat and site.lon == slot.point.lon), None)
        return None
    located = [s for s in p.slots if site_id(s)]
    travel_outside = []
    if located:
        first, last = located[0], located[-1]
        outward = round5(origin_minutes(D, truth.origin, site_id(first))[0])
        inward = round5(origin_minutes(D, truth.origin, site_id(last))[0])
        if minutes(first.start)-outward < person['start_time']:
            travel_outside.append('departure')
        if truth.origin.return_trip and minutes(last.end)+inward > ctx.end:
            travel_outside.append('return')
    if p.departure and minutes(p.departure.time) < person['start_time'] and 'departure' not in travel_outside:
        travel_outside.append('departure')
    if p.return_leg and truth.origin.return_trip and minutes(p.return_leg.time) > ctx.end and 'return' not in travel_outside:
        travel_outside.append('return')
    missing_plan = False
    if p.status == 'no_plan':
        probe = plan(truth, now, None, data=D, lang='ja')
        missing_plan = probe.status == 'ok' and bool(ids(probe))
    hits = [any(D.value_tags.get(a, {}).get(v) == 2 for a in acts) for v in person['values']]
    ceiling = [any(D.value_tags.get(a, {}).get(v) == 2 for a in usable) for v in person['values']]
    violations = len(blocked) + len(outside) + len(travel_outside) + int(missing_plan)
    return dict(violations=violations, blocked=blocked, outside=outside, travel_outside=travel_outside, missing_plan=missing_plan,
                coverage_any=any(hits), coverage_all=all(hits), ceiling_any=any(ceiling), ceiling_all=all(ceiling),
                coverage_relative_any=any(h and c for h, c in zip(hits, ceiling)),
                coverage_relative_all=all(h for h, c in zip(hits, ceiling) if c),
                interest_match=sum(bool({D.activities[a].primary_tag, D.activities[a].secondary_tag} & set(person['interests'])) for a in acts)/len(acts) if acts else 0,
                satisfied=not violations and (any(hits) or not any(ceiling)))


def premise_mismatch(p, person, questions, now):
    """Compare unasked conditions, using effective UI time limits on both sides."""
    asked = set()
    for q in questions:
        act = q['action']
        if act.get('kind') == 'set_condition':
            asked.add(act.get('key'))
        for item in act.get('items') or []:
            asked.add(item['key'])
    ctx = PlanContext.build(D, p.plan_state, now, None)
    truth = PlanContext.build(D, true_state(p.plan_state, person), now, None)
    wrong = {}
    for k in ORDER:
        used, actual = getattr(p.plan_state.conditions, k).value, person[k]
        if k in ('start_time', 'end_time'):
            attr = 'start' if k == 'start_time' else 'end'
            used, actual = getattr(ctx, attr), getattr(truth, attr)
        if k not in asked and used != actual:
            wrong[k] = dict(used=used, truth=actual)
    shown_keys = set()
    if 'voi' in p.plan_state.asked and intake.premise_line(p.plan_state, D, 'ja'):
        for marker, keys in [('party_count', ('party_size', 'youngest', 'has_75plus', 'wheelchair')),
                             ('has_car', ('has_car',)), ('effort', ('effort',))]:
            if 'premise:'+marker in p.plan_state.asked:
                # party wording shows the count and only its selected qualifier.
                shown_keys.update(keys[:1])
                if marker == 'party_count':
                    c = p.plan_state.conditions
                    qualifier = 'wheelchair' if c.wheelchair.value else 'has_75plus' if c.has_75plus.value else 'youngest'
                    if qualifier != 'youngest' or c.youngest.value != 'none':
                        shown_keys.add(qualifier)
    return dict(wrong=wrong, shown=[k for k in wrong if k in shown_keys],
                silent=[k for k in wrong if k not in shown_keys])


def correct(p, person, now):
    corrections = []
    current = fit(p, person)
    restated = False
    for _ in range(4):
        if current['satisfied']:
            break
        differing = [k for k in ORDER if getattr(p.plan_state.conditions, k).value != person[k]
                     and not (k == 'start_time' and (getattr(p.plan_state.conditions, k).value or 540) == max(540, person[k]))
                     and not (k == 'end_time' and person[k] is not None and getattr(p.plan_state.conditions, k).value == min(person[k], PlanContext.build(D, p.plan_state, now, None).day_end))]
        # A condition explains a violation if restoring its assumed value in
        # the true context makes a blocked activity usable (or fixes time).
        explaining = []
        for k in differing:
            if k in ('start_time', 'end_time') and current['outside']:
                explaining.append(k)
            elif current['blocked']:
                probe = true_state(p.plan_state, person)
                getattr(probe.conditions, k).value = getattr(p.plan_state.conditions, k).value
                ctx = PlanContext.build(D, probe, now, None)
                ev = assemble.Evaluator(ctx)
                if any(assemble._usable(ev.all(assemble._mode_for(ctx, D.site_of(D.activities[a]).area))[a], ctx) for a in current['blocked']):
                    explaining.append(k)
        if current['travel_outside'] and p.plan_state.origin is None:
            k, act = 'origin', action('origin', person['origin'])
        elif differing:
            k = (explaining or differing)[0]
            act = action(k, person[k])
        elif not current['coverage_any'] and not restated:
            k, restated = 'values', True
            act = action(k, ','.join(person['values']))
        else:
            break
        before = ids(p)
        p = plan(p.plan_state, now, None, act, data=D, lang='ja')
        assert p.status in ('ok', 'no_plan'), p.status
        current = fit(p, person)
        corrections.append(dict(key=k, action=act.storage_fields(), replaced=len(set(before)-set(ids(p))),
                                ids=ids(p), fit=current))
    return corrections, current


def job(args):
    person, flow = args
    original = voi.VOI_MODE, voi.VOI_MIN_CHANGED
    try:
        if flow.startswith('B-'):
            _, voi.VOI_MODE, threshold = flow.split('-')
            voi.VOI_MIN_CHANGED = int(threshold)
        voi._CACHE.clear()
        st = PlanState(intake=True, asked=['voi', 'stay_custom', 'origin'] if flow == 'B35' else ['voi'] if flow.startswith('B-') else [])
        if flow == 'C':
            st.prompted_time = True
            # visit_date actions reset prompted_time; confirm the default
            # start (None = 09:00) so this reference never asks time.
            st.conditions.start_time.status = 'confirmed'
            st.asked += ['start_time', 'party', 'has_car', 'effort', 'interest']
        now = now_for(date.fromisoformat(person['visit_date']))
        p = plan(st, now, None, data=D, lang='ja')
        questions = []
        for _ in range(30):
            if not p.status.startswith('need_'):
                break
            act = answer(p, person, flow)
            questions.append(dict(key=p.question.key if p.question else 'visit_date' if p.status == 'need_date' else 'start_time',
                                  text=p.question.text if p.question else p.notes, action=act.storage_fields()))
            p = plan(p.plan_state, now, None, act, data=D, lang='ja')
        assert p.status in ('ok', 'no_plan'), p.status
        first = fit(p, person)
        truth = PlanContext.build(D, true_state(p.plan_state, person), now, None)
        long_day = person['start_time'] <= 600 and person['end_time'] is None
        rows = [s for s in p.slots if s.activity_id or s.kind == 'lunch']
        end = p.return_leg.time if p.return_leg else rows[-1].end if rows else None
        def minutes(text):
            h, m = map(int, text.split(':')); return h*60+m
        first['spare_minutes'] = truth.end-minutes(end) if long_day and end else None
        first['addon_offered'] = bool(getattr(p, 'addon_offer', None))
        # 窓のうち体験・お昼・移動（往復を含む）で埋まっていない分（朝の空きも数える。計画37）
        if long_day and rows:
            window = truth.end - max(person['start_time'], 540)
            used = sum(minutes(s.end)-minutes(s.start) for s in rows) + sum(s.travel_minutes or 0 for s in rows)
            used += (p.return_leg.travel_minutes or 0) if p.return_leg else 0
            first['idle_minutes'] = window - used
        first_ids, first_status = ids(p), p.status
        markers = list(p.plan_state.asked)
        mismatch = premise_mismatch(p, person, questions, now)
        corrections, current = correct(p, person, now)
        fixed = p
        assumption_fix = None
        if mismatch['wrong']:
            fix_action = PlanAction(kind='set_conditions', items=[
                dict(key=k, value='sunset' if k == 'end_time' and person[k] is None else person[k])
                for k in mismatch['wrong']])
            fixed = plan(p.plan_state.model_copy(deep=True), now, None, fix_action, data=D, lang='ja')
            assert fixed.status in ('ok', 'no_plan'), fixed.status
            assumption_fix = dict(action=fix_action.storage_fields(), replaced=len(set(first_ids)-set(ids(fixed))),
                                  ids=ids(fixed), fit=fit(fixed, person))
        realistic_corrections, realistic_fit = correct(fixed, person, now)
        return dict(persona=person['id'], flow=flow, questions=questions, question_count=len(questions),
                    first_status=first_status, first_ids=first_ids, first_titles=[D.activities[a].title for a in first_ids],
                    first=first, markers=markers, corrections=corrections,
                    premise_mismatch=mismatch, assumption_fix=assumption_fix,
                    realistic_corrections=realistic_corrections,
                    realistic_gave_up=not realistic_fit['satisfied'],
                    realistic_turns=len(questions)+bool(mismatch['wrong'])+len(realistic_corrections), gave_up=not current['satisfied'],
                    total_turns=len(questions)+len(corrections))
    finally:
        voi.VOI_MODE, voi.VOI_MIN_CHANGED = original
        voi._CACHE.clear()


def summarize(rows):
    mean = lambda vals: statistics.mean(vals) if vals else None
    m = dict(n=len(rows), questions_mean=mean([r['question_count'] for r in rows]),
             questions_median=statistics.median(r['question_count'] for r in rows),
             violation_rate=mean([r['first']['violations'] > 0 for r in rows]),
             violations_mean=mean([r['first']['violations'] for r in rows]),
             corrections_mean=mean([len(r['corrections']) for r in rows]),
             replaced_mean=mean([sum(c['replaced'] for c in r['corrections']) for r in rows]),
             replacement_per_correction=mean([c['replaced'] for r in rows for c in r['corrections']]),
             gave_up=mean([r['gave_up'] for r in rows]), total_turns=mean([r['total_turns'] for r in rows]),
             skipped=dict(Counter(x for r in rows for x in r['markers'] if x.startswith(('skip:', 'premise:')))),
             asked=dict(Counter(q['key'] for r in rows for q in r['questions'])))
    spares = sorted(r['first']['spare_minutes'] for r in rows if r['first'].get('spare_minutes') is not None)
    if spares:
        q = statistics.quantiles(spares, n=4, method='inclusive') if len(spares)>1 else spares*3
        m['spare_at_return'] = dict(n=len(spares), min=min(spares), p25=q[0], median=statistics.median(spares), p75=q[2], max=max(spares), share_ge90=mean([x>=90 for x in spares]), offers=sum(r['first'].get('addon_offered', False) for r in rows if r['first'].get('spare_minutes') is not None))
    idles = sorted(r['first']['idle_minutes'] for r in rows if r['first'].get('idle_minutes') is not None)
    if idles:
        q = statistics.quantiles(idles, n=4, method='inclusive') if len(idles)>1 else idles*3
        m['idle_in_window'] = dict(n=len(idles), min=min(idles), p25=q[0], median=statistics.median(idles), p75=q[2], max=max(idles), share_ge90=mean([x>=90 for x in idles]))
    for key in ('stay', 'origin', 'start_past'):
        m['asked'].setdefault(key, 0)
    m['custom_picker_count'] = sum(any(q['action'].get('chip_id') == 'stay:custom' for q in r['questions']) for r in rows)
    m['custom_picker_rate'] = mean([any(q['action'].get('chip_id') == 'stay:custom' for q in r['questions']) for r in rows])
    for category in ('wrong', 'shown', 'silent'):
        counts = [len(r['premise_mismatch'][category]) for r in rows]
        m[category+'_rate'] = mean([n > 0 for n in counts])
        m[category+'_mean'] = mean(counts)
        m[category+'_keys'] = dict(Counter(k for r in rows for k in r['premise_mismatch'][category]))
    m['realistic_turns'] = mean([r['realistic_turns'] for r in rows])
    m['realistic_corrections_mean'] = mean([len(r['realistic_corrections']) for r in rows])
    m['assumption_fix_replaced_mean'] = mean([r['assumption_fix']['replaced'] if r['assumption_fix'] else 0 for r in rows])
    m['assumption_fix_replaced_conditional'] = mean([r['assumption_fix']['replaced'] for r in rows if r['assumption_fix']])
    m['realistic_gave_up'] = mean([r['realistic_gave_up'] for r in rows])
    for k in ('coverage_any', 'coverage_all', 'ceiling_any', 'ceiling_all', 'interest_match', 'satisfied'):
        m[k] = mean([r['first'][k] for r in rows])
    for level in ('any', 'all'):
        eligible = [r for r in rows if r['first']['ceiling_'+level]]
        m['coverage_relative_'+level] = mean([r['first']['coverage_relative_'+level] for r in eligible])
    return m


def run(people=None, workers=1):
    people = personas() if people is None else people
    jobs = [(p, flow) for p in people for flow in FLOWS]
    if workers == 1:
        rows = list(map(job, jobs))
    else:
        with mp.get_context('fork').Pool(workers) as pool:
            rows = pool.map(job, jobs, chunksize=1)
    metrics = {flow: summarize([r for r in rows if r['flow'] == flow]) for flow in FLOWS}
    groups = dict(children=lambda p: p['youngest'] != 'none', older=lambda p: p['has_75plus'],
                  wheelchair=lambda p: p['wheelchair'], no_car=lambda p: not p['has_car'],
                  solo=lambda p: p['party_size'] == 1, winter=lambda p: date.fromisoformat(p['visit_date']).month in (12, 1, 2))
    breakdown = {}
    for group, predicate in groups.items():
        selected = {p['id'] for p in people if predicate(p)}
        breakdown[group] = {f: summarize(rs) for f in FLOWS if (rs := [r for r in rows if r['flow'] == f and r['persona'] in selected])}
    a = metrics['A']
    eligible = [f for f in FLOWS if f.startswith('B-') and metrics[f]['satisfied'] >= a['satisfied']-.02-1e-12 and metrics[f]['violation_rate'] <= a['violation_rate']+.01+1e-12]
    chosen = min(eligible, key=lambda f: (metrics[f]['violation_rate'], -metrics[f]['satisfied'], metrics[f]['questions_mean'], FLOWS.index(f))) if eligible else 'B-any-1'
    return rows, dict(seed=35, n=len(people), flows=metrics, breakdown=breakdown, eligible=eligible, chosen=chosen)


def comparison_report(metrics):
    baseline = OUT / 'plan35' / 'metrics.json'
    if not baseline.exists():
        return ''
    old = json.loads(baseline.read_text())['flows']
    lines = ['# 計画35 → 計画36 比較', '',
             '同じ seed=35 の240人（希望条件は維持、別 RNG で出発地を追加）。旧値は移動を含まない指標なので違反率・満足率を直接比較できない。B35 は旧 B-any-1 の聞き取りを現行エンジンで再現し、新指標で往復移動も判定する。', '',
             '| Flow | 35 問数 | 36 問数 | 35 違反率* | 36 違反率 | 35 満足* | 36 満足 | 35 修正 | 36 修正 |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for flow, current in metrics['flows'].items():
        previous = old.get('B-any-1' if flow == 'B35' else flow)
        lines.append(f"| {flow} | {previous['questions_mean']:.2f} | {current['questions_mean']:.2f} | {previous['violation_rate']:.1%} | {current['violation_rate']:.1%} | {previous['satisfied']:.1%} | {current['satisfied']:.1%} | {previous['corrections_mean']:.2f} | {current['corrections_mean']:.2f} |")
    lines += ['', 'B35 と B-any-1 の問数差は stay の追加・custom picker・origin、および移動を考慮した後の VOI 判定差。A/C/B35 は出発地を聞かないため、新指標では移動が希望時間からはみ出す。B の残る違反には未申告の同行者条件等と、30分以内の stay 近似による希望終了超過がある。満足率は価値の一致も要求し、移動を入れると置ける体験が減る。全日程は前日現在として実行し、今日の stay は単体テストで確認する。', '', '以下に全指標・質問別件数・事例。', '']
    return '\n'.join(lines)


def report(m, people, rows):
    pct = lambda x: '—' if x is None else f'{100*x:.1f}%'
    lines = ['# 計画36 rule-based simulated intake', '',
             f"seed=35; n={m['n']}; runtime={m.get('seconds', 0):.1f}s. No LLM or network. Weather=None; now=visit day−1 20:00 JST.",
             'Start weights 8/9/10/13h=15/45/25/15; end default/15/16h=60/20/20. One child when present; party size=adults+child. Truth effort is never weakened.',
             'C confirms its default start status because the date action resets prompted_time; the value remains None (09:00).',
             'Stay chips match both true endpoints within 30 minutes, otherwise use custom. B35 uses stay_custom/origin markers (old picker; no origin). Origin RNG is separate to preserve plan35 preferences. Fit uses the true origin, rounded five-minute outbound/return travel and the raw preferred departure. All dates are tomorrow, so start_past should remain zero. UI clamps 8h to 9h and end to sunset/17h. B overlapping party attributes: children, then wheelchair, then 75+; only one card. Additional unavailable-focus cards count as questions.',
             'Violations sum unusable activities + activities outside true time + departure/return outside the true window + false no_plan. Travel checks include located lunch rows. The usable-value ceiling remains activity-based, not a search for a complete origin-aware itinerary. Coverage includes no_plan; relative coverage is conditional on a true usable ceiling (all requires all chosen values possible). Satisfaction follows the specified proxy, including impossible-value/no-plan cases.',
             'Correction size counts old activity IDs absent after the correction; means include zero corrections and give-ups. Explanatory corrections test one assumed condition in the otherwise true context. Ties use specified condition order.', '',
             '| Flow | Questions mean/median | Violation % | Violations mean | Value any/all | Relative any/all | Interest | Satisfied | Corrections | Replaced | Give up | Total turns | Wrong %/mean | Shown %/mean | Silent %/mean | Realistic turns | After-fix corrections | Fix replaced all/fixed |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for f, r in m['flows'].items():
        lines.append(f"| {f} | {r['questions_mean']:.2f}/{r['questions_median']:g} | {pct(r['violation_rate'])} | {r['violations_mean']:.2f} | {pct(r['coverage_any'])}/{pct(r['coverage_all'])} | {pct(r['coverage_relative_any'])}/{pct(r['coverage_relative_all'])} | {pct(r['interest_match'])} | {pct(r['satisfied'])} | {r['corrections_mean']:.2f} | {r['replaced_mean']:.2f} | {pct(r['gave_up'])} | {r['total_turns']:.2f} | {pct(r['wrong_rate'])}/{r['wrong_mean']:.2f} | {pct(r['shown_rate'])}/{r['shown_mean']:.2f} | {pct(r['silent_rate'])}/{r['silent_mean']:.2f} | {r['realistic_turns']:.2f} | {r['realistic_corrections_mean']:.2f} | {r['assumption_fix_replaced_mean']:.2f}/{r['assumption_fix_replaced_conditional'] or 0:.2f} |")
    spare = m['flows']['B-any-1'].get('spare_at_return')
    if spare:
        lines += ['', 'Long true window (start ≤ 10:00, end sunset), FIRST B-any-1 plan spare at return (minutes): ' + json.dumps(spare, ensure_ascii=False),
                  'Same personas, unused minutes in the window (window − activities − lunch − travel incl. the return): ' + json.dumps(m['flows']['B-any-1'].get('idle_in_window'), ensure_ascii=False), '']
    lines += ['', 'Per-question ask counts and custom picker rate: '+json.dumps({f: dict(asked=r['asked'], custom_picker_rate=r['custom_picker_rate']) for f,r in m['flows'].items()}, ensure_ascii=False), '', f"Chosen: **{m['chosen']}**. Among variants meeting the constraints, prefer lowest violation rate, then highest satisfaction, then fewest questions. Constraints: satisfied ≥ A−2 percentage points and violations ≤ A+1 point; remaining ties use flow order. Eligible: {', '.join(m['eligible']) or 'none; conservative any/1 retained'}.", '',
              '## Groups', '', '| Group | Flow | n | Questions | Violations |', '|---|---|---:|---:|---:|']
    for g, fs in m['breakdown'].items():
        for f, r in fs.items():
            lines.append(f"| {g} | {f} | {r['n']} | {r['questions_mean']:.2f} | {pct(r['violation_rate'])} |")
    lines += ['', 'Premise mismatch counts unasked conditions differing from truth, even when the plan is usable. Times compare effective UI-clamped windows. Shown means explicitly stated by B’s premise sentence (count, selected party qualifier, car, effort); all other assumptions are silent in prose, though editable in condition pills. Realistic turns = questions + one batch set_conditions turn if any mismatch + remaining usability/value corrections. Fix replaced reports old activity IDs removed, averaged over all personas / only personas needing a fix. Shown and silent rates overlap when both occur. Each session starts with a generic request (empty plan call). B asks values first, as production does; the baseline A/C engine flows ask date first. No date or values are supplied before the first question.', '', '## Wrong premise keys (personas)', '']
    for f, r in m['flows'].items():
        lines.append(f"- {f}: shown {json.dumps(r['shown_keys'])}; silent {json.dumps(r['silent_keys'])}")
    lines += ['', '## Asked and skipped', '']
    for f, r in m['flows'].items():
        lines.append(f"- {f}: asked {json.dumps(r['asked'], ensure_ascii=False)}; skipped/premises {json.dumps(r['skipped'], ensure_ascii=False)}")
    chosen = m['flows'][m['chosen']]
    lines += ['', '## Findings', '',
              f"Selected B saves {m['flows']['A']['questions_mean']-chosen['questions_mean']:.2f} questions/person; first satisfaction changes by {100*(chosen['satisfied']-m['flows']['A']['satisfied']):+.2f} points and violations by {100*(chosen['violation_rate']-m['flows']['A']['violation_rate']):+.2f} points.",
              'Feasibility thresholds are identical: that mode ignores the replacement threshold. Interest is never asked after the shared experience-card step, so these sessions do not measure the interest VOI probe.',
              'The VOI probe varies one condition at a time under current assumptions. A question can look irrelevant before a different hidden condition is disclosed; group results and the misses below expose those interactions.', '',
              'Selected-B first-plan violations (persona, truth, blocked activity titles):', '']
    by_id = {p['id']: p for p in people}
    for r in rows:
        if r['flow'] == m['chosen'] and r['first']['violations']:
            person = by_id[r['persona']]
            lines.append(f"- {r['persona']}: {json.dumps({k: person[k] for k in ORDER}, ensure_ascii=False)}; blocked={', '.join(D.activities[a].title for a in r['first']['blocked'])}; outside={r['first']['outside']}; false no_plan={r['first']['missing_plan']}")
    lines += ['', '## Examples', '']
    examples = [('adults with car summer', lambda p: p['has_car'] and p['youngest']=='none' and not p['has_75plus'] and not p['wheelchair'] and date.fromisoformat(p['visit_date']).month in (6,7,8)),
                ('children preschool', lambda p: p['youngest']=='preschool'),
                ('no car winter', lambda p: not p['has_car'] and date.fromisoformat(p['visit_date']).month in (12,1,2))]
    for label, pred in examples:
        person = next((p for p in people if pred(p)), None)
        lines += [f'### {label}', '', json.dumps(person, ensure_ascii=False), '']
        if person:
            for r in rows:
                if r['persona'] == person['id'] and r['flow'] in ('A', m['chosen'], 'C'):
                    lines += [f"- {r['flow']}: questions → {json.dumps(r['questions'], ensure_ascii=False)}; first plan → {' / '.join(r['first_titles']) or r['first_status']}; corrections → {json.dumps(r['corrections'], ensure_ascii=False)}"]
    return comparison_report(m) + '\n'.join(lines)+'\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-name', required=True)
    ap.add_argument('--n', type=int, default=240)
    ap.add_argument('--workers', type=int, default=8)
    args = ap.parse_args()
    if args.n < 1 or args.workers < 1 or Path(args.run_name).name != args.run_name:
        ap.error('positive n/workers and a single-component run-name required')
    people = personas(args.n)
    start = time.monotonic()
    rows, metrics = run(people, args.workers)
    metrics['seconds'] = round(time.monotonic()-start, 2)
    out = OUT / args.run_name
    out.mkdir(parents=True, exist_ok=True)
    for name, items in [('personas', people), ('runs', rows)]:
        (out/f'{name}.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True)+'\n' for r in items))
    (out/'metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2)+'\n')
    (out/'report.md').write_text(report(metrics, people, rows))
    print(report(metrics, people, [] ).split('## Groups')[0], flush=True)
    print(out)


if __name__ == '__main__':
    main()
