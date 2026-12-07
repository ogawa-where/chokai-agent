"""計画52：表示中の行程をコードで検証して直す共通の入口（edit_plan ツールの run_plan_edit と、ボタン適用側の run_edit）。
操作の型と文からの読み取りは read/edit_request.py、EditSpec の検査は run/edit_check.py。"""
from __future__ import annotations

import logging
import re
from dataclasses import replace
from datetime import datetime
from itertools import combinations
from typing import TYPE_CHECKING

from app.schemas.plan import Dismissed, Notice, PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.schemas.weather import WeatherContext
from app.usecases.i18n import msg_text, t
from app.usecases.planning.apply.apply_args import apply_time_texts
from app.usecases.planning.apply.condition_phrases import apply_conditions, read_conditions
from app.usecases.planning.apply.preferences import apply_action, push_edit
from app.usecases.planning.core import assemble
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.gates import evaluate, evening_ok, required_minutes
from app.usecases.planning.core.origin import explicit_origin, return_point
from app.usecases.planning.core.plan_context import PlanContext, area_name
from app.usecases.planning.core.plan_view import (
    Named,
    activities,
    by_period,
    clock,
    describe_change,
    minutes,
    period,
    title,
)
from app.usecases.planning.core.scoring import base_score, penalty, weighted
from app.usecases.planning.core.travel import distance_km, origin_minutes, round5, travel_minutes
from app.usecases.planning.core.turn_args import Applied, EditOutcome, EditSpec, PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions, resolve_reference
from app.usecases.planning.read.edit_request import (
    PlanEditOp,
    PlanEditResult,
    absent_kind_removal,
    boundary_request,
    edit_context,
    late_consent,
    ops_from_text,
    starts,
)
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.write.change_notes import logistics_note
from app.usecases.planning.write.condition_text import natural_condition_note
from app.usecases.planning.write.render import rule_text
from app.usecases.text import reply_key

if TYPE_CHECKING:
    from app.core.settings import Settings

def unchanged_time_reply(before, after, ops, lang='ja'):
    """行程が既に時刻の条件を満たす場合は、好みや変更不能として返さない。"""
    if (not before or before.status != 'ok' or after.status != 'ok'
            or before.date != after.date or before.slots != after.slots
            or not ops or any(o.op not in ('set_start', 'set_end') for o in ops)):
        return None
    notes = []
    for op in ops:
        parsed = parse_time_text(op.time or '', sun_times(after.date))
        if not parsed:
            return None
        value = parsed[0] if op.op == 'set_start' else parsed[1] if parsed[1] is not None else parsed[0]
        leg = after.departure if op.op == 'set_start' else after.return_leg
        if value is None or leg is None:
            return None
        h, m = map(int, leg.time.split(':'))
        actual = h * 60 + m
        if op.op == 'set_start':
            if actual != value:
                return None
            notes.append(f'The current departure is already {leg.time}.' if lang == 'en' else f'出発はすでに{leg.time}です。')
        else:
            if actual > value:
                return None
            notes.append(f'The current return is {leg.time}, so you can be back by {clock(value)}.' if lang == 'en'
                         else f'今の帰着は{leg.time}なので、{clock(value)}までに戻れます。')
    return (' ' if lang == 'en' else '').join(notes) + (' The itinerary stays as it is.' if lang == 'en' else '行程はそのままです。')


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


def distinct_edit_reply(text, previous, lang='ja'):
    """最終表示文で比較する。句読点や空白だけが違う返答も反復とみなす。"""
    if previous and reply_key(text) == reply_key(previous):
        return ('Changing the departure time or choosing another area may help; the current plan stays while you choose.' if lang == 'en' else '出発時刻や地域を変える方法があります。選び直す間は今のプランを残します。')
    return text


def near_sea(activity, data) -> bool:
    """海の近くの場所：海沿いの区分、海沿いの場所のすぐそば（0.6km 以内：あぽん西浜）、または 2km 以内で
    データの説明が海に触れる場所（日本海を望むねむの丘）。距離だけだと内陸の事務所の体験まで入る。"""
    site = data.site_of(activity)
    if site.zone == 'coast':
        return True
    distance = min((distance_km(site.lat, site.lon, other.lat, other.lon) for other in data.sites.values() if other.zone == 'coast'), default=99.0)
    text = activity.title + str(activity.raw.get('summary') or '')
    return distance <= 0.6 or (distance <= 2.0 and bool(re.search(r'日本海|海岸|海辺|海沿い|\b(?:sea|coast)\b', text, re.I)))


def failure_text(failures, shown, data, now, weather, lang):
    """変えられなかった理由を一節で（計画52：理由の無い「この直しを入れられません」を出さない）。"""
    reasons = [f.get('reason') for f in failures]
    en = lang == 'en'
    if 'missing_pair' in reasons:
        return ('There is no activity in both periods to switch; you could move the existing stop instead.' if en else '午前と午後の両方に体験がないため入れ替えられませんが、今ある体験を別の時間帯へ移す案があります。')
    if 'pinned' in reasons:
        return ('Every remaining stop is one you chose, so I did not remove any.' if en
                else '残っているのはどれも選んでいただいた体験なので、外していません。')
    if 'single_stop' in reasons:
        return ('There is only one stop now, so there is nothing more to remove.' if en else '今は1か所だけなので、これ以上は減らせません。')
    if 'missing_period' in reasons:
        return ('Which part of the day should it move to: morning, afternoon or evening?' if en
                else 'いつ（午前・午後・夕方）に移すかを教えてください。')
    if any(r and r.startswith('unresolved') and r != 'unresolved_or_unchanged_time' for r in reasons):
        return ('I could not tell which place you meant; tell me its number or name in the plan.' if en
                else 'どの場所のことか読み取れませんでした。プランの番号か名前で教えてください。')
    if 'unresolved_or_unchanged_time' in reasons:
        return ('I could not read a new time, or it is the same as now.' if en else '新しい時刻が読み取れないか、今と同じ時刻でした。')
    if 'no_shorter' in reasons:
        return ('No experience shorter than the current one fits this time window.' if en else '今の体験より短く済む体験で、今の時間に入るものは見つかりませんでした。')
    if 'no_matching_place' in reasons:
        target = next((f.get('target') for f in failures if f.get('reason') == 'no_matching_place'), None)
        slot = next((s for s in shown.slots if s.activity_id == target), None)
        if slot:
            name = title(slot, data, lang)
            state = shown.plan_state
            if slot.pinned or target in state.pinned.values() or target in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include):
                return (f'{name} is an experience you chose. To replace it, say “Remove {name}”.' if en else f'{name}は選んでいただいた体験なので、替えるなら「{name}を外して」と言ってください。')
            return (f'No replacement for {name} fits the current time window.' if en else f'{name}の代わりに入る体験が、今の時間には見つかりませんでした。')
        return 'No replacement fits the current time window.' if en else '代わりに入る体験が、今の時間には見つかりませんでした。'
    ctx = PlanContext.build(data, shown.plan_state, now, weather)
    return (f'Including travel and opening hours, this change does not fit in {clock(ctx.start)}–{clock(ctx.end)}.' if en
            else f'移動と営業時間を含めると、今の時間（{clock(ctx.start)}〜{clock(ctx.end)}）にはこの直しが入りません。')


_TAG_NAMES = {'mountain': ('山', 'mountain'), 'wetland_forest': ('森・湿原', 'forest or wetland'), 'water': ('水辺', 'water'),
              'faith_history': ('歴史・信仰', 'history'), 'food': ('食', 'food'), 'onsen': ('温泉', 'hot spring'),
              'snow': ('雪', 'snow'), 'drive_cycle': ('ドライブ・サイクリング', 'drive or cycling')}


def short_name(name):
    """ボタン用の短い名前（「遊佐町の無料レンタサイクル」→「無料レンタサイクル」）。"""
    if len(name) > 12 and 'の' in name:
        tail = name.rsplit('の', 1)[1]
        if len(tail) >= 4:
            return tail
    return name


def _tag_none_note(tags, lang):
    ja = '・'.join(_TAG_NAMES[x][0] for x in tags)
    en = ' / '.join(_TAG_NAMES[x][1] for x in tags)
    if lang == 'en':
        return f'No {en} experience fits this day: it is closed for the season or does not fit the time window, so I did not add one.'
    return f'{ja}の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。'


def _tag_fallback_note(tags, lang):
    ja = '・'.join(_TAG_NAMES[x][0] for x in tags)
    en = ' / '.join(_TAG_NAMES[x][1] for x in tags)
    if lang == 'en':
        return f'{en.capitalize()} experiences do not fit this day (season or time), so here is a nearby alternative, a forest or wetland walk.'
    return f'{ja}の体験は、この時期・この時間には入れられません。近い代わりに、麓の森・湿原の散策を選びました。'


