"""発話の種類を決める判定（質問か・追加の相談か・先にプランを出すか・昼の依頼か・短い返事か）。文面だけで決める"""

from __future__ import annotations

import re
import unicodedata
from datetime import date as Date

from app.usecases.dialogue.plan_day_routing import (
    DESTINATION_ONLY,
    PLAN_REQUEST,
    STRONG_PLAN,
    TRIP_REFLECTION,
    fold_text,
)
from app.usecases.planning.core.dates import find_date_phrases, looks_like_datetime
from app.usecases.planning.read.matching import strip_punct_lower
from app.usecases.text import nfkc


def bare_number_while_asking(user_text: str, shown_status: str | None) -> bool:
    """日付・時刻の聞き返し中だけ裸の数字も案内対象にする。"""
    return (
        shown_status in ("need_time", "need_date", "need_question")
        and re.fullmatch(r"\s*\d{1,2}\s*", unicodedata.normalize("NFKC", user_text)) is not None
    )


def has_question_clause_after_request(text: str) -> bool:
    """要望の後の独立した質問節があるか。"""
    clauses = [
        m.group().strip() for m in re.finditer(r"[^。．.!！?？\n]+[。．.!！?？\n]*", text or "") if m.group().strip()
    ]
    return len(clauses) >= 2 and any(QUESTION.search(c) for c in clauses[1:])


def aversion_request(text: str) -> bool:
    return bool(
        re.search(
            r"嫌|いや|苦手|興味[がは]?ない|関心[がは]?ない|避けたい|人が多い|\b(?:dislike|don.t like|not into|crowds)\b",
            text,
            re.I,
        )
    )


_LUNCH_REQUEST = re.compile(
    r"(?:昼食|お昼|ランチ|昼ごはん|昼ご飯)[^。？?]*(?:決めて|選んで|考えて|探して)"
    r"|\b(?:pick|choose|decide on|find)\s+(?:us\s+|for us\s+)?(?:a|the|one|our)?\s*(?:lunch|place to eat|restaurant|place for lunch)"
    r"|\b(?:pick|choose|decide|find)\b[^.?!]*\b(?:lunch|place to eat|restaurant)\b[^.?!]*\b(?:for us|one)\b"
    r"|\blunch\b[^.?!]*\b(?:pick|choose|decide)\s+(?:one|for us|it)\b"
    r"|\blunch spot please\b",
    re.I,
)


def lunch_request(text: str) -> bool:
    """お昼の場所を決める依頼（「お昼を決めて」「Pick a lunch place for us」）。依頼の動詞の無い問い
    （「お昼はどこで食べればいい？」）は問いのまま。"""
    t = unicodedata.normalize("NFKC", text)
    if _LUNCH_REQUEST.search(t):
        return True
    # 「Where should we eat lunch? Pick one for us.」：お昼の問いのあとの「1つ選んで」も依頼
    return bool(
        re.search(r"\blunch\b|\beat\b", t, re.I)
        and re.search(r"\b(?:pick|choose|decide on)\s+(?:one|a place|a spot)\b", t, re.I)
    )


FACT_WORDS = re.compile(
    r"駐車場|トイレ|電話|連絡先|問い?合わせ|営業時間|開館|休館|定休|料金|入館料|入場料|運賃|いくら|何台|何時|何分"
    r"|何円|何人|予約|売店|自販機|自動販売機|水場|シャワー|更衣室|授乳|おむつ|レンタル|貸し?出し|バス|タクシー"
    r"|時刻|標高|距離|何キロ|何km|所要|混雑|携帯|電波"
    # 英語。大文字小文字を問わず語の境界で当てる（"waterfall" は water に当たらない）
    r"|(?i:\b(?:parking|toilets?|restrooms?|bathrooms?|phone|contact|hours|opens?|clos(?:e|es|ed|ing)|until"
    r"|fees?|price|cost|how\s+much|how\s+many|tickets?|admission|fare|reservations?|reserve|booking|book|shops?"
    r"|stores?|vending|water|showers?|changing\s+rooms?|nursing|diapers?|rental|rent|bus|taxi|train|timetable"
    r"|schedule|altitude|elevation|distance|how\s+far|how\s+long|crowded|busy|signal|reception|cell|wifi)\b)"
)


# 英語は「?」か、文頭・文の区切りのあとの疑問語に限る（"I want to…" や "make the afternoon an onsen" は要望）
QUESTION = re.compile(
    r"[？?]|(?:です|ます|ある|あります|でしょう)か|教えて|知りたい|わかる|分かる"
    r"|(?i:(?:^|[.!;])\s*(?:what|when|where|which|why|how|is\s+there|are\s+there|do\s+they|does\s+it|can\s+i"
    r"|can\s+we|could\s+you|should|tell\s+me|let\s+me\s+know|i'd\s+like\s+to\s+know|wondering)\b)"
)


