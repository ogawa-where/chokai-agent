"""質問待ち・プラン無しのときに plan_day へ回すかの純粋な判定（聞き返しの答えの読み分けを含む）（状態は変えない・モデルは呼ばない）。

線の引き方:
- 質問待ち（need_*）では、発話がその問いへの答えらしいとき（pending_answer）か、プランの依頼・
  条件の変更（日付・時刻・人数・車・行き先）を含むときだけ plan_day に回す。疑問文・相づち・雑談は
  ふつうの経路（検索・scope_note・相づち）で答え、カードは表示のまま残す。
- プランが無いときは、プランの相談（plan_intent）と短い曖昧な相談（default_plan_request）に plan_day を渡す。
  好み・経験・感想だけの文（「旅行が好き」「写真が趣味」）では渡さない。
"""

import re
from datetime import date

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.i18n import MESSAGES, t
from app.usecases.text import nfkc


def fold_text(text):
    return nfkc(text).casefold().replace("’", "'").strip()


# 「どこでもいい」「何時からでも」「なんでも」は疑問ではなく答え（おまかせ）
_ANY = re.compile(r"(?:どこ|いつ|何時|なん時|なに|何|どれ|どちら|どっち)(?:から|で|に)?でも|なんでも")
_QUESTION_JA = re.compile(
    r"[?？]|(?:です|ます|でしょう|ある|あります|いる|います)か|かな[。.!]*$|かしら|教えて"
    r"|どこ|いつ|何|なに|なん[でだの]|どう(?!ぞ)|どれ|どの|どんな|どちら|どっち|なぜ|いくら"
)
_QUESTION_EN = re.compile(
    r"(?:^|[.!;,]\s*|\b(?:so|and|but|okay|ok|oh|hmm|well)\s*,?\s+)"
    r"(?:what|when|where|which|who|whose|why|how)\b"
    # 助動詞は主語が続くときだけ問い（「... and do something I can only do here」は答え）
    r"|(?:^|[.!;,]\s*|\b(?:so|and|but|okay|ok|oh|hmm|well)\s*,?\s+)"
    r"(?:is|are|was|were|do|does|did|can|could|would|will|should|shall|may|isn't|aren't|don't|doesn't)\s+(?:i|you|we|they|he|she|it|there|this|that|these|those|the|a|an|my|your|our|any|anything|someone|somebody|people|kids|children)\b"
    r"|\bi wonder\b|\bwondering\b|\btell me\b|\bi'd like to know\b"
)


def question(text):
    """疑問文か（？、疑問詞、文頭の助動詞、「〜ですか」「I wonder」）。「どこでもいい」は疑問にしない。"""
    t = _ANY.sub("", fold_text(text))
    return bool(_QUESTION_JA.search(t) or _QUESTION_EN.search(t))


# 感想の「旅行が好き」ではなく、企画・相談の依頼を拾う
PLAN_REQUEST = re.compile(
    r"旅行を企画|企画して|計画して|旅行(?:の)?(?:企画|計画|相談|プラン)"
    r"|観光(?:したい|して|の相談)|案内して|遊びたい|回りたい|めぐりたい"
    r"|\b(?:plan (?:my|a) trip|organize|put together (?:a|an) (?:day|trip|outing)"
    r"|sightseeing|excursion|outing|what can i do|things to do)\b"
)
_VAGUE_PLAN = re.compile(
    r"(?:企画|計画|プラン|旅|旅行|観光|ドライブ|散策|ハイキング|トレッキング|遊び|お出かけ|日程|行程|スケジュール)"
    r"(?:を|が|も)?(?:立て|練り|考え|作|組|決め|欲し|ほし|したい|お願い|頼み|してほしい|もらえ)"
    r"|何かしたい|なんかしたい|遊びたい"
    r"|\b(?:plan|planning|itinerary|trip|ideas|a day out|what should i do|i want to go)\b"
)
_PLAN_ONLY = re.compile(
    r"(?:企画|計画|プラン|旅|旅行|観光|ドライブ|散策|ハイキング|トレッキング|遊び|お出かけ|日程|行程|スケジュール)[。.!?]*"
)

