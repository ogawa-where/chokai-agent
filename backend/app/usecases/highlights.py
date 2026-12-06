"""Deterministic highlights of the final, grounded answer (no model calls)."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

_INTENTS = {
    'reservation': r'予約|booking|reserv|need a reservation',
    'price': r'料金|値段|いくら|円|入場料|price|fee|cost|how much|yen',
    'hours': r'営業時間|何時|開館|閉館|時間|hours|open|close|what time',
    'phone': r'電話|問い合わせ|phone|call|contact',
    'access': r'アクセス|行き方|どうやって行く|何分|距離|遠い|how to get|access|how far|how long',
    'parking': r'駐車|parking|park\b|how many (?:cars|vehicles|spaces)',
    'season': r'いつ|時期|季節|何月|見頃|開いている|冬|season|when|month|open in',
    'yesno': r'(?:ある|あります|使える|入れる|できる|できます|いける)(?:か|[？?])|is there|are there|does it have|can i|do they',
    'description': r'どんなところ|どんな|何がある|について|教えて|what is|what.s|tell me about|what kind of',
}
_TOKENS = {
    'parking': r'\d[\d,]*\s*台|\d[\d,]*\s+(?:(?:regular|large|passenger)\s+)?(?:cars?|vehicles?|spaces?)\b',
    'reservation': r'予約(?:は|が)?(?:不要|必要)(?:です)?|要予約|予約制|no reservation (?:is )?(?:needed|required)|reservation (?:is )?required|booking required',
    'price': r'(?:大人)?[¥￥]?\d[\d,]*(?:円|\s*yen)|[¥￥]\d[\d,]*|無料|\bfree\b',
    'hours': r'\d{1,2}(?::\d{2}|時)(?:\s*[〜~～–−-]\s*\d{1,2}(?::\d{2}|時))?|\d{1,2}\s*[ap]\.m\.',
    'phone': r'\d{2,5}[-ー]\d{2,4}[-ー]\d{3,4}',
    'access': r'(?:車で|徒歩で?|約)?\d+(?:\.\d+)?\s*(?:分|時間|km|キロ|minutes?|hours?)',
    'season': r'\d{1,2}月(?:上旬|中旬|下旬)?(?:[〜~～–-]\d{1,2}月(?:上旬|中旬|下旬)?)?|冬季閉鎖|closed in winter|(?:(?:early|mid|late)\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December)(?:\s+to\s+(?:(?:early|mid|late)\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December))?',
}
_UNCERTAIN = re.compile(
    r'確認できません(?:でした)?|記載されていません|記載がありません|分かりません|わかりません|'
    r'明記はありません|明記がありません|明記されていません|明記なし|'
    r'記載はありません|情報はありません|見当たりません|'
    r'手元の資料では|ナレッジには[^。\n]*ありません|'
    r"(?:couldn['’]t|could not|can['’]t|cannot) (?:confirm|find|verify)|"
    r"(?:don['’]t|do not) have (?:access to|information)|not listed|not mentioned|no information|I['’]m not sure|"
    r"not stated|not specified|doesn['’]t say|does not say|no mention",
    re.I,
)
_BAD = re.compile(_UNCERTAIN.pattern + r'|確認でき|不明|申し訳|すみません|unable to (?:find|verify|confirm)|I don.t know|I.m sorry|注意|ご注意|念のため|最新の?情報|確認してください|ご確認|変更される場合|おすすめしません|危険|クマ|熊|may change|please check|please confirm|be careful|caution|warning|note that|\bbears?\b', re.I)
_DIRECT = re.compile(
    r'あります|ありません|できます|できません|(?:が|は)(?:ある|あり|ない|無い|なし)|'
    r'できる|できない|入れます|使えます|利用できます|不要|必要|はい|いいえ|'
    r"\byes\b|\bno\b|\bthere (?:is|are)\b|\bthere['’]s\b|\bis available\b|"
    r"\b(?:has|have) a\b|\byou can(?:['’]t)?\b|\b(?:isn|aren)['’]t\b|\bnot\b", re.I)
_INTENT_KEYWORD = re.compile(r'営業時間|料金|電話番号|予約|駐車場|hours|open|fee|price|phone|parking', re.I)
_ANNOTATION = re.compile(r'※|\s+[—–-]\s+note\b', re.I)
_BRACKETS = {'（': '）', '(': ')', '「': '」', '『': '』', '【': '】', '[': ']'}


def _normal(text: str) -> str:
    return re.sub(r'\s+', '', re.sub(r'[〜~～–−ー]', '-', unicodedata.normalize('NFKC', text))).lower()


def compute_highlights(text: str, user_text: str, *, lang: str,
                       tool_texts: Sequence[str] = (), exclude_from: int | None = None,
                       plan_payload=None, plan_mode: bool = False) -> list[dict]:
    """Return at most three nonoverlapping spans; malformed input fails closed."""
    try:
        return _compute(text, user_text, lang, tool_texts, exclude_from, plan_payload, plan_mode)
    except Exception:  # noqa: BLE001 - 強調の計算に失敗したら空で返す
        return []


def _compute(text, user_text, lang, tool_texts, exclude_from, payload, plan_mode):
    limit = 120 if lang == 'en' else 60
    if exclude_from is not None and not 0 <= exclude_from <= len(text):
        return []
    body = text[:exclude_from] if exclude_from is not None else text
    blocked = [(m.start(), m.end()) for m in re.finditer(
        r'!?\[[^\]\n]*\]\([^\n)]*\)|[（(](?:出典\s*[:：]|Source\s*:)[^\n）)]*[）)]', body, re.I)]
    sentences = list(re.finditer(r'[^\n]+?(?:[。！？!?]|\.(?=\s+[A-Z]|\s*$)|$)', body, re.M))
    if sentences and _UNCERTAIN.search(sentences[0].group()):
        return []
    result = []

    def add(start, end, kind):
        for a, b in blocked:
            if start < b and end > a:
                if start < a:
                    end = a
                else:
                    return
        annotation = _ANNOTATION.search(text[start:end])
        if annotation:
            end = start + annotation.start()
        raw = text[start:end]
        prefix = re.match(r'\s*(?:[-+•]\s+|\d+\.\s+)?', raw).end()
        start += prefix
        trim = ' \t\r\n*。！？!?、，,.:：;；"“”'
        raw = text[start:end]
        start += len(raw) - len(raw.lstrip(trim))
        end = start + len(text[start:end].rstrip(trim))
        dangling = re.search(r'\*\*[ぁ-ゖァ-ヺ]{1,2}$', text[start:end])
        if dangling:
            end = start + dangling.start()
        # Keep balanced pairs, but cut before an opening whose close was lost
        # at a clause/source boundary. Drop stray closing brackets at the edge.
        while start < end and text[start] in _BRACKETS.values():
            start += 1
            start += len(text[start:end]) - len(text[start:end].lstrip(trim))
        stack = []
        for pos in range(start, end):
            char = text[pos]
            if char in _BRACKETS:
                stack.append((char, pos))
            elif char in _BRACKETS.values():
                if not stack or _BRACKETS[stack[-1][0]] != char:
                    end = pos
                    break
                stack.pop()
        if stack:
            end = stack[0][1]
        end = start + len(text[start:end].rstrip(trim))
        if end <= start or end-start > limit or '\n' in text[start:end]:
            return
        if any(start < s['end'] and end > s['start'] for s in result):
            return
        result.append(dict(start=start, end=end, kind=kind, text=text[start:end]))

    if plan_mode:
        def get(obj, key, default=None):
            return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)
        # 表示中のプランが取れない返答（好みの感想など）でも、本文の「変えた内容の文」には付ける
        if payload is not None and (get(payload, 'status') != 'ok' or get(payload, 'suggest_new_conversation', False)):
            return []
        note = get(payload, 'change_note')
        theme = get(get(payload, 'theme'), 'text')
        target = note if note and note in body else theme if theme and theme in body else None
        ack = re.compile(r"Got it|Understood|Sure|OK\b|のですね。?$|ですね。?$")
        if target:
            # 「Got it —」などの相づちの文ではなく、変えた内容を述べる文に付ける（3 種の返答で同じ規則）
            parts = [x for x in re.split(r'(?<=[。！？!?])|(?<=\.)(?=\s)|\n', target) if x.strip()]
            target = next((x.strip() for x in parts if not ack.match(x.strip())), parts[0].strip() if parts else None)
            target = re.split(r'[。！？!?\n]|\.(?=\s|$)', target)[0] if target else None
        change = r'件組みました|I planned|^\s*(?:Added|Removed|Replaced|Moved|Shortened|I (?:slowed|shortened|removed|added))\b|を(?:外し|入れ|足し|替え|移し)ました|絞って'
        for s in sentences:
            if _BAD.search(s.group()):
                continue
            if (target and target in s.group()) or (not target and re.search(change, s.group(), re.I)):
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
        # Check the whole sentence before extracting clauses or tokens: quoted
        # facts can be the subject of a later uncertainty statement.
        if _UNCERTAIN.search(s.group()) or '不明' in s.group():
            continue
        sentence = _ANNOTATION.split(s.group(), maxsplit=1)[0]
        if _BAD.search(sentence):
            continue
        for clause in re.finditer(r'(?:[^、，,;；]|(?<=\d),(?=\d))+', sentence):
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
                    token_start = s.start() + clause.start() + token.start()
                    token_end = s.start() + clause.start() + token.end()
                    # Include a directly attached parenthetical, including nested pairs.
                    attached = re.match(r'\*{0,2}([（(])', text[token_end:end])
                    if attached:
                        opening = token_end + attached.end() - 1
                        stack = []
                        for pos in range(opening, end):
                            char = text[pos]
                            if char in _BRACKETS:
                                stack.append(char)
                            elif char in _BRACKETS.values():
                                if not stack or _BRACKETS[stack.pop()] != char:
                                    break
                                if not stack:
                                    token_end = pos + 1
                                    if text[token_end:end].startswith('**'):
                                        token_end += 2
                                    break
                    keywords = list(_INTENT_KEYWORD.finditer(text[a:token_start]))
                    phrase_start = a + keywords[-1].start() if keywords else token_start
                    if token_end - phrase_start <= limit:
                        add(phrase_start, token_end, 'fact')
                    else:
                        add(token_start, s.start() + clause.start() + token.end(), 'fact')
            if len(result) == 3:
                return sorted(result, key=lambda x: x['start'])
    if not result and not _UNCERTAIN.search(body) and intents & {'reservation', 'yesno', 'description'}:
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