# 新しい相談の合図（「別の日のプランも作って」。LLM に判断させない）。
# - _OTHER_DAY_CUE：それだけで別の日の追加の相談（「別の日のプラン」「他の日も」「ほかの日の分」「もう1日」）
# - _ADDITIVE_CUE：date_text が別の日のときだけ追加の相談（「10月25日のプランも作って」「明日のもお願い」
#   「明日の分も組んで」「もう一つ」）。「〜も」の前が日・曜・週・末・の・分・プランのときに限る（「温泉も見たい」は要望）
# 英語は語の境界で当てるため、空白を消す strip_punct_lower 前の文にも当てる
_OTHER_DAY_CUE = re.compile(
    r"(?:別|他|ほか)の日(?:のプラン|の分|も)|もう(?:一|1)日"
    r"|(?i:\b(?:another|other|a\s+different|one\s+more|an\s+extra|a\s+second)\s+day\b)"
)


_ADDITIVE_CUE = re.compile(
    r"(?:日|曜|週|末|の|分|プラン)も(?:作|つく|組|くん|考|欲し|ほし|お願い|頼|見たい|出し)|もう(?:一|1)つ"
    r"|(?i:\b(?:also|as\s+well|another\s+plan|one\s+more\s+plan)\b|\btoo\b(?=\s*[.!?,;:]*\s*$))"
)


def wants_another_plan(user_text: str, date_changed: bool) -> bool:
    """表示中のプランに加えて別の日のプランを求める発話か（単純な規則）。

    英語の too は文末だけ、instead は追加より日付変更を優先する。
    date_changed は date_text が表示中のプランと別の日に解けたか。合図の無い日付の変更（「やっぱり明日に
    する」「10月25日はどう？」）は False（条件の変更として組み直す）。
    """
    t = strip_punct_lower(user_text)
    raw = nfkc(user_text)  # 英語の語の境界（空白）を残した文
    # 日本語の追加の合図より質問を優先する
    if re.search(r"[日曜週末]も", t) and is_question(raw):
        return False
    return bool(_OTHER_DAY_CUE.search(t) or _OTHER_DAY_CUE.search(raw)) or (
        date_changed
        and not re.search(r"\binstead\b", raw, re.I)
        and bool(_ADDITIVE_CUE.search(t) or _ADDITIVE_CUE.search(raw))
    )


def safety_question(text: str) -> bool:
    return bool(
        re.search(r"危な|危険|安全|クマ|熊|単独行", text)
        and re.search(r"[？?]|ないか|大丈夫|教えて|注意|危なくない", text)
    )


def is_question(user_text: str) -> bool:
    """質問の形（日本語の問い・英語の疑問語）か。"""
    return bool(QUESTION.search(user_text or ""))


def asks_about_shown_plan(user_text: str, today: Date) -> bool:
    """表示中のプランがあり何も変わらない plan_day の発話が、質問か。

    個別の事実の問い（asks_fact_beyond_plan）に加え、日付の語句のある問い（「明日は雨ですか？」）も質問とする
    （表示中のプランがあるときは date_text の無い日付の語句で組み直さないので、組み直しても同じプランになる）。
    """
    t = user_text or ""
    return asks_fact_beyond_plan(t) or (bool(QUESTION.search(t)) and bool(find_date_phrases(t, today)))


def asks_fact_beyond_plan(user_text: str) -> bool:
    """発話がプランの相談に加えて個別の事実を聞いているか（単純な規則）。"""
    return bool(FACT_WORDS.search(user_text or "")) and bool(QUESTION.search(user_text or ""))


_TRIP_REQUEST = re.compile(
    r"プラン|日帰り|行きたい|行こう|行ける|行って|出かけ|過ごし|コース|組んで|予定"
    r"|\b(?:go|going|visit|trip|travel|head|plan|itinerary|day out)\b",
    re.IGNORECASE,
)


_WEATHER_REQUEST = re.compile(r"天気|予報|雨|\b(?:weather|forecast|rain)\b", re.IGNORECASE)