TRIP_REFLECTION = re.compile(
    r"(?:旅行|観光|企画|計画|プラン)(?:が好き|は楽しかった|の思い出|の仕事(?:をしています|です))[。.!]*"
    r"|i (?:love|like|enjoy) (?:traveling|trips|sightseeing|excursions|outings)[.!]*"
    r"|(?:my|our|the) (?:last )?(?:trip|excursion|outing) was (?:fun|great|lovely)[.!]*"
)
DESTINATION_ONLY = re.compile(
    r"(?:鳥海国定公園|鳥海山)(?:です|でお願いします)?[。.!]*"
    r"|(?:chokai quasi-national park|mount chokai|mt\.? chokai)[.!]*"
)


_PLAN_WORDS = re.compile(
    r"プラン|日帰り|行きたい|行こう|行ける|行って(?!き|た)|出かけ|過ごし|予定|コース|組んで|どこに行|何をし|見たい|散策したい|入りたい"
    r"|\b(?:plan|planning|itinerary|trip|visit|go to|go on|want to go|like to walk|like to start|recommend.*places|see waterfalls)\b"
)
# 依頼の形（疑問の形でも依頼として読む：「Can we plan ...?」「明日にしてもらえますか」）
STRONG_PLAN = re.compile(r"プラン|日帰り|組んで|作って|\b(?:plan|itinerary|day trip)\b")
_SMALL_TALK_DATE = re.compile(
    r"天気|寒|暑|雨|雪|晴れ|\b(?:cold|hot(?!\s*springs?)|rain|snow|sunny|weather|forecast|was|yesterday)\b"
)


_NOT_GOING = re.compile(
    r"didn't|did not|don't feel like|didn't feel like|wasn't|weren't|haven't made plans|no plans"
    r"|気が(?:し|起き|乗ら)な|行かなかった|出かけなかった|出かけたくな|行けなかった|予定はまだ|まだ決めて"
)
# 情報の依頼（疑問符の無い「〜について教えて」「Tell me about …」）は検索で答える。プランを組み直さない
_INFO = re.compile(
    r"\btell me (?:about|more)\b|\bexplain\b|\bwhat about\b|について(?:教えて|知りたい|聞きたい)|を教えて|のこと(?:を|も)?教えて|(?:も|を)教えて"
)


def info_request(text):
    return bool(_INFO.search(fold_text(text)))


def new_plan_request(text):
    """表示中でも、新しいプランの相談は plan_day へ。"""
    from app.usecases.dialogue.question_intent import question_not_plan

    if question_not_plan(text):
        return False
    t = fold_text(text)
    return bool(
        re.search(
            r"\bplan (?:a|an|another|our|the)? ?(?:day|trip|outing)|\b(?:a|another) day trip\b|\bnew plan\b"
            r"|日帰り(?:の)?(?:プラン|旅行)?(?:を)?(?:相談|組|作)|新しい(?:プラン|相談)|別の日",
            t,
        )
    )


def conditional_consultation(text):
    from app.usecases.dialogue.question_intent import conditional_consultation as matches

    return matches(fold_text(text))