def _record(turn, shown, result, reply, changed, ops, read_ops, valid_ops, failures=()):
    """単純な直し（お昼を外す など）の記録を、通常の直しと同じ形で残す。"""
    failures = list(failures)
    record = PlanEditResult(status='applied' if changed else 'unchanged', applied=[o.op for o in valid_ops] if changed else [],
                            not_applied=failures, reply=reply, changed=changed)
    result.change_note = reply
    result.first_ok = False
    result.question = None
    result.edit_result = record.model_dump()
    result.plan_state.edits.append(record.model_dump())
    result.plan_state.edits = result.plan_state.edits[-10:]
    push_edit(result.plan_state, 'ops', record.status, record.model_dump(), reply)
    turn.edit = EditOutcome('applied' if changed else 'offered', result, reply, 'ops', [])
    turn.payloads.append(result)
    return result


def _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops, packed=False):
    """「お昼いらない」：お昼の枠を外して組み直す。体験はそのまま、空いた時間は空きのまま。"""
    en = lang == 'en'
    lunch_row = next((s for s in shown.slots if s.lunch), None)
    if packed:
        if lunch_row is not None and lunch_row.lunch.packed:
            return _record(turn, shown, shown.model_copy(deep=True),
                           'Lunch is already a packed lunch.' if en else 'お昼はもうお弁当になっています。', False, ops, read_ops, [])
    elif lunch_row is None:
        reply = 'There is already no lunch slot in the plan.' if en else 'お昼の枠はもう入っていません。'
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    trial = st.model_copy(deep=True)
    trial.day.lunch_skip = not packed
    trial.day.lunch_spot = None
    trial.day.lunch_packed = packed
    trial.day.lunch_near = None
    trial.day.include = dict.fromkeys(old, 'any')
    candidate = engine.plan(trial, now, weather, data=data, lang=lang)
    got = next((s for s in candidate.slots if s.lunch), None)
    if packed and (candidate.status == 'ok' and set(old) <= set(activities(candidate)) and got is not None and got.lunch.packed):
        reply = ('Lunch is now a packed lunch you bring along. The stops stay as they are.' if en
                 else 'お昼はお弁当を持っていく形にしました。立ち寄りはそのままです。')
        return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)
    if packed:
        # お弁当の枠（長い体験の中で食べる形）に収まらないときは、お昼の枠を外して持参の一言にする。
        trial.day.lunch_skip, trial.day.lunch_packed = True, False
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if candidate.status == 'ok' and set(old) <= set(activities(candidate)) and not any(s.lunch for s in candidate.slots):
            same = [(x.activity_id, x.start) for x in candidate.slots if x.activity_id] == [(x.activity_id, x.start) for x in shown.slots if x.activity_id]
            reply = (('You will bring your own lunch, so I took the lunch slot out.' + (' The stops stay at the same times.' if same else ' The following stops moved up.')) if en
                     else 'お弁当を持っていくので、お昼の枠を外しました。' + ('ほかの予定は同じ時刻のままです。' if same else 'あとの予定を詰めました。'))
            return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)
        reply = ('A packed lunch does not fit without moving other stops, so the plan stays as it is.' if en
                 else 'お弁当にするとほかの予定が動いてしまうため、今のプランのままにしました。')
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    if candidate.status != 'ok' or not set(old) <= set(activities(candidate)) or any(s.lunch for s in candidate.slots):
        reply = ('I could not take lunch out without moving other stops, so the plan stays as it is.' if en
                 else 'お昼の枠を外すとほかの予定が動いてしまうため、今のプランのままにしました。')
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    same = [(s.activity_id, s.start) for s in candidate.slots if s.activity_id] == [(s.activity_id, s.start) for s in shown.slots if s.activity_id]
    if same:
        reply = ('I took the lunch slot out. The other stops stay at the same times, and the time is left free.' if en
                 else 'お昼の枠を外しました。ほかの予定は同じ時刻のままで、空いた時間は自由に使えます。')
    else:
        reply = ('I took the lunch slot out and moved the following stops up.' if en
                 else 'お昼の枠を外して、あとの予定を詰めました。')
    return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)


