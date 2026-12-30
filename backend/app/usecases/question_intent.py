"""情報の質問と、行程の明示的な依頼との境目（共有）。"""

import re
import unicodedata

from app.usecases.text import nfkc

TOPICS = {
    "pets": {"犬", "いぬ", "わんちゃん", "ワンちゃん", "ワンコ", "ペット", "dog", "pet"},
    "accessibility": {"車椅子", "車いす", "バリアフリー", "足が悪い", "杖", "歩くのが大変", "ベビーカー", "wheelchair"},
    "indoor": {"屋内", "室内", "indoors", "indoor"},
    "outdoor": {"屋外", "外の", "outdoor"},
    "change": {"して", "変え", "替え", "減ら", "組み直", "change", "reduce", "make"},
    "concern": {
        "困る",
        "心配",
        "不安",
        "どうしよう",
        "降ったら",
        "大丈夫",
        "平気",
        "問題な",
        "楽しめ",
        "できる",
        "できます",
        "向いて",
        "what if",
        "okay",
        "suitable",
    },
    "light_meal": {
        "軽食",
        "軽め",
        "さっと",
        "light lunch",
        "quick lunch",
        "昼を軽く",
        "昼は軽く",
        "食を軽く",
        "食は軽く",
        "飯を軽く",
        "飯は軽く",
        "ランチを軽く",
        "ランチは軽く",
        "lighter lunch",
        "make lunch light",
    },
    "rain": {"雨", "雨天", "天気が悪い", "rain"},
    "current": {"今", "今日", "この時期", "まだ", "now"},
    "visit": {"行ける", "いける", "見られる", "見れる", "やってる", "やっています", "時期", "開いて", "visit", "open"},
    "ai_names": {"chatgpt", "gemini", "copilot", "claude", "普通のai", "他のai", "ほかのai", "一般的なai", "other ai"},
    "difference": {"違", "ちが", "できる", "different", "compare"},
    "self": {"このai", "あなた", "このシステム", "this ai", "this system"},
    "sources": {
        "参考",
        "もと",
        "元",
        "根拠",
        "情報",
        "データ",
        "出典",
        "情報源",
        "基づ",
        "source",
        "based",
        "data",
        "information",
        "reference",
    },
}


def topic(text, name):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return any(
        word.casefold() in normalized or (name == "ai_names" and word.casefold() in re.sub(r"\s+", "", normalized))
        for word in TOPICS[name]
    )


def explicit_plan_request(text):
    return bool(
        re.search(
            r"プラン|組んで|計画|連れてって|(?:行き|過ごし|回り|周り|旅行し|観光し)たい|(?:make|plan|build|create)\b[^.?!]*\b(?:trip|itinerary|plan)|\b(?:want|would like) to (?:go|visit|travel)|\bitinerary\b",
            text,
            re.I,
        )
    )


def conditional_consultation(text):
    return bool(
        re.search(
            r"(?:雨|子ども|子供|車なし|午後だけ|一人).*(?:でも|で)(?:楽しめる|行ける|遊べる)|\b(?:can|could).*(?:enjoy|go|visit|have fun).*(?:rain|children|kids|without a car|afternoon|alone)",
            text,
            re.I,
        )
    )


def question_not_plan(text, lang="ja", *, include_place=True):
    text = nfkc(text).strip()
    from app.usecases.planning.read.edit_parse import quoted_question

    if quoted_question(text):
        return True
    if explicit_plan_request(text) or rain_change_request(text):
        return False
    if place_category(text):
        return True
    is_question = bool(
        re.search(
            r"[?？]|(?:か|ある|いける|行ける|どう|おすすめは)[。!！]*$|どこ|何|いつ|どう|どれくらい|どのくらい|\b(?:who|what|when|where|why|how)\b|^\s*(?:can|could|may|is|are|do|does|will|would|should)\b",
            text,
            re.I,
        )
    )

    if not is_question:
        return False
    # 単なるおすすめの依頼は、疑問符があっても体験の聞き取りを始める。
    # 具体的な話題・場所についての質問だけが、その聞き取りを飛ばす
    if any(topic(text, name) for name in ("pets", "accessibility", "rain", "ai_names", "self")):
        return True
    if current_visit_question(text):
        return True
    # これらの情報の質問は、直前のやりとりの場所を指せる
    if re.search(
        r"何が見られる|いつ開|どう行く|(?:どれくらい|どのくらい)歩く|\bhow long\b.*\bwalk\b|\bis it open\b", text, re.I
    ):
        return True
    if not include_place:
        return False
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.read.edit_parse import mentioned_activities

    return bool(mentioned_activities(text, get_planning_data()))


# 「雨の日にしたい」「雨の日版にしてほしい」「I want a rainy day plan」（「して」の語を含まない、雨の日の指定）
_RAIN_DAY_WISH = re.compile(
    r"雨(?:の日|天)?(?:版)?(?:に|で|を)?(?:したい|してほしい|にしてみたい)|\b(?:want|prefer|like)\s+(?:a\s+|the\s+)?rain(?:y)?[- ]day\b",
    re.I,
)


def rain_change_request(text):
    """希望の天気への対応は、疑問の形でも編集として扱う。"""
    target = topic(text, "indoor") or topic(text, "rain") or (topic(text, "outdoor") and "減ら" in text)
    request = (
        topic(text, "change")
        or (topic(text, "indoor") and any(w in text for w in ("できる", "できます")))
        or bool(_RAIN_DAY_WISH.search(text))
    )
    return bool(target and request and not any(w in text for w in ("しない", "変えない", "減らさない")))


def place_category(text):
    if (
        explicit_plan_request(text)
        or topic(text, "change")
        or not re.search(r"どこ|どれ|何|\b(?:where|which|what)\b", text, re.I)
    ):
        return None
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.read.edit_parse import mentioned_activities

    if mentioned_activities(text, get_planning_data()):
        return None
    return next(
        (
            tag
            for word, tag in (("温泉", "onsen"), ("滝", "water"), ("湿原", "wetland_forest"), ("食事", "food"))
            if word in text
        ),
        None,
    )


def current_visit_question(text):
    """季節のアクセスの質問に、訪問の準備の助言は含めない。"""
    visit_text = re.sub(r"(?:今の|この)時期", "", text)
    return (
        topic(text, "current")
        and topic(visit_text, "visit")
        and not re.search(
            r"服装|持ち物|注意|装備|靴|着て|格好|準備|気を[つ付]け|wear|clothing|bring|equipment|precaution", text, re.I
        )
    )


def area_change_request(text, data):
    from app.usecases.planning.read.area_mentions import area_mentions

    if re.search(
        r"エリア(?:は|を)?(?:外して|解除)|どこでもいい|anywhere|(?:clear|remove|reset).{0,15}areas?", text, re.I
    ):
        return []
    from app.usecases.planning.read.edit_parse import mentioned_activities

    for clause in re.split(r"[。！？!?\n]", text):
        areas = area_mentions(clause, data)
        if (
            areas
            and re.search(r"だけ(?:に|で|$)|にして|絞|限定|only|restrict", clause, re.I)
            and ("エリア" in clause or not mentioned_activities(clause, data))
        ):
            return areas
    return None