def plan_intent(text, today=date(2000, 1, 1)):
    """プランが無いときの行き先・過ごし方の相談。"""
    if conditional_consultation(text):
        return True
    from app.usecases.dialogue.question_intent import question_not_plan

    if question_not_plan(text):
        return False
    from app.usecases.planning.core.dates import find_date_phrases
    from app.usecases.planning.read.request_kind import bare_recommendation, wants_plan_first

    t = fold_text(text)
    if TRIP_REFLECTION.fullmatch(t):
        return False
    if _NOT_GOING.search(t) and not (STRONG_PLAN.search(t) or PLAN_REQUEST.search(t)):
        return False  # 「寒くて出かける気にならなかった」は相談ではない
    if re.search(
        r"いい(?:感じの)?(?:とこ|ところ).*ない|おすすめ(?:ある|は|ですか)|どこがいい|何がおすすめ|\b(?:any good spots|what do you recommend)\b",
        t,
    ) and not p_fact(text):
        return True
    if PLAN_REQUEST.search(t) or _VAGUE_PLAN.search(t) or _PLAN_ONLY.fullmatch(t) or DESTINATION_ONLY.fullmatch(t):
        return True
    if _PLAN_WORDS.search(t) or bare_recommendation(t) or wants_plan_first(text):
        return True
    # 日付だけの書き出し（「明後日」「Tomorrow from 9」）は行程の相談の省略形。天気・過去の話は除く
    return bool(find_date_phrases(t, today)) and not question(t) and not _SMALL_TALK_DATE.search(t)


def bare_affirmative(text):
    """聞き返しへの肯定だけ（感謝・感想を混ぜた返事は除く）。"""
    return bool(re.fullmatch(r"(?:はい|お願いします|そうです|それで|yes|please|sure)[。.!！]*", fold_text(text)))


def resume_plan_request(text, previous, lang="ja"):
    """プラン無しで、相づち以外の応答への肯定なら聞き取りを再開する。"""
    from app.usecases.dialogue.small_talk_reply import small_talk_kind

    return bool(previous and bare_affirmative(text) and not small_talk_kind(previous, lang))


def default_plan_request(text, lang="ja", today=date(2000, 1, 1)):
    """プラン無しの短い相談は聞き取りへ。"""
    from app.usecases.dialogue.question_intent import question_not_plan

    if question_not_plan(text):
        return False
    from app.usecases.dialogue.small_talk_reply import small_talk_kind

    t = fold_text(text)
    if not t or small_talk_kind(t, lang) or TRIP_REFLECTION.fullmatch(t):
        return False
    # 好み・経験・挨拶と、明らかに公園外の相談は従来の経路に残す。
    if re.search(
        r"好き|趣味|楽しかった|仕事|こんにちは|おはよう|こんばんは|\b(?:hello|hi|love|like|enjoy|was|yesterday|job|work)\b"
        r"|東京|大阪|京都|北海道|沖縄|料理|プログラ|株価|政治|医療|\b(?:tokyo|osaka|kyoto|hokkaido|okinawa|recipe|coding|stocks|politics|medical)\b",
        t,
    ):
        return False
    if _NOT_GOING.search(t) or _SMALL_TALK_DATE.search(t):
        return False
    if plan_intent(text, today):
        return True
    if question(t) or info_request(t) or re.search(r"とは|について", t):
        return False
    return len(t.split()) <= 12 if re.search(r"[a-z]", t) else len(t) <= 40


_DAY_WORDS = re.compile(
    r"曜日|[月火水木金土日]曜|週末|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend)\b"
)
_TIME_WORDS = re.compile(
    r"\d|[一二三四五六七八九十]+時|朝|午前|午後|昼|夕方|日の入り|今から|すぐ"
    r"|\b(?:morning|afternoon|noon|midday|evening|sunset|now|right away|early|late)\b"
)
_ORIGIN_WORDS = re.compile(
    r"現在地|(?:駅|道の駅|市|町|村|インター|IC|空港|ホテル|旅館|自宅|家)(?:から|を出発|から出発|です|だ|で|集合(?:です|だ)?|発(?:です|だ)?)?[。.!]*$|から(?:出発|出ます|行きます|です)?[。.!]*$"
    r"|\b(?:station|michi.no.eki|airport|hotel|interchange)\b|^(?:starting |leaving )?from\b|^(?:from )?here\b|^(?:tap|org-)",
    re.I,
)
_ANY_ANSWER = re.compile(
    r"どれでも|どちらでも|どっちでも|どこでも|いつでも|何時(?:から)?でも|でも(?:いい|大丈夫|構わない)|任せ|\b(?:any|either|whichever|anything)\b"
)
_CONDITION = re.compile(
    r"(?:\d+|[一二三四五]|one|two|three|four|five|six)\s*(?:人|名|adults?|people|persons?|of us)|ひとり|ふたり|一人|二人|三人|夫婦|家族|子ども|子供|子連れ|小学|中学|幼児|赤ちゃん"
    r"|出発|帰りたい|に帰|までに|まで(?:に)?(?:戻|帰)|\d{1,2}\s*時|\d{1,2}:\d{2}|午前|午後|(?:朝|昼|夕方)から"
    r"|\b(?:alone|solo|by myself|just me|my wife and i|me and my wife|couple|family|kids?|children|toddler|baby|start(?:ing)? (?:at|from|around)|leave at|back by|be back|return by|in the (?:morning|afternoon)|\d{1,2}\s*(?:am|pm|a\.m\.|p\.m\.))\b"
)
_REQUEST = re.compile(
    r"\b(?:can|could|shall) (?:we|you)\b|\blet's\b|\bplease\b|にして|して(?:ください|ほしい|もらえ)|でお願い|お願いします|に変え|に変更"
)