def _run_plan_edit(ops: list[PlanEditOp], turn: PlanTurn, settings: Settings | None = None, *, user_text: str = '') -> PlanPayload:
    from app.catalog.activity_store import get_planning_data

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
    # 計画59：提示済みの追加案への同意は、単なる延長の許可に読み替えない。
    if any(o.op == 'extend_evening' and o.target for o in ops) and read_ops and all(o.op == 'extend_evening' and not o.target for o in read_ops):
        read_ops = []
    if any(o.proposal is not None for o in ops):
        read_ops = []  # 確認済みの案の対象・時間帯・件数を、ボタンの短い文で読み直さない。
    ops = read_ops or ops
    ops = [PlanEditOp(op='set_lunch', target='packed' if o.op == 'remove' else o.with_) if o.target == 'L' and o.op in ('remove', 'replace') else o for o in ops]
    st = turn.current_state().model_copy(deep=True)
    st = apply_conditions(st, text, now.date(), data, turn.lang)
    found = explicit_origin(text, data, turn.lang)
    if found:
        st.origin = found
    if shown.mode == 'rain' and st.weather_mode == 'auto':
        st.weather_mode = 'rain'
    old = activities(shown)
    if len(ops) == 1 and ops[0].proposal is not None:
        spec = ops[0].proposal
        trial = prepare(spec, st, shown, data)
        trial.day.edit_area = shown.area.id if shown.area else None
        candidate = engine.plan(trial, now, weather, data=data, lang=turn.lang)
        if edit_satisfied(spec, shown, candidate, data):
            return _record(turn, shown, candidate, describe_change(shown, candidate, data, turn.lang, spec.op), True, ops, read_ops, ops)
    if any(o.kind == 'relaxed' for o in ops) or re.search(r'ゆったり|詰まっている', text):
        st.day.pace = 'slow'
    st.day.edit_area = shown.area.id if shown.area else None
    ctx = edit_context(shown, turn)
    lang = turn.lang
    if len(ops) == 1 and ops[0].op == 'add' and ops[0].target and not ops[0].when:
        named = ops[0].target if ops[0].target in data.activities else next(iter(mentions(ops[0].target, data, ctx)), None)
        if named in old:
            # 計画71 第2周：もう入っている場所を入れてと言われたら、入っている時刻だけを言う（延ばす案を出さない）
            row = old[named]
            name = title(row, data, lang) if lang == 'en' else row.title
            reply = f'{name} is already in your plan ({row.start}–{row.end}).' if lang == 'en' else f'{name}はもうプランに入っています（{row.start}〜{row.end}）。'
            return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    if any(o.op == 'set_lunch' and o.kind == 'none' for o in ops):
        return _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops)
    if len(ops) == 1 and ops[0].op == 'set_lunch' and ops[0].target == 'packed' and read_ops:
        return _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops, packed=True)
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    if lunch:
        st.day.lunch_spot = lunch.spot_id
    if st.day.edit_protected is None:
        # 追加済み→固定→表示中の固定の順（重複は最初の位置）。set で作ると並びが PYTHONHASHSEED で変わる
        st.day.edit_protected = list(dict.fromkeys([*st.day.include, *st.pinned.values(), *(a for a, s in old.items() if s.pinned)]))
    scoped_replace = any(o.op == 'replace' and o.when for o in ops)
    included = {a: row.slot if scoped_replace and row.slot in ('morning', 'afternoon') else 'any' for a, row in old.items()}
    specs, valid, failures, time_notes, already_notes = [], [], [], [], []
    consent = (('移しましょうか？' in turn.prev_assistant or 'Shall I move it to the evening?' in turn.prev_assistant) and bool(re.search(r'はい|yes', text, re.I))) or late_consent(text) or any(o.op in ('extend_evening', 'set_end') for o in ops)

    def resolve(value, allow_kind=False):
        if not value:
            return None
        if value in data.activities:
            return value
        if value.isdigit():
            return list(old)[int(value)-1] if 0 < int(value) <= len(old) else None
        names = mentions(value, data, ctx)
        if not names and allow_kind:
            tags = mentioned_tags(value)
            if tags:
                return next((a for a in old if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)), None)
        return names[0] if names else resolve_reference(value, ctx, data) if re.search(r'そこ|there|that|it', value) else None

    # 種類を端に寄せる依頼は、同種が複数あっても端の実際の場所を先に確認する。
    gone = absent_kind_removal(text, shown, data)
    if gone and any(o.op == 'remove' and o.kind and not o.target for o in ops):
        names = [_TAG_NAMES[x][1 if lang == 'en' else 0] for x in gone]
        kind_name = (' / '.join(names)) if lang == 'en' else '・'.join(names)
        note = f'There is no {kind_name} stop in the plan now, so nothing to remove.' if lang == 'en' else f'{kind_name}はもう入っていません。'
        return _record(turn, shown, shown.model_copy(deep=True), note, False, ops, read_ops, [])
    requested = boundary_request(text, data)
    if requested:
        requested_tags, first = requested
        ordered = sorted(old.values(), key=starts)
        edge = ordered[0 if first else -1] if ordered else None
        matching = [row for row in ordered if {data.activities[row.activity_id].primary_tag, data.activities[row.activity_id].secondary_tag} & set(requested_tags)]
        if edge is not None and edge in matching:
            name = title(edge, data, lang)
            edge_act = data.activities[edge.activity_id]
            shared = next((x for x in requested_tags if x in (edge_act.primary_tag, edge_act.secondary_tag)), requested_tags[0])
            kind_name = _TAG_NAMES[shared][1 if lang == 'en' else 0]
            position = ('first' if first else 'last') if lang == 'en' else ('最初' if first else '最後')
            note = f"The {position} stop is already {name} ({kind_name})." if lang == 'en' else f"{position}はもう{name}（{kind_name}）です。"
            others = [row for row in matching if row != edge]
            if others:
                def part_of_day(row):
                    minutes = int(row.start[:-3] or 0) * 60 + int(row.start[-2:]) if ':' in row.start else 0
                    return ('morning' if minutes < 720 else 'early afternoon' if minutes < 840 else 'afternoon') if lang == 'en' \
                        else ('午前' if minutes < 720 else '午後の早い時間' if minutes < 840 else '午後')
                names = [title(row, data, lang) for row in others]
                if lang == 'en':
                    note += f" {', '.join(names)} {'is' if len(names) == 1 else 'are'} also {kind_name}, but stays in the {part_of_day(others[0])} because of travel and opening hours."
                else:
                    note += f"{'、'.join(names)}も{kind_name}ですが、移動と営業時間の都合で{part_of_day(others[0])}のままです。"
            return _record(turn, shown, shown.model_copy(deep=True), note, False, ops, read_ops, [])

    # 時刻を先に変更し、内容はまとめて一度だけ組む。
    for op in sorted(ops, key=lambda o: o.op not in ('set_start', 'set_end', 'extend_evening')):
        tags = [x for x in (op.kind or '').split(',') if x in ('mountain', 'wetland_forest', 'water', 'faith_history', 'food', 'onsen', 'snow', 'drive_cycle')] or mentioned_tags(op.kind or '')
        target = resolve(op.target, allow_kind=True)
        if op.op in ('add', 'replace') and (op.kind in ('sea', 'waterfall', 'other', 'indoor', 'scenic', 'short_walk', 'water_break', 'shorter') or (op.kind and re.search(r'屋内|室内|\bindoor(?:s)?\b', op.kind, re.I))):
            # 海沿い・屋内などの施設属性は、実際に入る候補のIDへ解決する。
            anchor = next((data.activities[a].first_site for a in old), None)
            candidates = sorted(data.activities.values(), key=lambda a: travel_minutes(data, anchor, a.first_site)[0] if anchor else 0)
            if st.preferences:
                pref_ctx = PlanContext.build(data, st, now, weather)
                candidates.sort(key=lambda a: -weighted(base_score(a, pref_ctx), 0) * penalty(a, pref_ctx, [], shown.mode == 'rain'))
            matching = []
            for activity in candidates:
                if activity.id in old or activity.id in {d.id for d in st.dismissed}:
                    continue
                if op.kind == 'waterfall':
                    if not re.search(r'滝|\b(?:waterfalls?|falls)\b', activity.title, re.I):
                        continue
                elif op.kind == 'sea':
                    if not near_sea(activity, data):
                        continue
                elif op.kind == 'short_walk':
                    if not re.search(r'散策|散歩|遊歩|フットパス|walk', activity.title, re.I) or not activity.dmax or activity.dmax > 60:
                        continue
                elif op.kind == 'scenic':
                    if not data.value_tags.get(activity.id, {}).get('view'):
                        continue
                elif op.kind == 'water_break':
                    if not {activity.primary_tag, activity.secondary_tag} & {'water'} or not activity.dmax or activity.dmax > 60:
                        continue
                elif op.kind == 'shorter':
                    if not target or target not in data.activities or required_minutes(activity) >= required_minutes(data.activities[target]):
                        continue
                elif op.kind != 'other' and activity.indoor_outdoor != 'indoor':
                    continue
                matching.append(activity)
                trial_spec = EditSpec(op=op.op, target=target if op.op == 'replace' else activity.id, with_id=activity.id if op.op == 'replace' else None, when=op.when)
                trial = prepare(trial_spec, st, shown, data)
                if scoped_replace:
                    trial.day.include.update({a: row.slot for a, row in old.items()
                                              if a != target and row.slot in ('morning', 'afternoon')})
                if op.kind == 'sea':
                    trial.day.edit_area = data.site_of(activity).area
                candidate = engine.plan(trial, now, weather, data=data, lang=lang)
                if edit_satisfied(trial_spec, shown, candidate, data):
                    op = op.model_copy(update={'kind': None, 'with_': activity.id} if op.op == 'replace' else {'kind': None, 'target': activity.id})
                    target = resolve(op.target)
                    st.day.edit_area = trial.day.edit_area
                    # 施設属性で決めた場所は種類の条件で絞り直さない（「海」が滝・湧水の種類に読まれ、温泉が落ちた）。
                    tags = []
                    break
            else:
                if op.kind == 'sea' and matching:
                    # 入らない場合も海沿いの名指し操作として扱い、成立を確認した代案だけを示す。
                    # 季節・営業で閉じている場所（10月の海水浴場）は名指しにしない（理由が「移動」ではなくなる）。
                    sea_ctx = PlanContext.build(data, st, now, weather)
                    open_sea = [a for a in matching if not evaluate(a, sea_ctx, rain_mode=shown.mode == 'rain').block]
                    if not open_sea:
                        failures.append({'op': op.op, 'reason': 'sea_closed'})
                        continue
                    activity = open_sea[0]
                    op = op.model_copy(update={'kind': None, 'target': activity.id})
                    target = activity.id
                    tags = []
                    st.day.edit_area = data.site_of(activity).area
                else:
                    failures.append({'op': op.op, 'target': target, 'reason': 'no_shorter' if op.kind == 'shorter' else 'no_matching_place'})
                    continue
        if op.kind and op.kind != 'one' and not tags and op.op in ('add', 'more', 'replace'):
            failures.append({'op': op.op, 'reason': 'unresolved_kind'})
            continue
        if op.kind == 'missing_pair':
            failures.append({'op': op.op, 'reason': 'missing_pair'})
            continue
        if op.op == 'set_lunch' and op.kind in ('longer', 'earlier', 'local', 'light'):
            failures.append({'op': op.op, 'reason': 'lunch_' + op.kind})
            continue
        if op.op == 'fewer' and op.when and not any(row.slot == op.when for row in old.values()):
            already_notes.append('There is no stop in that period to remove.' if lang == 'en' else 'その時間帯には減らす体験がありません。')
            continue
        if op.op == 'fewer' and op.kind == 'one' and sum(row.slot == op.when for row in old.values()) <= 1:
            already_notes.append('There is already at most one afternoon stop.' if lang == 'en' else '午後の立ち寄りはすでに1か所以下です。')
            continue
        if op.op == 'move' and op.when and target in old:
            slots_in_order = sorted(old.values(), key=lambda x: int(x.start.replace(':', '')))
            last = slots_in_order[-1].activity_id == target
            if period(old[target], 'en') == op.when and (last or not re.search(r'最後|後回し|\b(?:last|at the end)\b', text, re.I)):
                # 計画52：もう望みの時間帯（と最後）にあるなら、直さずにそう言う（行き止まりの拒否文にしない）。
                slot = old[target]
                name = title(slot, data, lang)
                label = op.when if lang == 'en' else {'morning': '午前', 'afternoon': '午後', 'evening': '夕方'}[op.when]
                already_notes.append((f'{name} is already in the {label} ({slot.start}–{slot.end})' + (', as the last stop.' if last else '.')) if lang == 'en'
                                     else f'{name}はもう{label}（{slot.start}〜{slot.end}）に入っています' + ('。最後の立ち寄りです。' if last else '。'))
                continue
        if op.op == 'move' and not op.when:
            failures.append({'op': op.op, 'reason': 'missing_period'})
            continue
        if op.op == 'replace' and not resolve(op.with_) and not (mentioned_tags(op.with_ or '') or tags):
            failures.append({'op': op.op, 'reason': 'unresolved_replacement'})
            continue
        spec = None
        if op.op in ('set_start', 'set_end') or (op.op == 'extend_evening' and op.time):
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
                    applied.state = st  # noqa: B023 - act はこの分岐の中だけで呼ぶ
                    return True
                except ValueError:
                    return False
            time_phrase = op.time or text
            resolved_time = parse_time_text(time_phrase, sun_times(st.conditions.visit_date.value or now.date()))
            if key == 'end' and resolved_time and resolved_time[1] is None and resolved_time[0] is not None:
                time_phrase = 'until ' + clock(resolved_time[0])
            apply_time_texts(PlanDayArgs(**{key + '_text': time_phrase}), applied, now.date(), now.hour*60+now.minute, act, lang=lang)
            if applied.warnings and any(x.startswith('start_time:') for x in applied.dropped):
                failures.append({'op': op.op, 'reason': 'start_early'})
                continue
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
            # 計画59：延長の許可だけでは新しい体験を足さない。
            if not re.search(r'もっと|入れて|足して|寄りたい|追加|\b(?:more|add|visit)\b', text, re.I) and not any(x.op in ('more', 'add') for x in ops):
                st.day.evening_until = 1290
                valid.append(op)
                continue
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
            removable = sorted(old, key=lambda a: (a in protected,
                not bool(re.search(r'散策|散歩|遊歩|フットパス|walk', data.activities[a].title, re.I)) if op.kind == 'relaxed' else False,
                -int(old[a].start.replace(':', ''))))
            in_period = [a for a in removable if not op.when or old[a].slot == op.when]
            removable = [a for a in in_period if a not in protected or len(old) == 1][:(op.count or 1)]
            if not removable and len(old) > 1:
                # 計画52：残りがどれも名指しの場所（「主な体験はこの2か所」）でも、減らす依頼は通す。カードで選んだ
                # 体験（pinned）は残し、名指しの中では後の時間帯のもの（終わりの側）から外す（L2-JA-EDIT-009）。
                card = set(st.pinned.values()) | {a for a, s in old.items() if s.pinned}
                removable = [a for a in in_period if a not in card][:min(op.count or 1, len(old) - 1)]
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
                included = dict.fromkeys(keep, 'any')
                spec = EditSpec(op='keep', keep=keep)
        elif op.op == 'more' or (op.op == 'add' and not target and tags):
            spec = EditSpec(op='add_one', tags=tags, when=op.when)
        elif op.op == 'remove' and target and target not in old:
            st.dismissed = [x for x in st.dismissed if x.id != target] + [Dismissed(id=target)]
            name = title(Named(target, data.activities[target].title), data, lang)
            already_notes.append(f'{name} is not in the current plan. I will leave it out in this conversation.' if lang == 'en'
                                 else f'{name}は今のプランに入っていません。この会話では入れないようにしますね。')
            continue
        elif op.op in ('add', 'remove', 'replace', 'move') and target:
            spec = EditSpec(op=op.op, target=target, with_id=resolve(op.with_), tags=mentioned_tags(op.with_ or '') or tags, when=op.when)
            if op.op in ('remove', 'replace'):
                included.pop(target, None)
            if op.op in ('add', 'move'):
                included[target] = op.when or 'any'
            if spec.with_id:
                included[spec.with_id] = op.when or 'any'
                st.day.edit_protected.append(spec.with_id)
            if op.op == 'add':
                st.day.edit_protected.append(target)
        elif op.op == 'set_lunch':
            st.day.lunch_skip = False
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
            prepared = prepare(spec, st, shown, data)
            st = prepared
            if op.op == 'fewer':
                for dismissed in st.dismissed:
                    if dismissed.id in old and dismissed.id not in spec.keep:
                        dismissed.automatic = True
            if spec.op == 'add_one' and (op.count or 1) > 1:
                for _ in range((op.count or 1) - 1):
                    st = prepare(spec, st, shown, data)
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
    stable = bool(valid) and all(o.op in ('set_start', 'set_end') or (o.op == 'extend_evening' and not o.target) for o in valid) and not specs
    if stable:
        st.day.keep_only = list(old)
        # 計画59：保持候補は必須条件にしない。新しい時間に入らない分は外せる。
        st.day.include = {}
    if unchanged_time_reply(shown, shown, ops, lang):
        # 既に間に合う行程を組み直すと、滞在時間などまで変わり得る。条件だけを更新する。
        result = shown.model_copy(deep=True)
        result.plan_state.conditions = st.conditions.model_copy(deep=True)
        result.plan_state.day.evening_until = st.day.evening_until
    else:
        result = engine.plan(st, now, weather, data=data, lang=lang) if valid else shown.model_copy(deep=True)
    time_removals = set()
    if time_notes and (result.status != 'ok' or not activities(result) or not set(included) <= set(activities(result))):
        # 時間に収まる利用者の選択を優先し、外れたものは却下にしない。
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
                candidate = engine.plan(trial, now, weather, data=data, lang=lang)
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
            result = engine.plan(st, now, weather, data=data, lang=lang)
            if result.status == 'ok':
                break
    options = []
    refusal_text = ''
    lunch_requested = any(o.op == 'set_lunch' for o in valid)
    scenic_lunch = lunch_requested and bool(re.search(r'景色|scenic|view', text, re.I))
    if lunch_requested:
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
            candidate = engine.plan(trial, now, weather, data=data, lang=lang)
            found = next((s.lunch for s in candidate.slots if s.lunch and s.lunch.spot_id == spot.id), None)
            if candidate.status != 'ok' or not found or not set(included) <= set(activities(candidate)) or not on_route(candidate, spot, PlanContext.build(data, trial, now, weather)):
                continue
            options.append((found.name or spot.id, EditSpec(op='lunch', target=spot.id)))
            if ((scenic_lunch and not current_scenic and len(options) == 1)
                    or (not lunch and not any(s.lunch and s.lunch.spot_id for s in result.slots))):
                result = candidate
            if len(options) >= 2:
                break
        if not options:
            options.append(('Bring a packed lunch' if lang == 'en' else 'お弁当を持っていく', EditSpec(op='lunch', target='packed')))
    if lunch_requested and not specs and not time_notes:
        selected_lunch = next((s.lunch for s in result.slots if s.lunch and (s.lunch.spot_id or s.lunch.packed)), None)
        explicit_lunch = next((o for o in valid if o.op == 'set_lunch' and o.target), None)
        if not selected_lunch or (lunch and not explicit_lunch and (not scenic_lunch or current_scenic)):
            result = shown.model_copy(deep=True)
    baseline = shown.model_copy(deep=True)
    baseline.slots = [s for s in baseline.slots if not s.activity_id or s.activity_id in included]
    def base_for(spec):
        return baseline if spec.op in ('add', 'add_one', 'move', 'extend', 'shorten') else shown
    def satisfied(spec, after):
        return edit_satisfied(spec, base_for(spec), after, data)
    # 複数追加は、昼に一つ入っただけでも残りを同意済みの夕方まで試す。
    requested_more = sum(o.count or 1 for o in valid if o.op == 'more')
    if consent and requested_more and len(activities(result)) < len(activities(baseline)) + requested_more:
        trial = st.model_copy(deep=True)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if (candidate.status == 'ok' and set(activities(baseline)) <= set(activities(candidate))
                and len(activities(candidate)) > len(activities(result)) and candidate.return_leg):
            h, m = map(int, candidate.return_leg.time.split(':'))
            until = ((h * 60 + m + 9) // 10) * 10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            verified = engine.plan(trial, now, weather, data=data, lang=lang)
            if verified.status == 'ok' and set(activities(candidate)) <= set(activities(verified)):
                result = verified
    # 追加が入らなければ既存の延長試行を使う。同意がある場合だけ自動で採用する。
    for op, spec in specs:
        if spec.op in ('add_one', 'add', 'move') and (not satisfied(spec, result) or (spec.op == 'add' and spec.target in old)):
            outcome = run_edit(spec, st, base_for(spec), now, weather, data, lang)
            options = outcome.options
            refusal_text = re.sub(r'\.([A-Z])', r'. \1', outcome.text) if lang == 'en' else outcome.text
            extension = next((s for _, s in options if s and s.op == 'extend'), None)
            if consent and extension:
                outcome = run_edit(extension, st, base_for(spec), now, weather, data, lang)
            candidate = outcome.payload
            if all(satisfied(other, candidate) for _, other in specs if other.op != 'add_one'):
                result = candidate
            elif outcome.status != 'applied' and result.status != 'ok' and not time_notes:
                # 計画52：名指しの追加が入らないときは、まとめて組んだ失敗の行程（no_plan）で一般の拒否文に
                # 置き換えない。その場所の理由（「丸池様は今の時間では入りません」）と確かめた案を残す。
                result = shown.model_copy(deep=True)
        if not satisfied(spec, result) or (spec.op == 'add_one' and len(activities(result)) - len(activities(baseline)) < (op.count or 1)):
            failures.append({'op': op.op, 'reason': 'time_window_or_gate'})
    guarded = guard_rebuild(shown, result, st, now, weather, data, lang, allowed_removals=requested_removals | time_removals)
    if guarded:
        result = guarded.payload
        refusal_text = guarded.text
        options = guarded.options
        failures += [{'op': o.op, 'reason': 'no_feasible_plan'} for o in valid]
    if result.status != 'ok' or (shown.area and result.area and shown.area.id != result.area.id and not time_notes):
        result = shown.model_copy(deep=True)
        failures += [{'op': o.op, 'reason': 'no_feasible_plan'} for o in valid]
    if lunch and result.status == 'ok' and not any(s.lunch and s.lunch.spot_id for s in result.slots):
        # 元のお昼だけが営業時間・移動に合わなくなったら、体験を保持して近くを探す。
        alternate = result.plan_state.model_copy(deep=True)
        alternate.day.lunch_spot = None
        alternate.day.lunch_search_extra = 30
        candidate = engine.plan(alternate, now, weather, data=data, lang=lang)
        if candidate.status == 'ok' and set(activities(result)) <= set(activities(candidate)) and any(s.lunch and s.lunch.spot_id for s in candidate.slots):
            result = candidate
    changed = [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in result.slots] != [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in shown.slots] or result.plan_state.conditions != shown.plan_state.conditions or (stable and result.plan_state.day.evening_until != shown.plan_state.day.evening_until)
    if lang == 'en':
        reply = '; '.join(n.rstrip('.') for n in time_notes) + ('.' if time_notes else '')
    else:
        reply = '、'.join([*(n.removesuffix('しました。') for n in time_notes[:-1]), *time_notes[-1:]])
    if changed:
        shortened = next((spec.target for _, spec in specs if spec.op == 'shorten' and spec.target in activities(result)), None)
        if shortened:
            slot = activities(result)[shortened]
            reply += (f'Shortened {title(slot, data, lang)} to {data.activities[shortened].dmin} minutes.' if lang == 'en' else f'{title(slot, data, lang)}を{data.activities[shortened].dmin}分の短いコースにしました。')
        elif set(activities(result)) != set(old) or (not time_notes and not lunch_requested):
            reply += (' ' if reply and lang == 'en' else '') + describe_change(shown, result, data, lang, 'remove' if any(o.op in ('remove', 'fewer') for o in valid) else 'time' if time_notes else None)
        if result.plan_state.day.evening_until and result.plan_state.day.evening_until != shown.plan_state.day.evening_until and not any(o.op == 'set_end' or (o.op == 'extend_evening' and o.time) for o in valid):
            until = result.return_leg.time if result.return_leg else clock(result.plan_state.day.evening_until)
            reply = re.sub(r'（帰着 [0-9:]+）| \(back at [0-9:]+\)| Back at [0-9:]+\.|帰着は[0-9:]+です。', '', reply)
            reply = (f'Extended your return to around {until}. ' if lang == 'en' else f'帰りを{until}ごろまで延ばしました。') + reply
        new_lunch = next((s.lunch for s in result.slots if s.lunch and s.lunch.spot_id), None)
        if lunch and new_lunch and lunch.spot_id == new_lunch.spot_id and any(o.op in ('fewer', 'remove', 'set_lunch') for o in valid):
            reply += f' Lunch stays at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}.' if lang == 'en' else (f'お昼の{lunch.name}は食事だけなのでそのままです。' if '温泉' in text else f'お昼は{lunch.name}のままです。')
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
            remaining = [a for a in data.activities.values() if a.id not in activities(result) and (not result.area or data.site_of(a).area == result.area.id)]
            night = [a for a in remaining if not evaluate(a, context, rain_mode=result.mode == 'rain').block and evening_ok(a, context, context.base_end, context.base_end + (a.dmin or 60))]
            dismissed_night = [data.activities[d.id] for d in result.plan_state.dismissed if d.automatic and d.id in data.activities and evening_ok(data.activities[d.id], context, context.base_end, context.base_end + (data.activities[d.id].dmin or 60))]
            if consent and dismissed_night:
                for activity in dismissed_night[:2]:
                    restore = EditSpec(op='add', target=activity.id)
                    trial = prepare(restore, result.plan_state, result, data)
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = engine.plan(trial, now, weather, data=data, lang=lang)
                    if candidate.status != 'ok' or not set(activities(result)) < set(activities(candidate)) or not edit_satisfied(restore, result, candidate, data):
                        continue
                    name = title(Named(activity.id, activity.title), data, lang)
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
        reply = failure_text(failures, shown, data, now, weather, lang)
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
    explicit_lunch = next((o for o in ops if o.op == 'set_lunch' and o.target in data.lunch_spots), None)
    if explicit_lunch:
        selected = next((s.lunch.spot_id for s in result.slots if s.lunch and s.lunch.spot_id), None)
        if selected != explicit_lunch.target:
            name = data.lunch_spots[explicit_lunch.target].name.get(lang, explicit_lunch.target)
            reply = (f'{name} does not fit the current route and opening hours. Lunch stays as shown.' if lang == 'en'
                     else f'{name}は今の移動と営業時間に合わないため、お昼は表示中の場所のままです。')
    if already_notes and not valid:
        reply = (' ' if lang == 'en' else '').join(already_notes)
        result.question = None
    if lunch_requested and options and not result.question:
        result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=spec.dumps())) for label, spec in options if spec])
    # 時刻の変更には削除の案を出さない（計画52 task15：入らなければ新しい時間で組み直す）。
    if not changed and result.question and all(x.action.kind == 'skip_question' for x in result.question.options) and len(old) > 1 and not any(f['reason'] == 'no_shorter' for f in failures) and not any(o.op in ('more', 'add') for o in valid) and not time_notes and not any(o.op in ('set_start', 'set_end') for o in ops):
        # 何も変えられないときも、実際に成立した最小の削除案を一つ示す。
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in reversed(old):
            if aid in protected:
                continue
            alternative = EditSpec(op='remove', target=aid)
            candidate = engine.plan(prepare(alternative, shown.plan_state, shown, data), now, weather, data=data, lang=lang)
            if edit_satisfied(alternative, shown, candidate, data):
                result.question.options.insert(0, QuestionOption(label=('Remove ' + title(old[aid], data, lang)) if lang == 'en' else title(old[aid], data, lang) + 'を外す', action=PlanAction(kind='edit', value=alternative.dumps())))
                break
    wants_more = any(o.op in ('more', 'add') for o in valid)
    if wants_more and not any(o.kind or o.target for o in ops):
        options = [(label, spec) for label, spec in options if spec and spec.op not in ('remove', 'keep', 'replace')]
        if result.question:
            result.question.options = [o for o in result.question.options if o.action.kind == 'skip_question' or (o.action.kind == 'edit' and EditSpec.loads(o.action.value).op not in ('remove', 'keep', 'replace'))]
            if not result.question.options:
                result.question.options = [QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))]
    if already_notes:
        result.plan_state.dismissed = st.dismissed
    result.plan_state.day.edit_area = None
    result.first_ok = False
    if not stable:
        result.addon_offer = None
    # 計画59：移動・時刻の変更では、外れた理由や帰着の文を省略しない。
    # それ以外の編集は、カード用に問いも含めて最大三文に収める。
    if lang == 'en':
        reply = re.sub(r'\.([A-Z])', r'. \1', reply)
    if not changed and not lunch_requested:
        first = re.split(r'(?<=。)|(?<=\.)\s+', refusal_text or reply)[0]
        choices = [(label, spec) for label, spec in options if spec][:2]
        if choices:
            offer = (' You can choose ' + ' or '.join(label for label, _ in choices) + '.' if lang == 'en' else '「' + '」か「'.join(label for label, _ in choices) + '」なら選べます。')
            if any(spec.op == 'extend' for _, spec in choices):
                # 確かめた延長の時刻があれば、その時刻を言う（計画39：「終わりを17:50まで延ばせば入れられます」）。
                until = re.search(r'終わりを([0-9:]+)まで延ばせば|extend the day until ([0-9:]+)', refusal_text or '')
                if until:
                    offer = (f' Extending the day until {until[2] or until[1]} would make it fit.' if lang == 'en' else f'終わりを{until[1] or until[2]}まで延ばせば入れられます。') + offer
                else:
                    offer = (' Extending the day would make it fit. ' if lang == 'en' else '帰りを延ばせば入れられます。') + offer
            reply = first + offer
        else:
            labels = [o.label for o in result.question.options if o.action.kind != 'skip_question'] if result.question else []
            reply = first + ((' You can choose ' + ' or '.join(labels[:2]) + '.') if lang == 'en' else '「' + '」か「'.join(labels[:2]) + '」なら選べます。') if labels else first
    if wants_more and not changed and not options and not guarded and not any(o.kind or o.target for o in ops):
        context = PlanContext.build(data, result.plan_state, now, weather)
        remaining = [a for a in data.activities.values() if a.id not in old
                     and (not shown.area or data.site_of(a).area == shown.area.id)
                     and not evaluate(a, context, rain_mode=shown.mode == 'rain').block]
        if not remaining:
            reply = (f'All available places in this area already fit within {clock(context.start)}–{clock(context.end)}; there are no more to add.' if lang == 'en' else f'この地域で、この時間（{clock(context.start)}〜{clock(context.end)}）に入る場所はもう全部入っています。')
    sea_request = any(o.kind == 'sea' for o in ops)
    if not changed and sea_request:
        # 計画52：海の近くの追加が入らないときは、本当の理由（季節・営業か、時間と移動か）と確かめた案を言う。
        first, *tail = re.split(r'(?<=。)|(?<=\.)\s+', reply)
        sea_choices = [o.label for o in result.question.options if o.action.kind == 'edit'] if result.question else []
        if any(f.get('reason') == 'sea_closed' for f in failures):
            head = ('Places by the sea are closed for the season or not open on this day.' if lang == 'en'
                    else '海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。')
        else:
            head = ('A coastal stop does not fit the travel time in this window.' if lang == 'en' else '海の近くの場所は、この時間では移動が合いません。')
            sea_target = next((o.target for o in valid if o.target in data.activities and near_sea(data.activities[o.target], data)), None)
            if sea_target:
                window_ctx = PlanContext.build(data, shown.plan_state, now, weather)
                name = title(Named(sea_target, data.activities[sea_target].name(lang)), data, lang)
                head = (f'{name}, by the sea, does not fit in the current time window ({clock(window_ctx.start)}–{clock(window_ctx.end)}).' if lang == 'en'
                        else f'海の近くの{name}は、今の時間（{clock(window_ctx.start)}〜{clock(window_ctx.end)}）には入りません。')
        tail = [x.strip() for x in tail if x.strip()]
        if not sea_choices:
            tail = [('No other verified option fits, including a later return or another area; the current plan stays.' if lang == 'en'
                     else '帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。')]
        reply = head + (' ' if lang == 'en' else '') + (' ' if lang == 'en' else '').join(tail)
    if guarded and time_notes:
        reply = guarded.text
        if not result.question or not any(o.action.kind != 'skip_question' for o in result.question.options):
            result.question = Question(kind='edit', key='edit', text='', options=[QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))])
        if any(o.op == 'set_end' for o in ops):
            end = clock(st.conditions.end_time.value or 0)
            names = (' / ').join(title(row, data, lang) for row in old.values())
            reply = (f'{names} cannot fit before {end}, including travel from the current departure. No shorter itinerary was verified; the displayed plan stays.' if lang == 'en'
                     else f'今の出発から{end}までには、移動を含めて{names}が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。')
    recent = [e.get('reply', '') for e in shown.plan_state.edits[-3:]]
    recent += turn.recent_assistant[-3:] + [turn.prev_assistant, shown.change_note or '']
    single_fewer = len(old) == 1 and any(o.op == 'fewer' for o in ops) and not changed
    repeated = any(reply_key(reply) == reply_key(p) for p in recent if p)
    concrete = result.question and any(o.action.kind == 'edit' for o in result.question.options)
    if single_fewer or (wants_more and not changed and (not concrete or repeated) and not any(o.kind == 'sea' for o in ops)):
        candidates = sorted(data.activities.values(), key=lambda a: (
            bool(shown.area and data.site_of(a).area != shown.area.id), required_minutes(a), a.id))
        proposals = []
        wanted_tags = [x for o in valid for x in (o.kind or '').split(',') if x in ('mountain', 'wetland_forest', 'water', 'faith_history', 'food', 'onsen', 'snow', 'drive_cycle')] if wants_more else []
        tag_sets = [wanted_tags] + ([['wetland_forest']] if wanted_tags == ['mountain'] else [])
        used_tags = []
        for tag_set in tag_sets:
            used_tags = tag_set
            for activity in candidates:
                if activity.id in old or activity.id in {d.id for d in st.dismissed}:
                    continue
                if single_fewer and required_minutes(activity) >= required_minutes(data.activities[next(iter(old))]):
                    continue
                if not single_fewer and len(old) >= 4:
                    continue
                if tag_set and not {activity.primary_tag, activity.secondary_tag} & set(tag_set):
                    continue
                spec = EditSpec(op='replace', target=next(iter(old)), with_id=activity.id) if single_fewer else EditSpec(op='add', target=activity.id)
                trial = prepare(spec, shown.plan_state, shown, data)
                trial.day.edit_area = shown.area.id if shown.area else data.site_of(activity).area
                candidate = engine.plan(trial, now, weather, data=data, lang=lang)
                if not edit_satisfied(spec, shown, candidate, data) and wants_more:
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = engine.plan(trial, now, weather, data=data, lang=lang)
                    if edit_satisfied(spec, shown, candidate, data) and candidate.return_leg:
                        spec = EditSpec(op='extend', until=minutes(candidate.return_leg.time), keep=list(activities(candidate)), counts=trial.day.counts)
                        replay = run_edit(spec, shown.plan_state, shown, now, weather, data, lang)
                        candidate = replay.payload
                shortened_ids = []
                if not single_fewer and not edit_satisfied(spec, shown, candidate, data):
                    shortened_ids = [a for a in old if data.activities[a].dmin and data.activities[a].dmax and data.activities[a].dmin < data.activities[a].dmax and a not in shown.plan_state.day.short_activities]
                    if shortened_ids:
                        trial.day.short_activities = list(dict.fromkeys([*trial.day.short_activities, *shortened_ids]))
                        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
                        if edit_satisfied(spec, shown, candidate, data) and candidate.return_leg:
                            spec = EditSpec(op='extend', until=minutes(candidate.return_leg.time), keep=list(activities(candidate)), short_ids=shortened_ids, counts=trial.day.counts)
                            candidate = run_edit(spec, shown.plan_state, shown, now, weather, data, lang).payload
                if not activities(candidate) or not edit_satisfied(spec, shown, candidate, data):
                    continue
                name = title(activities(candidate)[activity.id], data, lang)
                duration = required_minutes(activity)
                duration_text = f'{duration // 60}時間' if duration % 60 == 0 else f'{duration}分'
                label = f'{name} ({duration} min)' if lang == 'en' else f'{name}（{duration_text}）'
                button = f'Add {name}' if lang == 'en' else f'{short_name(name)}を足す'
                lead = ''
                if shortened_ids:
                    names = (' and ' if lang == 'en' else 'と').join(title(old[a], data, lang) for a in shortened_ids)
                    lead = (f'shorten {names}, and add ' if lang == 'en' else f'{names}を短くして、')
                    button = f'Shorten and add {name}' if lang == 'en' else f'短くして{short_name(name)}を足す'
                if any(label in p for p in recent):
                    continue
                proposals.append((label, spec, button, lead))
                break
            if proposals:
                break
        if proposals:
            label, spec, button, lead = proposals[0]
            options = [(button, spec)]
            arrival = candidate.return_leg.time if candidate.return_leg else max((s.end for s in activities(candidate).values()), key=lambda v: int(v.replace(":", "")))
            result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=button, action=PlanAction(kind='edit', value=spec.dumps()))])
            if single_fewer:
                reply = (f'There is only one stop now. You can replace it with {label} for a shorter visit. Replace it?' if lang == 'en' else f'今は1か所だけです。短めにするなら、{label}に替えられます。替えますか？')
            elif consent and len(old) < 2 and not guarded and not shortened_ids:
                result = candidate
                changed = True
                reply = (f'Extended your return to {arrival} and {lead or "added "}{label}.' if lang == 'en' else f'帰りを{arrival}まで延ばして、{lead}{label}を入れました。')
            else:
                reply = (f'You can {lead or "add "}{label} (back at {arrival}). Add it?' if lang == 'en' else f'{lead}{label}を足せます（帰着 {arrival}）。入れますか？')
                if wanted_tags and used_tags != wanted_tags:
                    reply = _tag_fallback_note(wanted_tags, lang) + (' ' if lang == 'en' else '') + reply
                if consent and len(old) >= 2 and refusal_text:
                    first = re.split(r'(?<=。)|(?<=\.)\s+', refusal_text)[0]
                    reply = first + (' ' if lang == 'en' else '') + reply
        elif single_fewer:
            reply = ('There is only one stop now, and no shorter replacement fits this time window. You can change the departure time or area.' if lang == 'en' else '今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。')
        elif wants_more and concrete:
            choices = [o.label for o in result.question.options if o.action.kind == 'edit']
            reply = ('The verified option is ' + ' or '.join(choices) + '; it includes travel and opening hours. Shall I apply it?' if lang == 'en' else '移動と営業時間を確かめて成立した案は「' + '」か「'.join(choices) + '」です。この案で組み直しますか？')
        elif wants_more and wanted_tags:
            reply = _tag_none_note(wanted_tags, lang)
        elif wants_more:
            context = PlanContext.build(data, result.plan_state, now, weather)
            window = f'{clock(context.start)}–{clock(context.end)}' if lang == 'en' else f'{clock(context.start)}〜{clock(context.end)}'
            explanation = (f'Within {window}, no additional stop anywhere in the park fits travel, opening hours and seasonal access, even with a later return.' if lang == 'en' else f'今の時間（{window}）から帰りを延ばして公園全域を調べても、移動・営業時間・季節の通行条件に合う追加の立ち寄り先がありません。')
            reply = (refusal_text.split('。')[0] + '。' + explanation if guarded and lang == 'ja' else refusal_text.split('.')[0] + '. ' + explanation if guarded else explanation)
    if already_notes and not changed and not specs and not time_notes and not lunch_requested:
        # 頼まれた形にもうなっている。案のボタンは出さない（このままで良い）。
        reply = (' ' if lang == 'en' else '').join(already_notes)
        result.question = None
    lunch_failure = next((f['reason'] for f in failures if f['reason'].startswith('lunch_')), None)
    if lunch_failure:
        reason = {
            'lunch_light': ('Lunch cannot be shortened by the current planner.', '昼食だけの時間短縮はできません。'),
            'lunch_longer': ('Lunch duration is fixed in the current planner.', '今のプランでは昼食の長さが固定のため、昼食だけは延ばせません。'),
            'lunch_earlier': ('Lunch time is set by the activity order in the current planner.', '今のプランでは体験の順序に合わせて昼食時刻を決めるため、昼食だけは早められません。'),
            'lunch_local': ('The lunch data does not confirm which local dishes are served.', '昼食のデータでは地元料理の提供を確かめられないため、料理を指定して替えられません。'),
        }[lunch_failure]
        alternative = {
            'lunch_light': (' No verified light-meal alternative is available.', f'昼食は{lunch.name}のままです。軽食の候補は資料にありませんでした。' if lunch else '軽食の候補は資料にありませんでした。'),
            'lunch_longer': (' You could reduce an afternoon stop to leave more time for your meal.', '午後の立ち寄りを減らして食事に余裕を作る案があります。'),
            'lunch_earlier': (' You could reduce a morning stop to reach lunch sooner.', '午前の立ち寄りを減らして昼食に早めに向かう案があります。'),
            'lunch_local': (' You could ask the current lunch venue about its local dishes on the day.', '今のお昼の施設で、当日の地元料理を確認する案があります。'),
        }[lunch_failure][0 if lang == 'en' else 1]
        explanation = reason[0 if lang == 'en' else 1]
        reply = explanation + alternative
        result.question = None
    time_ack = unchanged_time_reply(shown, result, ops, lang)
    if time_ack:
        reply = time_ack
        result.question = None
        failures = [f for f in failures if f['reason'] != 'unresolved_or_unchanged_time']
    if stable and not guarded and not time_ack:
        reply = (' '.join(time_notes) + (' ' if time_notes else '') if lang == 'en' else ''.join(time_notes)) + logistics_note(shown, result, [], data, lang)
        result.question = None
        result.plan_state.day.keep_only = None
    elif not stable:
        reply = compact_edit_reply(reply, lang)
    previous = recent
    if lunch_requested and not changed and lunch and any(reply_key(reply) == reply_key(p) for p in previous if p):
        # 計画52：同じお昼の依頼の繰り返しは、出発時刻の一般の案ではなく、お昼の事情と選べる案で言い直す。
        name = data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name) if lunch.spot_id in data.lunch_spots else lunch.name
        others = [label for label, spec in options if spec and spec.target != 'packed']
        if lang == 'en':
            variants = [f"I'm keeping lunch at {name}: it is the experience-linked lunch spot that fits your route and opening hours."
                        + (f" You can switch to {' or '.join(others)} below." if others else ' If you prefer, choose a packed lunch below.'),
                        f'{name} stays as your lunch stop.' + (f" Other verified choices: {' or '.join(others)}." if others else ' The only other verified choice is a packed lunch.')]
        else:
            variants = [f'お昼は{name}にしています。行程の途中で、移動と営業時間に合う体験つきのお昼の場所です。'
                        + (f"「{'」か「'.join(others)}」にも替えられます。" if others else 'お弁当にするなら下から選べます。'),
                        f'お昼の場所は{name}のままです。' + (f"確かめたほかの案は「{'」か「'.join(others)}」です。" if others else '確かめたほかの案はお弁当だけです。')]
        reply = next((v for v in variants if not any(reply_key(v) == reply_key(p) for p in previous if p)), reply)
    if lunch_failure and any(reply_key(reply) == reply_key(p) for p in previous if p):
        reply = alternative.strip() + (' ' if lang == 'en' else '') + explanation
    if not time_ack and not lunch_failure and not already_notes and any(reply_key(reply) == reply_key(p) for p in previous if p):
        reply = distinct_edit_reply(reply, next(p for p in previous if p and reply_key(reply) == reply_key(p)), lang)
    # 帰路だけが日の入りを越える場合も同じ注意を一度だけ表示する。
    context = PlanContext.build(data, result.plan_state, now, weather)
    if result.return_leg and int(result.return_leg.time.split(':')[0]) * 60 + int(result.return_leg.time.split(':')[1]) > context.sun.sunset and not any(n.rule_id == 'PLAN-EVENING' for n in result.day_checks):
        result.day_checks.append(Notice(rule_id='PLAN-EVENING', level='check', what=t('note.evening', lang, sunset=clock(context.sun.sunset)), do=''))
    if any(f['reason'] == 'start_early' for f in failures):
        reply = t('err.start_early', lang)
        result.question = None
    if not changed:
        protected = set(shown.plan_state.pinned.values()) | set(shown.plan_state.day.edit_protected if shown.plan_state.day.edit_protected is not None else shown.plan_state.day.include)
        target = next((o.target for o in valid if o.op == 'replace' and o.target in old and (resolve(o.with_) or o.target in protected or old[o.target].pinned)), None)
        if target:
            explicit = next((o for o in valid if o.op == 'replace' and o.target == target and resolve(o.with_)), None)
            reply = (('The replacement does not fit the current travel times, opening hours and return time.' if lang == 'en' else '移動時間・営業時間・帰着時刻の条件に収まらないため、差し替えられません。') if explicit
                     else failure_text([{'reason': 'no_matching_place', 'target': target}], shown, data, now, weather, lang))
            result.question = None
    if not changed and any(f.get('reason') == 'no_matching_place' and f.get('target') for f in failures):
        reply = failure_text(failures, shown, data, now, weather, lang)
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
    if already_notes and not valid:
        reply = (' ' if lang == 'en' else '').join(already_notes)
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
    ctx = PlanContext.build(data, state, now, weather)
    en = lang == 'en'
    lines = ['## Current plan (edit_plan)' if en else '## 表示中のプラン（edit_plan）']
    # 計画54：「最初の場所」「午後の散策」は前の会話のプランではなく、この番号で読む（外した場所を答えていた）
    lines.append('"first stop", "the walk" etc. mean the numbered stops below, not earlier versions.' if en
                 else '「最初の場所」「午後の散策」などは下の番号のこと（前のプランではない）。')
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
    if not en:
        lines.append('施設の状態は次の体験データを優先する。検索資料の別施設の状態と混同しない。駐車場・トイレの質問には、各施設について資料に明記された設備だけを短く答える。')
        for slot in payload.slots:
            a = data.activities.get(slot.activity_id)
            if a:
                hours = '・'.join(f"{h['open']}〜{h['close']}" for h in a.raw.get('operating_hours', []) if h.get('open') and h.get('close')) or '営業時間の指定なし'
                status = '営業中' if a.status == 'active' else a.status
            elif slot.lunch:
                hours = slot.lunch.hours or '営業時間の指定なし'
                status = '営業中'
            else:
                continue
            lines.append(f'{slot.title}：{status}（資料の営業時間：{hours}）')
    candidates = []
    restored = set()
    # 外した施設は延長への同意があるときだけ、最大二回の試し組みで復帰可能か確かめる。
    if state.day.evening_until:
        for removed in state.dismissed[:2]:
            if not removed.automatic or removed.id not in data.activities or removed.id in activities(payload):
                continue
            spec = EditSpec(op='add', target=removed.id)
            trial = prepare(spec, state, payload, data)
            trial.day.evening_until = 1290
            trial.conditions.end_time.value = 1290
            candidate = engine.plan(trial, now, weather, data=data, lang=lang)
            if edit_satisfied(spec, payload, candidate, data):
                restored.add(removed.id)
    for a in data.activities.values():
        if a.id in {d.id for d in state.dismissed if not d.automatic} or a.id in activities(payload) or (payload.area and data.site_of(a).area != payload.area.id and a.id not in restored):
            continue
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


