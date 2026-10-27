"""Conservative, vocabulary-only recognition; unknown words always take the factual path."""
import re
import unicodedata

_PHRASES = {
    'ack': ('へえ', 'へぇ', 'なるほど', 'そうなんだ', 'そうですね', 'そうですか', '了解', '了解です', 'わかりました', '分かりました', 'うん', 'ええ', 'はい', 'ok', 'okay', 'i see', 'got it', 'understood', 'all right', 'alright', 'yes', 'それで'),
    'thanks': ('ありがとう', 'ありがとうございます', 'どうもありがとう', '助かった', '助かりました', 'thanks', 'thank you', 'thanks a lot', 'thank you very much', 'many thanks'),
    'feeling': ('いいね', 'いいですね', 'すごい', 'すごいね', 'おもしろいね', '楽しそう', '楽しみ', 'きれいそう', '涼しそう', '素敵ですね', 'cool', 'nice', 'great', 'awesome', 'sounds good', 'sounds nice', 'sounds fun', 'lovely', 'beautiful', 'wonderful', 'that sounds good'),
    'closing': ('これで行きます', 'これで決まりです', 'これで決まり', 'またね', 'ではまた', 'さようなら', "we'll go with this", 'we will go with this', 'bye', 'goodbye', 'see you', "that's all"),
}

_FILLERS = tuple(sorted(('ですね', 'です', 'ねえ', 'ね', 'よ', 'な', 'わ', 'それ', 'ほんと', '本当に', 'とても', 'すごく', 'really', 'so', 'very', 'oh', 'wow', 'ah', 'one', 'that', 'okthen', 'then'), key=len, reverse=True))


def small_talk_kind(text, lang='ja'):
    text = unicodedata.normalize('NFKC', text).casefold().replace('’', "'").strip()
    if re.search(r'[?？\d]', text):
        return None
    if len(text) > (38 if lang == 'en' else 22) or (lang == 'en' and len(text.split()) > 6):
        return None
    rest = re.sub(r'[\s、,。.!！~〜ー]+', '', text)
    phrases = sorted(((re.sub(r'\s+', '', p), k) for k, ps in _PHRASES.items() for p in ps), key=lambda x: -len(x[0]))
    kinds = []
    while rest:
        match = next(((p, k) for p, k in phrases if rest.startswith(p)), None)
        if match is None:
            # 語尾・つなぎ（「なるほどね」「いいね、それ」「oh cool」）は読み飛ばす。これだけでは相づちにしない
            filler = next((f for f in _FILLERS if rest.startswith(f)), None)
            if filler is None or not kinds and rest == filler:
                return None
            rest = rest[len(filler):]
            continue
        p, kind = match
        kinds.append(kind)
        rest = rest[len(p):]
    return next((k for k in ('closing', 'thanks', 'feeling', 'ack') if k in kinds), None)


def small_talk_instruction(lang):
    if lang == 'en':
        return ('This is an acknowledgement, thanks or reaction. Use no tools. Respond naturally to their words and the preceding topic in 1–2 short sentences. '
                'Do not add park facts (numbers, times, prices or facility information), edit the plan or ask intake questions. '
                'Do not repeat offers or closings such as “feel free to ask” or “have a great day” from your previous reply. Do not always end with a question.')
    return ('この発話は相づち・お礼・感想です。ツールは使わず、1〜2文で短く、相手の言葉と直前の話題に自然に応じてください。'
            '公園の新しい事実（数値・時刻・料金・施設の情報）は書かない。プランの直しや質問待ちの問いに入らない。'
            '「何かあれば」「お気軽に」「良い一日を」のような締めや申し出は直前の返事で使っていたら使わない。毎回質問で終えない。')