def pending_answer(shown, text, lang="ja", today=date(2000, 1, 1), data=None):
    """表示中の問い（need_*）への答えらしいか（値が正しいかではない）。"""
    from app.usecases.dialogue.small_talk_reply import small_talk_kind
    from app.usecases.planning.core.dates import find_date_phrases
    from app.usecases.planning.read.preference_mentions import INTEREST_WORDS
    from app.usecases.planning.read.request_kind import FACT_WORDS, NO, YES, short_reply
    from app.usecases.planning.read.value_mentions import OMAKASE_VALUES, value_mentions
    from app.usecases.planning.run.pending_answers import SITUATIONAL_WORDS

    t = fold_text(text)
    if not shown or not shown.status.startswith("need_") or not t:
        return False
    q = shown.question
    from app.usecases.planning.write.intake_cards import skip_requested

    if q and any(o.skip for o in q.options) and skip_requested(text):
        return True
    key = (
        q.key
        if q
        else {"need_date": "visit_date", "need_time": "start_time", "need_experience": "experience"}.get(shown.status)
    )
    if q and key in SITUATIONAL_WORDS and short_reply(t) in (*YES, *NO):
        return True
    if small_talk_kind(t, lang):
        return False
    asks = question(t)
    if key == "visit_date":
        # 「明後日はどう？」は日付の答え。「明日の天気は？」は問い
        dated = bool(find_date_phrases(t, today) or _DAY_WORDS.search(t) or re.fullmatch(r"\d{1,2}(?:日)?[。.!]*", t))
        return dated and not (asks and (_SMALL_TALK_DATE.search(t) or FACT_WORDS.search(text)))
    if asks:
        return False
    if q and any(o.label.casefold() in t or (o.answer and o.answer.casefold() in t) for o in q.options if o.label):
        return True
    if q and re.fullmatch(
        r"(?:第)?\d+(?:番|つ目)?(?:目)?(?:で|です|がいいです)?[。.!]*|(?:the )?(?:first|second|third|1st|2nd|3rd)(?: one)?[.!]*",
        t,
    ):
        return True
    if key in ("start_time", "end_time", "start_past", "stay"):
        from app.usecases.planning.apply.stay import parse_stay

        return bool(parse_stay(t, lang) or _TIME_WORDS.search(t) or _ANY_ANSWER.search(t) or OMAKASE_VALUES.search(t))
    if key == "origin":
        from app.usecases.planning.core.origin import resolve_place, stated_origin

        return bool(
            (data and (resolve_place(t.rstrip("。."), data, lang) or stated_origin(t, data, lang)))
            or _ORIGIN_WORDS.search(text.strip())
        )
    if key in ("values", "interest"):
        # 価値の問いには自由な願い（「とにかく休みたい」「のどかな時間を過ごしたい」）も答え。読めなければ
        # 分類（value_answer）に回る。疑問・相づちでなければ答えとして読む
        return True
    if key in ("experience", "focus"):
        from app.usecases.planning.read.edit_parse import mentioned_activities

        return bool(
            OMAKASE_VALUES.search(t)
            or _ANY_ANSWER.search(t)
            or any(value_mentions(t, lang, broad=True))
            or any(re.search(ja + r"|\b(?:" + en + r")s?\b", t) for ja, en in INTEREST_WORDS.values())
            or re.search(r"人が多い|混雑|静か|歴史|\b(?:crowds?|quiet|history)\b", t)
            or (data and mentioned_activities(t, data))
        )
    if key in SITUATIONAL_WORDS:
        return any(w in t for words in SITUATIONAL_WORDS[key] for w in words)
    # そのほかの問い（人数・同行者・食事など）：疑問・相づちでなければ答えとして読む（従来どおり）
    return True