def run_plan_edit(ops, turn, settings=None, *, user_text=''):
    """条件と直しが同時に言われた場合も、両方の結果を返す。"""
    from app.catalog.activity_store import get_planning_data
    shown = turn.latest or turn.plan_payload
    result = _run_plan_edit(ops, turn, settings, user_text=user_text)
    if (any(o.op == 'more' and o.when in ('morning', 'afternoon') for o in ops)
            and result.edit_result and not result.edit_result['changed']):
        ctx = PlanContext.build(get_planning_data(settings), result.plan_state, turn.now or datetime.now(JST), turn.weather)
        window = f'{clock(ctx.start)}–{clock(ctx.end)}'
        rain_note = t('edit.rain', turn.lang, target='Another experience' if turn.lang == 'en' else 'もう1つ')
        needs_rain = shown.mode == 'rain' and not (result.change_note or '').startswith(rain_note)
        if needs_rain or (shown.mode != 'rain' and window not in (result.change_note or '')):
            prefix = (rain_note + (' ' if turn.lang == 'en' else '') if needs_rain else
                      f'Another stop does not fit within the current time window ({window}). ' if turn.lang == 'en'
                      else f'今の時間（{window}）には、もう1か所は入りません。')
            result.change_note = prefix + (result.change_note or '')
            result.edit_result['reply'] = result.change_note
            push_edit(result.plan_state, 'ops', result.edit_result['status'], result.edit_result, result.change_note)
            if turn.edit:
                turn.edit.text = result.change_note
    values = read_conditions(user_text or turn.user_text)
    if shown and values:
        note = natural_condition_note(result, shown, values, get_planning_data(settings), turn.lang)
        if note and note != result.change_note:
            result.change_note = note + (' ' if turn.lang == 'en' else '') + (result.change_note or '')
            if result.edit_result:
                result.edit_result['reply'] = result.change_note
            if turn.edit:
                turn.edit.text = result.change_note
    return result


