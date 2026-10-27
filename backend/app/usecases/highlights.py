"""Deterministic highlights of the final, grounded answer (no model calls)."""
from __future__ import annotations

import re
import unicodedata
from typing import Sequence

_INTENTS = {
    'reservation': r'予約|booking|reserv|need a reservation',
    'price': r'料金|値段|いくら|円|入場料|price|fee|cost|how much|yen',
    'hours': r'営業時間|何時|開館|閉館|時間|hours|open|close|what time',
    'phone': r'電話|問い合わせ|phone|call|contact',
    'access': r'アクセス|行き方|どうやって行く|駐車場|何分|距離|遠い|how to get|access|parking|how far|how long',
    'season': r'いつ|時期|季節|何月|見頃|開いている|冬|season|when|month|open in',
    'yesno': r'ありますか|できますか|ある[？?]|いける[？?]|is there|are there|can i|do they',
    'description': r'どんなところ|どんな|何がある|について|教えて|what is|what.s|tell me about|what kind of',
}
_TOKENS = {
    'reservation': r'予約(?:は|が)?(?:不要|必要)(?:です)?|要予約|予約制|no reservation (?:is )?(?:needed|required)|reservation (?:is )?required|booking required',
    'price': r'(?:大人)?[¥￥]?\d[\d,]*(?:円|\s*yen)|[¥￥]\d[\d,]*|無料|\bfree\b',
    'hours': r'\d{1,2}(?::\d{2}|時)(?:\s*[〜~～–−-]\s*\d{1,2}(?::\d{2}|時))?|\d{1,2}\s*[ap]\.m\.',
    'phone': r'\d{2,5}[-ー]\d{2,4}[-ー]\d{3,4}',
    'access': r'(?:車で|徒歩で?|約)?\d+(?:\.\d+)?\s*(?:分|時間|km|キロ|minutes?|hours?)',
    'season': r'\d{1,2}月(?:上旬|中旬|下旬)?(?:[〜~～–-]\d{1,2}月(?:上旬|中旬|下旬)?)?|冬季閉鎖|closed in winter|(?:(?:early|mid|late)\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December)(?:\s+to\s+(?:(?:early|mid|late)\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December))?',
}
_BAD = re.compile(r'確認でき|分かりません|わかりません|不明|申し訳|すみません|cannot confirm|could not (?:find|verify)|unable to (?:find|verify|confirm)|I don.t know|I.m sorry|注意|ご注意|念のため|最新の?情報|確認してください|ご確認|変更される場合|おすすめしません|危険|クマ|熊|may change|please check|please confirm|be careful|caution|warning|note that|\bbears?\b', re.I)
_DIRECT = re.compile(r'あります|ありません|できます|できません|不要|必要|はい|いいえ|\byes\b|\bno\b|there is|there are|you can|\bnot\b', re.I)


def _normal(text: str) -> str:
    return re.sub(r'\s+', '', re.sub(r'[〜~～–−ー]', '-', unicodedata.normalize('NFKC', text))).lower()


def compute_highlights(text: str, user_text: str, *, lang: str,
                       tool_texts: Sequence[str] = (), exclude_from: int | None = None,
                       plan_payload=None, plan_mode: bool = False) -> list[dict]:
    """Return at most three nonoverlapping spans; malformed input fails closed."""
    try:
        return _compute(text, user_text, lang, tool_texts, exclude_from, plan_payload, plan_mode)
    except Exception:
        return []