def wants_plan_first(user_text: str) -> bool:
    """日時付き旅行相談と、条件なしの企画依頼を初回 plan_day に送るか。

    facility_questions.PLAN_REQUEST_HINT の日付だけの語は旅行意図に含めず、事実・天気の問いを除く。
    日付解析の基準日は固定し、現在時刻や外部サービスに依存しない純粋判定とする。
    """
    if TRIP_REFLECTION.fullmatch(fold_text(user_text)):
        return False
    if PLAN_REQUEST.search(fold_text(user_text)) or DESTINATION_ONLY.fullmatch(fold_text(user_text)):
        return True
    if (
        STRONG_PLAN.search(fold_text(user_text))
        and not asks_fact_beyond_plan(user_text)
        and not FACT_WORDS.search(user_text)
        and not _WEATHER_REQUEST.search(user_text)
    ):
        return True
    return bool(
        _TRIP_REQUEST.search(user_text)
        and not asks_fact_beyond_plan(user_text)
        and not FACT_WORDS.search(user_text)
        and not _WEATHER_REQUEST.search(user_text)
        and (
            looks_like_datetime(user_text)
            or any(d is not None for _, d in find_date_phrases(user_text, Date(2000, 1, 1)))
        )
    )


_BARE_RECOMMENDATION = re.compile(
    r"^\s*(?:何か|なにか)?(?:おすすめ|オススメ|お勧め)(?:は|って|ある|ありますか|を教えて(?:ください)?)?\s*[？?！!。]*\s*$"
    r"|^\s*(?:any\s+)?(?:recommendations?|suggestions?)\s*\??\s*$"
    r"|^\s*what\s+(?:do|would)\s+you\s+(?:recommend|suggest)\s*\??\s*$",
    re.I,
)


def bare_recommendation(text: str) -> bool:
    text = text.strip().rstrip("．。！!….?？").strip()
    return bool(
        _BARE_RECOMMENDATION.fullmatch(text)
        or re.fullmatch(
            r"(?:おすすめで(?:組んで|お願い(?:したい|します)?)?|お任せで|おまかせ(?:で)?|任せます|任せる|適当に|いい感じに)"
            r"|(?:whatever you recommend|surprise me|up to you|your pick|just recommend something)",
            text,
            re.I,
        )
    )


_STOP_QUESTIONS = re.compile(
    r"(?:聞き取りを|質問を)?やめて[、。\s]*進めて|もう(?:組んで|作って|プランを)|早く(?:組|作)|とりあえず(?:組|作|プラン)|"
    r"\bjust (?:make|build|plan)\b|\bplan it now\b|\bthat[\']?s enough questions\b|\bstop asking\b",
    re.I,
)


def stop_questions_requested(text: str) -> bool:
    return bool(_STOP_QUESTIONS.search(text))


YES = (
    "はい",
    "うん",
    "ええ",
    "延ばして",
    "延ばす",
    "伸ばして",
    "お願い",
    "そうして",
    "そうする",
    "それで",
    "それでいい",
    "いいよ",
    "いいです",
    "これでいい",
    "いいね",
    "決まり",
    "that's fine",
    "sounds good",
    "perfect",
    "お願いします",
    "おねがいします",
    "yes",
    "ok",
    "okay",
    "sure",
    "please",
    "extend",
    "extend it",
    "go ahead",
    "yes please",
)


NO = (
    "このままで",
    "このまま",
    "このままでいい",
    "このままがいい",
    "そのままで",
    "そのままでいい",
    "いいえ",
    "いや",
    "いやいい",
    "やっぱりいい",
    "やっぱりやめておく",
    "やっぱりやめる",
    "やめておく",
    "やめて",
    "やめます",
    "いらない",
    "結構",
    "大丈夫",
    "だいじょうぶ",
    "no",
    "nope",
    "keep as is",
    "keep it",
    "leave it",
    "no thanks",
    "no thank you",
    "never mind",
    "nevermind",
)


def short_reply(text: str) -> str:
    """短い返事を比べやすくする（「延ばしてください」「はい、お願いします」→「延ばして」「はい」）。"""
    w = unicodedata.normalize("NFKC", text).strip().casefold()
    w = re.sub(r"[。.!！?？、,\s]+$", "", w)
    base = w
    w = (
        re.sub(
            r"(?:ください|下さい|ほしい|欲しい|もらえますか|くれますか|お願いします|おねがいします|します|です)$", "", w
        )
        or base
    )
    w = re.sub(r"^(はい|yes|ok|okay)[、,\s].*$", r"\1", w)
    return w.strip("、, ")


def declined(text: str) -> bool:
    """確認・案への断りの返事か（「いいえ」「やっぱりいい」「大丈夫です」「never mind」。「いや、いいです」の読点は無視する）。"""
    word = short_reply(text)
    return word in NO or re.sub(r"[、,]", "", word) in NO