def on_route(payload, spot, ctx, limit=30):
    """代案は名指しによる移動上限の緩和を使わず、往路と帰路も確かめる。"""
    rows = sorted(payload.slots, key=lambda s: minutes(s.start))
    lunch = next((s for s in rows if s.lunch and s.lunch.spot_id == spot.id), None)
    if not lunch:
        return False
    prev = next((s for s in reversed(rows[:rows.index(lunch)]) if s.activity_id), None)
    nxt = next((s for s in rows[rows.index(lunch)+1:] if s.activity_id), None)
    a = ctx.data.activities[prev.activity_id].first_site if prev else None
    b = ctx.data.activities[nxt.activity_id].first_site if nxt else None
    am = assemble.travel_leg(ctx, a, spot.site_id)[0]
    mb = assemble.travel_leg(ctx, spot.site_id, b)[0]
    ab = assemble.travel_leg(ctx, a, b)[0]
    return (am + mb - ab <= limit
            and minutes(lunch.start) >= (minutes(prev.end) if prev else ctx.start) + am
            and minutes(lunch.end) + mb <= (minutes(nxt.start) if nxt else ctx.end))


def run_edit(spec, state, shown, now, weather, data, lang='ja'):
    if spec.op == 'lunch':
        # 計画52：従来のボタン適用側からも昼食の操作を再生する。
        from app.usecases.planning.run.plan_edit import run_plan_edit
        turn = PlanTurn(plan_payload=shown, plan_state=state, now=now, weather=weather, lang=lang)
        run_plan_edit([PlanEditOp(op='set_lunch', target=spec.target)], turn)
        return turn.edit
    old = activities(shown)
    already = spec.op == 'add' and spec.target in old
    st = prepare(spec, state, shown, data)
    def build(s):
        return engine.plan(s, now, weather, data=data, lang=lang)
    result = build(st)
    options = []
    reason = 'already' if already else 'time_window'
    if not already and edit_satisfied(spec, shown, result, data):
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
        subject = title(old[spec.target], data, lang) if spec.target in old else title(Named(spec.target, data.activities[spec.target].name(lang)), data, lang) if spec.target in data.activities else ('another experience' if lang == 'en' else 'もう1つ')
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
        trial = prepare(trial_spec, state, shown, data)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        # 昼の体験を残し、屋内の体験を夕方へ動かす組を探索する。
        candidate = build(trial)
        if spec.op in ('add', 'add_one', 'move', 'extend') and edit_satisfied(trial_spec, shown, candidate, data) and candidate.return_leg:
            until = ((minutes(candidate.return_leg.time)+9)//10)*10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            candidate = build(trial)
            if edit_satisfied(trial_spec, shown, candidate, data):
                accept = EditSpec(op='extend', until=until, tags=trial_spec.tags, target=trial_spec.target, when=trial_spec.when)
                # 選択時にも同じ制約を再現するため、組めた体験を明示する。
                accept.keep = list(activities(candidate))
                options.append(('Extend' if lang == 'en' else '延ばす', accept))
                groups = by_period(list(activities(candidate).values()), data, lang)
                names = ', '.join(' and '.join(n) + f' in the {p}' for p, n in groups.items()) if lang == 'en' else '、'.join(f'{p}に' + 'と'.join(n) for p, n in groups.items())
                text += f' If I extend the day until {clock(until)}, I can fit {names}.' if lang == 'en' else f'終わりを{clock(until)}まで延ばせば、{names}を入れられます。'
        # 延長しなくても入れ替えられる相手を、現在の1件ずつを外して探す。
        if spec.op in ('add', 'add_one') and not already and (not spec.target or spec.target in data.activities):
            for aid in old:
                if aid in spec.keep or len(options) >= 3:
                    continue
                replacement = EditSpec(op='replace', target=aid, with_id=spec.target, tags=spec.tags)
                alternative = build(prepare(replacement, state, shown, data))
                if not edit_satisfied(replacement, shown, alternative, data):
                    continue
                added = set(activities(alternative)) - set(old)
                if not added:
                    continue
                new_id = next(a for a in activities(alternative) if a in added)  # 増えた体験のうち、プランの並びで先のもの
                replacement.with_id = new_id
                verified = build(prepare(replacement, state, shown, data))
                if not edit_satisfied(replacement, shown, verified, data):
                    continue
                name = title(activities(verified)[new_id], data, lang)
                options.append((f'Replace {title(old[aid], data, lang)} with {name}' if lang == 'en' else f'{title(old[aid], data, lang)}を{name}に替える', replacement))
                text += t('edit.replace_offer', lang, old=title(old[aid], data, lang), new=name)
        if len(options) < 3 and spec.op in ('add', 'add_one') and not already and (not spec.target or spec.target in data.activities):
            alternate = prepare(spec, state, shown, data)
            # 現在の体験を固定すると別地域の探索を妨げるため、地域案だけは保持を解除する。
            alternate.day.include = {spec.target: spec.when or 'any'} if spec.target else {}
            alternate.excluded_areas = list(dict.fromkeys(alternate.excluded_areas + ([shown.area.id] if shown.area else [])))
            alternative = build(alternate)
            if edit_satisfied(spec, shown, alternative, data) and alternative.area:
                # 選択時は keep で確かめた体験を保持し、旧行程を外す。
                option = EditSpec(op='keep', keep=list(activities(alternative)))
                verified = build(prepare(option, state, shown, data))
                if edit_satisfied(option, shown, verified, data) and verified.area and verified.area.id == alternative.area.id:
                    options.append((t('edit.area_offer', lang, area=alternative.area.name), option))
        if spec.op in ('add', 'add_one') and not already:
            for dismissed in state.dismissed:
                if not dismissed.automatic or dismissed.id not in data.activities or dismissed.id in old:
                    continue
                restore = EditSpec(op='add', target=dismissed.id)
                trial = prepare(restore, state, shown, data)
                candidate = build(trial)
                if not edit_satisfied(restore, shown, candidate, data) and state.day.evening_until:
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = build(trial)
                    if edit_satisfied(restore, shown, candidate, data) and candidate.return_leg:
                        restore = EditSpec(op='extend', target=dismissed.id, until=minutes(candidate.return_leg.time), keep=list(activities(candidate)))
                        candidate = build(prepare(restore, state, shown, data))
                if edit_satisfied(restore, shown, candidate, data):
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
