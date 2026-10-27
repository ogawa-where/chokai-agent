"""Pure output guards shared by ordinary and plan replies."""
import re
import unicodedata


def reply_key(text):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text).casefold())


def distinct_plan_reply(text, history, lang='ja', *, changed=False):
    if text and any(reply_key(text) == reply_key(old) for old in history[-3:]):
        if changed:
            return 'I updated the plan.' if lang == 'en' else 'プランを更新しました。'
        variants = (('The plan remains unchanged.', 'We are keeping the current itinerary.', 'The stops stay as they are.') if lang == 'en'
                    else ('行程はこのままです。', 'プランは変えていません。', '今の行程を残しています。'))
        return next((v for v in variants if all(reply_key(v) != reply_key(old) for old in history[-3:])), variants[0])
    return text


def strip_history_markers(text, lang='ja', *, changed=False):
    cleaned = re.sub(r'（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)|［前のプラン：[^］]*］|\[Previous plan:[^\]]*\]', '', text).strip()
    return cleaned or (('I updated the plan.' if lang == 'en' else 'プランを更新しました。') if changed
                       else ('The plan remains unchanged.' if lang == 'en' else 'プランは変えていません。'))


def activity_hint_known(addition, user_text, history, names=()):
    if any(name and name.casefold() in user_text.casefold() for name in names):
        return True
    if re.search(r'最初の場所|さっきの|その場所|その滝|first stop|the walk|that place|that waterfall', user_text, re.I):
        return True
    name = re.split(r'はもうプランに入っています| is already in your plan', addition)[0]
    return any(name in old and ('はもうプランに入っています' in old or 'already in your plan' in old) for old in history)


def novel_caveats(caveats, history, user_text, lang, render):
    # A direct risk question keeps the current warning, even after repetition.
    direct = re.search(r'クマ|熊|くま|雪|火山|単独|一人|日没|航路|早朝|電波|圏外|子ども|子供|安全|危険|注意|bear|snow|volcan|alone|solo|sunset|ferry|signal|child|safe|danger|precaution', user_text, re.I)
    return [c for c in caveats if direct or not any(c.rule_id in old or reply_key(c.text(lang) if callable(getattr(c, 'text', None)) else render([c], lang=lang)) in reply_key(old) for old in history[-6:])]


def dedupe_confirmation(text):
    parts = re.split(r'(?<=[。！？!?])|(?<=\.)(?=\s)|(?<=\n)', text)
    indices = [i for i, p in enumerate(parts) if re.search(r'一次情報.*(?:確認|参照)|(?:check|confirm|consult|verify).*?(?:official|primary)', p, re.I)]
    for i in indices[:-1]:
        # Only remove standalone prompts; retain factual/safety conditions.
        if len(parts[i]) < 100 and not re.search(r'\d|必須|禁止|閉鎖|警戒|危険|注意|安全|クマ|熊|雪|火山|単独|一人|日没|航路|must not|closed|risk|danger|bear|snow|volcan|alone|sunset|ferry|warning|caution', parts[i], re.I):
            parts[i] = ''
    return ''.join(parts) if len(indices) > 1 else text