def condition_change(text, today=date(2000, 1, 1), *, origin_words=True):
    """プランの依頼・条件の変更（日付・時刻・人数・車・行き先）を含むか。origin_words=False なら、出発地の言い方だけでは真にしない。"""
    from app.usecases.planning.read.condition_mentions import car_mention
    from app.usecases.planning.read.request_kind import stop_questions_requested

    t = fold_text(text)
    return bool(
        plan_intent(text, today)
        or stop_questions_requested(text)
        or car_mention(text)
        or _CONDITION.search(t)
        or (origin_words and _ORIGIN_WORDS.search(t))
        or re.search(r"雨が心配|体力|\bworried about (?:rain|walking)\b", t)
    )


def pending_plan_allowed(shown, text, lang="ja", today=date(2000, 1, 1), data=None):
    """質問待ちのとき plan_day に回してよいか。疑問文は、依頼の形で条件・プランを含むときだけ回す。"""
    from app.usecases.planning.core.dates import find_date_phrases
    from app.usecases.planning.read.request_kind import wants_plan_first

    if shown and shown.status.startswith("need_") and proceed_reply(text):
        return True
    if info_request(text):
        return False
    if shown and shown.status.startswith("need_") and data:
        from app.usecases.planning.read.edit_parse import is_edit_request, mentioned_activities

        if mentioned_activities(text, data) and (is_edit_request(text) or not question(text)):
            return True
    if pending_answer(shown, text, lang, today, data):
        return True
    t = fold_text(text)
    if question(text):
        return bool(
            PLAN_REQUEST.search(t)
            or (
                re.search(
                    r"組んで|作って|にして|変えて|して(?:ください|ほしい|もらえ)|お願い|\b(?:can|could|would) (?:you|we) (?:plan|make|change|switch to)\b|^(?:please )?(?:plan|make|change|switch to)\b|\blet's\b",
                    t,
                )
                and (
                    STRONG_PLAN.search(t)
                    or condition_change(text, today)
                    or find_date_phrases(t, today)
                    or wants_plan_first(text)
                )
            )
        )
    return condition_change(text, today)


_MORE_JA = re.compile(r"^(?:(?:もう少し|もうちょっと)(?:他|ほか|別)?|他|ほか|別|それ以外|もっと|違う|ちがう)")
# 「まだある？」「まだほかにありますか」は、あるかを尋ねる形だけ（「まだない」「まだいい」は拾わない）
_MORE_JA_STILL = re.compile(
    r"まだ(?:他|ほか|別)?(?:に|の)?(?:候補|体験)?(?:は|が|って)?(?:ある|あります|ありますか|あるの|ありそう|見せて(?:ください)?)"
)
# 先頭の語のあとが、めくる依頼の語だけでできているときに限る（「もっとゆっくり」「他に行きたい場所」は答え）
_MORE_JA_REST = re.compile(
    r"(?:に|の|は|が|を|で|も|か|って|ない|ありませ[んか]*|ある|あります|ありますか|ですか|でしょうか|候補|体験|場所|ところ|もの|見せ(?:て)?(?:ください)?|見たい|教え(?:て)?(?:ください)?|お願い(?:します)?|いい|ください|案|プラン)*"
)
_MORE_EN = re.compile(
    r"(?:anything else|something else|what else|any others?|other (?:options|ideas|places|experiences|choices|suggestions)"
    r"|more (?:options|ideas|places|experiences|choices|suggestions)|show (?:me )?more|different (?:options|ones|ideas)"
    r"|are there any (?:other options|others)|do you have (?:anything else|other options)"
    r"|can you show me (?:other options|more options)|what else do you have|any other ideas|show me more options"
    r"|(?:anything|something) different|(?:any )?other ones|what else is there|more)(?:,? please)?"
)
_MORE_NOT = re.compile(r"日|時|人|歩|車|天気|雨|曜|\b(?:day|time|walk|car|people|weather|tomorrow)\b")


