"""相づち・お礼・感想の雑談を、語彙だけで控えめに認識して返し方を決める。知らない語は必ず事実の経路へ回す。"""

import re
import unicodedata

from app.usecases.prompts.small_talk import SMALL_TALK_INSTRUCTION_EN, SMALL_TALK_INSTRUCTION_JA

_PHRASES = {
    "ack": (
        "へえ",
        "へぇ",
        "なるほど",
        "そうなんだ",
        "そうですね",
        "そうですか",
        "了解",
        "了解です",
        "わかりました",
        "分かりました",
        "わかった",
        "分かった",
        "うん",
        "ええ",
        "はい",
        "ok",
        "okay",
        "i see",
        "got it",
        "understood",
        "all right",
        "alright",
        "yes",
        "yeah",
        "yep",
        "それで",
    ),
    "thanks": (
        "ありがとう",
        "ありがとうございます",
        "どうもありがとう",
        "助かった",
        "助かりました",
        "助かる",
        "助かります",
        "参考になった",
        "参考になりました",
        "thanks",
        "thank you",
        "thanks a lot",
        "thank you very much",
        "many thanks",
        "that helps",
        "that helped",
        "helpful",
        "very helpful",
        "perfect",
    ),
    "feeling": (
        "いいね",
        "いいですね",
        "すごい",
        "すごいね",
        "おもしろいね",
        "楽しそう",
        "楽しみ",
        "きれいそう",
        "涼しそう",
        "素敵ですね",
        "cool",
        "nice",
        "great",
        "awesome",
        "sounds good",
        "sounds nice",
        "sounds fun",
        "lovely",
        "beautiful",
        "wonderful",
        "that sounds good",
    ),
    "closing": (
        "今日はここまで",
        "これで行きます",
        "これで決まりです",
        "これで決まり",
        "またね",
        "ではまた",
        "さようなら",
        "we'll go with this",
        "we will go with this",
        "bye",
        "goodbye",
        "see you",
        "that's all",
    ),
}

_FILLERS = tuple(
    sorted(
        (
            "ですね",
            "です",
            "ねえ",
            "ね",
            "よ",
            "な",
            "わ",
            "それ",
            "ほんと",
            "本当に",
            "とても",
            "すごく",
            "really",
            "so",
            "very",
            "oh",
            "wow",
            "ah",
            "one",
            "that",
            "okthen",
            "then",
        ),
        key=len,
        reverse=True,
    )
)


# 天気・気分の一言（「今日は寒いね」「It's cold today」）。公園の注意を並べず短く応じる。
# 文全体がこの形のときだけ（「寒いけど滝は見られる？」などは事実の経路）
_WEATHER_MOOD = re.compile(
    r"(?:今日は|きょうは|今日も|きょうも|なんだか|ちょっと|すごく|本当に)?"
    r"(?:(?:(?:寒|暑|涼し|蒸し暑|肌寒|あったか|暖か|温か|眠)い|疲れた)(?:です|でした)?(?:ね|よね|な|ねえ|なあ|わ)?"
    r"|(?:(?:いい|良い)天気|雨|雪|晴れ)(?:です|だ|でした|だった)(?:ね|よね|な|ねえ|なあ)?)[。.!！〜ー…]*"
    r"|(?:it's|it is|it was|it's been|i'm|i am|i feel|feeling)\s+(?:so\s+|really\s+|quite\s+|a bit\s+|pretty\s+|very\s+)?"
    r"(?:cold|hot|chilly|warm|freezing|humid|rainy|raining|snowing|sunny|nice out|tired|sleepy)"
    r"(?:\s+(?:today|out|outside|here|this morning))?[.!~]*"
)


def is_weather_mood(text):
    """天気・気分の一言（「今日は寒いね」）か。プランへの相づちではない。"""
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'").strip()
    mood = re.sub(r"^(?:そういえば|ところで)[、, ]*|[,、]?\s*(?:by the way)[.!]*$", "", text).strip()
    return not re.search(r"[?？\d]", text) and bool(_WEATHER_MOOD.fullmatch(mood))


def small_talk_kind(text, lang="ja"):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'").strip()
    if re.search(r"[?？\d]", text):
        return None
    if is_weather_mood(text):
        return "feeling"
    if len(text) > (38 if lang == "en" else 22) or (lang == "en" and len(text.split()) > 6):
        return None
    rest = re.sub(r"[\s、,。.!！~〜ー]+", "", text)
    phrases = sorted(((re.sub(r"\s+", "", p), k) for k, ps in _PHRASES.items() for p in ps), key=lambda x: -len(x[0]))
    kinds = []
    while rest:
        match = next(((p, k) for p, k in phrases if rest.startswith(p)), None)
        if match is None:
            # 語尾・つなぎ（「なるほどね」「いいね、それ」「oh cool」）は読み飛ばす。これだけでは相づちにしない
            filler = next((f for f in _FILLERS if rest.startswith(f)), None)
            if filler is None or (not kinds and rest == filler):
                return None
            rest = rest[len(filler) :]
            continue
        p, kind = match
        kinds.append(kind)
        rest = rest[len(p) :]
    return next((k for k in ("closing", "thanks", "feeling", "ack") if k in kinds), None)


def small_talk_instruction(lang):
    return SMALL_TALK_INSTRUCTION_EN if lang == "en" else SMALL_TALK_INSTRUCTION_JA


def grounded_ack(text, user_text, history, data):
    """相づちだけを残す：新しい数・名前や、空き・安全の断定は足さない。"""
    from app.usecases.dialogue.reply_guards import sentences

    context = unicodedata.normalize("NFKC", " ".join([user_text, *history[-2:]])).casefold()
    names = set()
    for collection in (data.activities, data.sites):
        for item in collection.values():
            for lang in ("ja", "en"):
                name = item.name(lang) if callable(item.name) else item.display_name(lang)
                if name:
                    names.add(unicodedata.normalize("NFKC", name).casefold())
    names.update(unicodedata.normalize("NFKC", n).casefold() for n in data.areas.values() if n)
    names.update(
        unicodedata.normalize("NFKC", f["name"]).casefold() for f in data.facilities if isinstance(f.get("name"), str)
    )
    names.update(
        unicodedata.normalize("NFKC", n).casefold()
        for origin in data.origins
        for n in (origin.label, origin.name_en, *origin.aliases)
        if n
    )
    assertion = re.compile(
        r"飲めます|入れます|営業|開いて|安全|危険|大丈夫|できます|can drink|is open|safe|dangerous|allowed", re.I
    )
    kept = []
    for sentence in sentences(text):
        normalized = unicodedata.normalize("NFKC", sentence).casefold()
        if assertion.search(normalized):
            continue
        if any(n not in context for n in re.findall(r"\d+(?:[.:]\d+)*", normalized)):
            continue
        if any(name in normalized and name not in context for name in names):
            continue
        kept.append(sentence)
    return (" " if re.search(r"[a-z]", text, re.I) else "").join(kept).strip()
