"""Describe requested day changes using the assembled result."""
from app.usecases.i18n import t
from app.usecases.planning.travel import round5, travel_minutes


def join_notes(parts, lang='ja', separator=None):
    sep = separator or t('sep.notes', lang)
    return sep.join(p.strip().rstrip('。、. ') for p in parts if p and p.strip().rstrip('。、. '))


def outcome_notes(before, after, requests, targets, data, lang='ja', *, count_unavailable=False):
    notes = []
    for key, value in requests:
        if not key:
            continue
        if key.startswith('count_'):
            period = key[6:]
            old = [s for s in before.slots if s.activity_id and (period == 'total' or s.slot == period)]
            new = [s for s in after.slots if s.activity_id and (period == 'total' or s.slot == period)]
            wanted = sum(targets.values()) if period == 'total' else targets.get(period, 0)
            label = {'morning': '午前', 'afternoon': '午後', 'total': '一日'}[period]
            english = {'morning': 'in the morning', 'afternoon': 'in the afternoon', 'total': 'to the day'}[period]
            if count_unavailable or len(new) < wanted:
                for p in ('morning', 'afternoon') if period == 'total' else (period,):
                    after.plan_state.day.counts[p] = sum(s.slot == p and bool(s.activity_id) for s in after.slots)
                notes.append(t('change.day.count_unavailable', lang, period=label if lang == 'ja' else english))
                continue
            adding = len(new) >= len(old)
            changed = [s for s in (new if adding else old) if s.activity_id not in {x.activity_id for x in (old if adding else new)}]
            titles = [s.title if lang == 'ja' else ((s.experience or s.activity_id).split('. ')[0].rstrip('.')) for s in changed]
            title = '、'.join(f'「{x}」' for x in titles) if lang == 'ja' else ', '.join(titles)
            if title:
                notes.append(t('change.day.added' if adding else 'change.day.reduced', lang, period=label if lang == 'ja' else english, titles=title))
        elif key.startswith('lunch_'):
            row = next((s for s in after.slots if s.lunch and s.lunch.spot_id and not s.lunch.packed), None)
            previous = next((s for s in before.slots if s.lunch), None)
            near = after.plan_state.day.lunch_near
            anchor = near or (data.lunch_spots[after.plan_state.day.lunch_spot].site_id if after.plan_state.day.lunch_spot in data.lunch_spots else None)
            position = after.plan_state.day.lunch_position or 'between'
            label = data.sites[anchor].name if anchor in data.sites else ({'morning': '午前の体験', 'afternoon': '午後の体験', 'between': '午前と午後の体験の中間'} if lang == 'ja' else {'morning': 'the morning activities', 'afternoon': 'the afternoon activities', 'between': 'the route between activities'})[position]
            if lang == 'en' and anchor in data.sites:
                from app.usecases.caveats import EN_PLACE_ALIASES
                aliases = [(len(name), alias) for alias, name in EN_PLACE_ALIASES.items() if name in label]
                label = max(aliases)[1].title() if aliases else 'the requested location'
            if not row:
                notes.append(t('change.day.lunch_unavailable', lang, place=label))
                continue
            spot = data.lunch_spots[row.lunch.spot_id]
            minutes = (round5(travel_minutes(data, near, spot.site_id)[0]) or None) if near else row.travel_minutes
            travel = (f'、車で約{minutes}分' if lang == 'ja' else f', about {minutes} minutes by car') if minutes is not None and after.plan_state.conditions.has_car.value else ''
            name = spot.name[lang]
            same = previous and not previous.lunch.packed and previous.lunch.spot_id == spot.id
            if not same and lang == 'ja':
                travel = f'（{travel.lstrip("、")}）' if travel else ''
            if key == 'lunch_spot' and not near:
                # 名指しの場所（「お昼は牧場で」）は「◯◯の近くの◯◯」と言わない。前の体験からの移動を添える
                notes.append(t('change.day.lunch_named', lang, name=name, travel=travel))
                continue
            notes.append(t('change.day.lunch_already' if same else 'change.day.lunch_selected', lang, place=label, name=name, travel=travel))
    return join_notes(notes, lang)