def more_experiences(text):
    """札をめくる依頼だけ（「他にないですか？」「別のはありますか」「Are there any other options?」）。
    条件の続き（「もっと歩きたい」「別の日」）は拾わない。名指しは呼び出し側で先に除く。"""
    word = fold_text(text).strip("。.!！?？ ")
    if not word or len(word) > 40 or _MORE_NOT.search(word):
        return False
    head = _MORE_JA.search(word)
    return bool(
        (head and _MORE_JA_REST.fullmatch(word[head.end() :]))
        or _MORE_JA_STILL.fullmatch(word)
        or (not re.search(r"\b(?:not|don't|no)\b", word) and _MORE_EN.fullmatch(word))
    )


# カードの説明・おまかせはモデルへ渡す前に判定する
def omakase_reply(text):
    t = fold_text(text).strip("。.!！?？ ")
    return bool(
        re.fullmatch(
            r"(?:いつでも|わからん|わかんない|未定|わからない|分からない|どれでもいい|なんでもいい|どっちでもいい|どれでも|なんでも|何でも|任せる|任せます|お任せ|おまかせ|おすすめで|決めて|特にない)(?:で|に|お願い|お願いします|お願いしたい|ください|します|して|です|いいです)*|(?:(?:start )?whenever|any day|i don't know|not sure|no idea|(?:anything|any|whatever|either) is fine|i'm fine with anything|no preference|anything|whatever|you decide|up to you|surprise me|(?:just )?recommend(?: something)?)(?:[,.]? please)?",
            t,
        )
    )


def proceed_reply(text):
    """カード中の、条件を足さずに作成を進める依頼。"""
    return bool(
        re.fullmatch(
            r"(?:じゃあそれで|それで|それでいい|ok|okay|プランを作って|組んでください|それで組んで)(?:ください|お願い(?:します)?)?"
            r"|(?:please )?(?:make (?:a|the) plan|go ahead)(?: please)?",
            fold_text(text).strip("。.!！?？ "),
        )
    )


def pending_clarification(shown, text):
    shown = with_pending_card(shown)
    if not shown or not shown.status.startswith("need_") or not shown.question:
        return None
    t = fold_text(text).strip("。.!！?？ ")
    if re.fullmatch(
        r"どういう意味(?:ですか)?|何が変わる(?:の|んですか)?|(?:なぜ|なんで)(?:聞くの|必要なの|ですか)?|希望|価値|軸|what do you mean|why(?: do you (?:ask|need (?:this|that)))?|what does that change|preferences?",
        t,
    ) or (not t and "?" in fold_text(text)):
        return "explain"
    from app.usecases.planning.run.pending_answers import SITUATIONAL_WORDS

    key = shown.question.key
    # はい/いいえで答える設問（状況の確認・車）だけ肯定を答えとして読む。歩く量は選択式。
    if (
        (key not in SITUATIONAL_WORDS or key == "effort")
        and key != "has_car"
        and shown.question.kind != "edit"
        and re.fullmatch(r"はい|うん|ええ|了解|ok|okay|yes|sure|yeah", t)
    ):
        return "choose"
    return None