def _compute(text, user_text, lang, tool_texts, exclude_from, payload, plan_mode):
    limit = 120 if lang == 'en' else 60
    if exclude_from is not None and not 0 <= exclude_from <= len(text):
        return []
    body = text[:exclude_from] if exclude_from is not None else text
    blocked = [(m.start(), m.end()) for m in re.finditer(
        r'!?\[[^\]\n]*\]\([^\n)]*\)|[（(](?:出典\s*[:：]|Source\s*:)[^\n）)]*[）)]', body, re.I)]
    sentences = list(re.finditer(r'[^\n]+?(?:[。！？!?]|\.(?=\s+[A-Z]|\s*$)|$)', body, re.M))
    result = []

    def add(start, end, kind):
        for a, b in blocked:
            if start < b and end > a:
                if start < a:
                    end = a
                else:
                    return
        raw = text[start:end]
        prefix = re.match(r'\s*(?:[-+•]\s+|\d+\.\s+)?', raw).end()
        start += prefix
        trim = ' \t\r\n*。！？!?、，,.:：;；「」『』（）()"“”'
        raw = text[start:end]
        start += len(raw) - len(raw.lstrip(trim))
        end = start + len(text[start:end].rstrip(trim))
        if end <= start or end-start > limit or '\n' in text[start:end]:
            return
        if any(start < s['end'] and end > s['start'] for s in result):
            return
        result.append(dict(start=start, end=end, kind=kind, text=text[start:end]))

    if plan_mode:
        def get(obj, key, default=None):
            return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)
        if get(payload, 'status') != 'ok' or get(payload, 'suggest_new_conversation', False):
            return []
        note = get(payload, 'change_note')
        theme = get(get(payload, 'theme'), 'text')
        target = note if note and note in body else theme if theme and theme in body else None
        if target:
            target = re.split(r'[。！？!?\n]|\.(?=\s|$)', target)[0]
        for s in sentences:
            if _BAD.search(s.group()):
                continue
            if (target and target in s.group()) or (not target and re.search(r'件組みました|I planned', s.group(), re.I)):
                start, end = s.start(), s.end()
                if target and target in s.group():
                    start = s.start() + s.group().index(target)
                    end = start + len(target)
                if end - start > limit:
                    clause = re.split(r'[、,:：;]', text[start:end])[0]
                    end = start + len(clause)
                add(start, end, 'plan')
                if result:
                    break
                target = None
        return result

    intents = {k for k, v in _INTENTS.items() if re.search(v, user_text, re.I)}
    if intents & _TOKENS.keys():
        intents.discard('description')
    if re.search(r'ご案内が専門|専門です|範囲外|対応できません|outside (?:my|the) scope|I (?:can only|specialize in)', body, re.I):
        return []
    if not intents:
        return []
    from app.usecases.i18n import t
    if any(t(key, language) in text for key in ('answer.empty', 'answer.no_grounded') for language in ('ja', 'en')):
        return []
    grounded = _normal('\n'.join(tool_texts))
    for s in sentences:
        if _BAD.search(s.group()):
            continue
        for clause in re.finditer(r'(?:[^、，,;；]|(?<=\d),(?=\d))+', s.group()):
            value = clause.group()
            matches = []
            for kind in sorted(intents & _TOKENS.keys()):
                for token in re.finditer(_TOKENS[kind], value.translate(str.maketrans('０１２３４５６７８９：￥', '0123456789:¥')), re.I):
                    digits = re.findall(r'\d+', token.group())
                    supported = _normal(token.group()) in grounded
                    if digits:
                        if kind in {'hours', 'phone', 'season'}:
                            supported = _normal(token.group()) in grounded
                        else:
                            supported = all(re.search(r'(?<!\d)' + re.escape(d) + r'(?!\d)', grounded) for d in digits)
                    if kind == 'reservation':
                        canonical = lambda v: _normal(re.sub(r'は|が|です|\bis\b', '', v, flags=re.I))
                        supported = canonical(token.group()) in canonical('\n'.join(tool_texts))
                    absolute = s.start() + clause.start() + token.start()
                    if grounded and supported and not any(absolute < b and absolute + len(token.group()) > a for a, b in blocked):
                        matches.append(token)
            if matches:
                a = s.start() + clause.start()
                end = s.start() + clause.end()
                first_token = a + min(matches, key=lambda m: m.start()).start()
                for blocked_start, blocked_end in blocked:
                    if blocked_end <= first_token and blocked_end > a:
                        a = blocked_end
                    elif first_token < blocked_start < end:
                        end = blocked_start
                if len(text[a:end].strip()) <= limit:
                    add(a, end, 'fact')
                else:
                    token = min(matches, key=lambda m: m.start())
                    add(s.start() + clause.start() + token.start(),
                        s.start() + clause.start() + token.end(), 'fact')
            if len(result) == 3:
                return sorted(result, key=lambda x: x['start'])
    if intents & {'reservation', 'yesno', 'description'}:
        for s in sentences:
            if _BAD.search(s.group()):
                continue
            if 'description' not in intents and not _DIRECT.search(s.group()):
                continue
            end = s.end()
            if end-s.start() > limit:
                first = re.split(r'[、,]', s.group())[0]
                if len(first) < 8:
                    break
                end = s.start()+len(first)
            add(s.start(), end, 'answer')
            break
    return sorted(result, key=lambda x: x['start'])[:3]
