"""計画57：条件シートの依頼と組み直した結果を会話に残す。"""
import re
from datetime import date

from app.usecases.i18n import t
from app.usecases.planning.intake import date_label

SHEET_KEYS = {"visit_date", "start_time", "end_time", "party_size", "youngest", "has_75plus",
              "wheelchair", "pets", "has_car", "effort", "interest", "origin", "return_trip", "destination", "destination_same"}


def condition_request_text(items, plan_state_before, data, lang="ja", plan_state_after=None):
    from app.usecases.planning.preferences import _parse_minutes, _coerce_bool
    phrases = []
    for item in items:
        key, value = item.key, item.value
        label_key = {"visit_date": "label_date", "start_time": "start", "end_time": "end",
                     "party_size": "size", "has_car": "car", "has_75plus": "senior"}.get(key, key)
        label = t("req." + label_key, lang) if key in SHEET_KEYS else key
        if lang == "ja":
            label = {"youngest": "同行者", "has_75plus": "75歳以上の方", "end_time": "終わり"}.get(key, label)
        if key == "interest":
            tag, _, suffix = str(value).partition(":")
            name = t("req.tag." + tag, lang)
            if lang == "en":
                phrases.append('"' + name + '" ' + ('removed from' if suffix == 'neutral' else 'added to') + ' interests')
            else:
                phrases.append(f'関心から「{name}」を外して' if suffix == 'neutral' else f'関心に「{name}」を加えて')
            continue
        if key in ("return_trip", "destination_same"):
            enabled = _coerce_bool(value, lang)
            phrases.append(("with the finish back at the start" if enabled else "with no set finish point") if lang == "en" else
                           (("到着地を出発地と同じにして" if key == "destination_same" else "到着地は出発地と同じにして") if enabled else "到着地は決めずに"))
            continue
        quoted = True
        if key == "visit_date":
            try:
                day = date.fromisoformat(str(value))
            except ValueError:
                day = (plan_state_after or plan_state_before).conditions.visit_date.value
            shown, quoted = date_label(day, lang), False
        elif key in ("start_time", "end_time"):
            shown = t("req.sunset", lang) if str(value) in ("sunset", "default", "None", "") else f"{_parse_minutes(value, lang)//60}:{_parse_minutes(value, lang)%60:02}"
            quoted = False
        elif key == "party_size":
            shown, quoted = str(value) + ("人" if lang == "ja" else ""), False
        elif key in ("effort", "youngest"):
            shown = t("req." + ("adults" if value == "none" else str(value)), lang)
        elif key in ("has_car", "has_75plus", "wheelchair", "pets"):
            shown = t("req.available" if _coerce_bool(value, lang) else "req.no_car" if key == "has_car" else "req.unavailable", lang)
        elif key in ("origin", "destination"):
            from app.usecases.planning.origin import resolve_place
            origin = resolve_place(value, data, lang)
            shown = origin.label if origin else str(value)
            label = ("starting from" if key == "origin" else "finishing at") if lang == "en" else ("出発地" if key == "origin" else "到着地")
        else:
            shown = str(value)
        if lang == "en":
            # 計画59：画面の出発地・到着地を、自然な依頼の句にする。
            prefix = label if key in ('origin', 'destination') else (
                ('with ' if key in ('start_time', 'end_time') else '')
                + {'start_time': 'departure', 'end_time': 'the end'}.get(key, label.lower()) + ' set to')
            phrases.append(prefix + ' ' + (f'"{shown}"' if quoted else shown))
        else:
            phrases.append(f'{label}を' + (f'「{shown}」' if quoted else shown))
    if lang == "en":
        if len(phrases) == 2 and phrases[0].startswith(('starting ', 'finishing ')) and phrases[1].startswith('with '):
            joined = ', '.join(phrases)
        else:
            joined = ' and '.join(phrases) if len(phrases) < 3 else ', '.join(phrases[:-1]) + ' and ' + phrases[-1]
        prefix = '' if phrases and phrases[0].startswith(('starting ', 'finishing ', 'with ')) else 'with '
        return 'Rebuild ' + prefix + joined + '.'
    # 「にして」で結べない句は、その手前の条件をいったん結ぶ。
    parts = []
    pending = []
    for phrase in phrases:
        if phrase.endswith(('て', 'ずに')):
            if pending:
                parts.append('、'.join(pending) + 'にして')
                pending = []
            parts.append(phrase)
        else:
            pending.append(phrase)
    if pending:
        parts.append('、'.join(pending) + 'にして')
    return '、'.join(parts) + '組み直して'


def condition_reply_text(payload, previous, lang="ja", request_message=None, keys=None):
    note = (payload.change_note or '').strip()
    from app.usecases.planning.change_notes import LOGISTICS_KEYS
    if keys and set(keys) <= LOGISTICS_KEYS:
        return note
    unchanged = ([(s.activity_id, s.start) for s in previous.slots] == [(s.activity_id, s.start) for s in payload.slots])
    # 差分を囲む括弧だけを外し、体験名の中の括弧は残す。
    match = re.search(r'（(?=午前|午後|昼食|プラン|この日の|「|順番|時刻)|\((?=Changed|Replaced|Added|Removed|Updated|The plan)', note)
    if match:
        opening = match.start()
        depth = 0
        closing = None
        for i in range(opening, len(note)):
            if note[i] in '（(':
                depth += 1
            elif note[i] in '）)':
                depth -= 1
                if depth == 0:
                    closing = i
                    break
        if closing is not None:
            prefix, body, tail = note[:opening], note[opening+1:closing], note[closing+1:]
            note = prefix + tail if unchanged else prefix + ('. ' if lang == 'en' else '。') + body + tail
    if note:
        note = note.rstrip('。. ') + ('.' if lang == 'en' else '。')
    if unchanged:
        return note + (' ' if note and lang == 'en' else '') + t('req.kept', lang)
    if not note and request_message:
        return ('I rebuilt the plan ' + request_message.removeprefix('Rebuild ') if lang == 'en' else
                request_message.removesuffix('組み直して') + '組み直しました。')
    return note or t('req.updated', lang)