def p_fact(text):
    from app.usecases.planning.read.request_kind import FACT_WORDS

    return bool(FACT_WORDS.search(text) or re.search(r"とは|何メートル|何時|料金", text))


# 事実は委任で確定しない。選好・日程は既存の委任先を使う。
# dict.fromkeys だと型が合わない
DELEGATION = {key: "skip" for key in ("party", "party_size", "youngest", "has_car", "origin")}  # noqa: C420
DELEGATION.update(
    {  # noqa: C420
        key: "choose"
        for key in (
            "values",
            "experience",
            "focus",
            "stay",
            "visit_date",
            "start_time",
            "end_time",
            "effort",
            "interest",
            "peak",
            "peak_first",
            "rain",
            "weather_mode",
            "booking",
            "bear",
            "avoid_previous",
            "repeat",
            "walk",
            "lunch",
            "start_past",
        )
    }
)


def omakase_action(shown):
    if not shown or not shown.status.startswith("need_"):
        return None
    q = shown.question
    if q:
        if DELEGATION.get(q.key) == "skip":
            return PlanAction(kind="skip_question", key=q.key)
        options = q.options
        chosen = next((o for o in options if o.action.value == "omakase" or o.action.chip_id == "omakase"), None)
        chosen = chosen or next((o for o in options if o.skip), None)
        if q.key == "stay":
            chosen = next((o for o in options if o.action.chip_id == "stay:full"), None)
        if chosen:
            return chosen.action.model_copy(deep=True)
    if shown.status == "need_date" and shown.date_chips:
        return PlanAction(kind="set_condition", key="visit_date", value=shown.date_chips[0].date.isoformat())
    if shown.status == "need_time" and shown.time_chips:
        return PlanAction(kind="chip", chip_id=shown.time_chips[0].id)
    return q.options[0].action.model_copy(deep=True) if q and q.options else None


def clarification_payload(shown, text, lang, *, kind=None):
    kind = kind or pending_clarification(shown, text)
    if not kind:
        return None
    payload = with_pending_card(shown).model_copy(deep=True)
    q = payload.question
    help_key = (
        q.key
        if kind == "explain" and "intake.help." + q.key in MESSAGES
        else "default"
        if kind == "explain"
        else "choose"
    )
    lead = t("intake.help." + help_key, lang)
    # 聞き直しの返事は1文。おまかせがあるカードは「決めにくければ「おまかせ」で進めます。」だけ
    if kind == "choose" and any(
        o.skip or o.action.value == "omakase" or o.action.chip_id == "omakase" for o in q.options
    ):
        lead = t("intake.help.omakase", lang)
    # 元の受け止めは繰り返さず、問いと選択肢を保つ。
    body = q.text[len(q.lead) :] if q.lead and q.text.startswith(q.lead) else q.text
    # lead の無い日付・時刻のカード（notes 由来）は前の受け止め（「おまかせで組みますね。」）を含むので、最後の問いの文だけ残す
    sentences = re.findall(r"[^。？?.!！]+[。？?.!！]?", body.strip())
    if len(sentences) > 1:
        body = sentences[-1].strip()
    q.lead = lead + (" " if lang == "en" else "")
    q.text = q.lead + body
    return payload


def with_pending_card(shown):
    """旧snapshotの時刻・日付チップも同じカードとして説明する。"""
    if not shown or shown.question or shown.status not in ("need_date", "need_time"):
        return shown
    payload = shown.model_copy(deep=True)
    dated = shown.status == "need_date"
    key = "visit_date" if dated else "start_time"
    chips = shown.date_chips if dated else shown.time_chips
    payload.question = Question(
        key=key,
        text="".join(shown.notes),
        options=[
            QuestionOption(
                label=c.label,
                action=PlanAction(kind="set_condition", key=key, value=c.date.isoformat())
                if dated
                else PlanAction(kind="chip", chip_id=c.id),
            )
            for c in chips
        ],
    )
    return payload
