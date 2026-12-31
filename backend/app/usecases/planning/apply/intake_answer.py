"""聞き取りの自由な答え（LLM なし）を読んで状態へ当てる。読めない句・事実の問いは呼び出し側がエージェントへ回す。"""

import re
import unicodedata
from datetime import datetime

from app.schemas.plan import Effort, PlanAction, PlanPayload, PlanState
from app.usecases.dialogue.plan_day_routing import clarification_payload, question, with_pending_card
from app.usecases.i18n import t
from app.usecases.planning.apply.condition_phrases import earlier_end, phrase_matches
from app.usecases.planning.apply.preferences import apply_action
from app.usecases.planning.apply.preferences import observe as interest_observe
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.origin import resolve_place, stated_origin
from app.usecases.planning.core.plan_context import active
from app.usecases.planning.core.turn_args import EffortArg, PlanDayArgs, Replan
from app.usecases.planning.read.condition_mentions import car_mention, safety_mentions
from app.usecases.planning.read.date_proposals import resolve_date
from app.usecases.planning.read.matching import note_said
from app.usecases.planning.read.preference_mentions import INTEREST_WORDS, drop_negated, en_word, mask_place_names

TOPICS = r"紅葉|滝|海|温泉|景色|写真|夕日|山|登山|登りたい|のぼりたい|歩きたい|のんびり|動物|子どもが楽しめる|autumn leaves|foliage|waterfalls?|sea|ocean|hot springs?|scenery|photos?|photography|sunset|mountains?|walking|relax|animals?|kids like|nature|quiet places|自然|静かな場所"


def interest_text(text):
    """退けた側（「山じゃなくて海」の山、「温泉は入りたくない」）を除いた、希望の語を拾う文。"""
    return drop_negated(text)


def topic(text):
    # 地名（鳥海山・鳥海ブルーライン）の中の字は関心の語にしない（「鳥海山のぼりたい」を「海」と読まない）
    return None if question(text) else re.search(TOPICS, mask_place_names(interest_text(text)), re.I)


def has_interest_words(text):
    masked = mask_place_names(interest_text(text))
    return bool(
        topic(text) or any(re.search(ja + "|" + en_word(en), masked, re.I) for ja, en in INTEREST_WORDS.values())
    )


def correction(text):
    """言い直しは関心を置き換える。付け足し（also/も）は置き換えない。"""
    return bool(
        re.search(r"いや|やっぱ|じゃなくて|\b(?:actually|instead)\b", text, re.I)
        and topic(text)
        and not re.search(r"温泉なし|no hot springs?", text, re.I)
        and not re.search(r"も(?:ちょっと)?(?:入れ|見|行)|\b(?:also|too|add)\b", text, re.I)
    )


def observe(state, text):
    """言われた関心を state に当て、目的の問いに答えたことにする（値は作らない）。"""
    if active(state) and "日帰り" not in text and topic(mask_place_names(text)) and "values" not in state.asked:
        state.asked.append("values")
    if active(state) and topic(text):
        masked = mask_place_names(interest_text(text))
        if re.search(r"自然|nature", text, re.I):
            for tag in ("wetland_forest", "water"):
                interest_observe(state, tag, 1, 1, status="inferred")
                state.interests[tag].evidence = "nature" if re.search("nature", text, re.I) else "自然"
        for tag, patterns in INTEREST_WORDS.items():
            if any(re.search(pattern, masked, re.I) for pattern in patterns):
                interest_observe(state, tag, 1, 1, status="inferred")
                state.interests[tag].evidence = topic(text)[0]
        note_said(state, text)


# プランの前の希望の言い方（雨・子ども向け・お昼）。条件として受け止め、組むときに使う
RAIN_REMARK = r"雨(?:っぽい|になりそう|が降りそう|降りそう|の予報|予報|模様|みたい|かも|でも|なら|の日|だと)|\b(?:rain(?:y| is (?:forecast|likely))|if it rains|even in (?:the )?rain)\b"
KIDS_REMARK = r"子(?:ども|供)が(?:飽きない|楽しめる|喜ぶ|遊べる|食べられる)|\bkids? (?:like|can eat|won'?t get bored)\b"
LUNCH_REMARK = r"お?昼(?:ご飯|ごはん)?は.*(?:食べられる|食べやす|とこ|ところ)"


def remarks(text):
    """この発話の希望の語（rain・kids・lunch）を返す。地名・体験名は見ない。"""
    t = unicodedata.normalize("NFKC", text).lower()
    found = []
    if re.search(RAIN_REMARK, t):
        found.append("rain")
    if re.search(KIDS_REMARK, t):
        found.append("kids")
    if re.search(LUNCH_REMARK, t) and re.search(r"子(?:ども|供)|kids?|children", t):
        found.append("lunch")
    return found


def remark_ack(text, lang):
    """言ったことをそのまま受ける一文（「雨でも子どもが楽しめるところ、ですね。」）。無ければ空。"""
    found = remarks(text)
    if not found:
        return ""
    t = unicodedata.normalize("NFKC", text).lower()
    en = lang == "en"
    if "lunch" in found:
        return "Lunch somewhere kids can eat — got it. " if en else "お昼は子どもが食べられるところ、ですね。"
    if "rain" in found and "kids" in found:
        return (
            "Somewhere kids will enjoy even in the rain — got it. " if en else "雨でも子どもが楽しめるところ、ですね。"
        )
    if "kids" in found:
        return "Somewhere kids will enjoy — got it. " if en else "子どもが楽しめるところ、ですね。"
    if re.search(r"雨でも|雨なら|even in (?:the )?rain|if it rains", t):
        return "Something that works even in the rain — got it. " if en else "雨でも楽しめるところ、ですね。"
    return "Rain is looking likely — got it. " if en else "雨っぽいんですね。"


def fully_read(text, today, data, lang):
    """発話の全体が既知の条件・希望の語だけでできているか（読み残しがあれば False）。"""
    if question(text) or len(text) > 120 or re.fullmatch(r"\s*\d+\s*", text):
        return False
    t = unicodedata.normalize("NFKC", text).lower()
    matches = phrase_matches(t)
    if not (
        matches
        or topic(t)
        or stated_origin(text, data, lang)
        or car_mention(t)
        or safety_mentions(t)
        or remarks(t)
        or resolve_date(None, t, today)
        or parse_time_text(t, sun_times(today))
        or re.search(
            r"人|にん|ふたり|二人|さい|歳|小[1-6]|\b(?:people|adults?|kids?|children|of us|easy|normal|active)\b", t
        )
    ):
        return False
    # 句ごとに、読めた部分を順に削る。何か残れば読み残しとして False
    for part in re.split(r"[、。,;！!]", t):
        part = part.strip()
        if not part:
            continue
        if resolve_place(part, data, lang) or stated_origin(part, data, lang):
            continue
        if resolve_date(None, part, today):
            # 日付の読み取りは文中の日付を拾うので、日付の語を削って残りも調べる
            part = re.sub(
                r"(?:来週の?|今週の?)?[月火水木金土日]曜(?:日)?|明後日|あさって|明日|あした|あす|今日|きょう|tomorrow|today|(?:next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|\d{4}-\d{2}-\d{2}|\d{1,2}月\d{1,2}日",
                "",
                part,
            )
        part = re.sub(r"早朝|朝早く|朝イチ|朝いち|朝一|朝から|午前中から|午前から|午後から", "", mask_place_names(part))
        # reverse=True だと同位置の並びが変わるため reversed のまま
        for m, _, _ in reversed(sorted(phrase_matches(part), key=lambda x: x[0].start())):  # noqa: C413
            part = part[: m.start()] + part[m.end() :]
        part = re.sub(TOPICS, "", part, flags=re.I)
        part = re.sub(r"いや|やっぱり?|じゃなくて|のほう|がいいかも|\b(?:instead|places)\b", "", part, flags=re.I)
        part = re.sub(r"\d{1,2}(?::\d{2}|時(?:半|\d+分)?|さい|歳|才|人|にん)|小[1-6]|\d+", "", part)
        part = re.sub(RAIN_REMARK + "|" + KIDS_REMARK, "", part, flags=re.I)
        part = re.sub(
            r"にしたい|したい|飽きない|食べられる|ところ|とこ|場所|んだけど|だけど|けど|ですが|それと|あと|子ども|子供|大人|上が|下が|父が|母が|私の|ともだち|友だち|友達|一人|ひとり|ふたり|二人|車なし|くるま(?:なし|あり)?|クルマ(?:なし|あり)?|車あり|車|レンタカー|体力|らく|普通|ふつう|しっかり|昼過ぎ|昼すぎ|ひる|昼|未定|わからない|わかんない|たぶん|くらい|ぐらい|ごろ|頃|には|までに|まで|から|帰りたい|帰る|戻る|着けば|着きそう|着く|になりそう|スタート|です|ます|とか|で|も|と|を|が|は|に|の|たい|撮りたい|とりたい|見たい|入れたい|歩け|楽しめる|いい|ね|よ|お",
            "",
            part,
        )
        part = re.sub(
            r"\b(?:adults?|kids?|children|people|of us|actually|make|end|finish|are|and|we|i|have|a|car|yes|no|with|my|by|from|start|at|around|until|to|back|arrive|noon|am|pm|easy|normal|active|want|see|take|add|include|it|the|please|looks?|looking|rainy|rain|likely|might|forecast|is|but|though)\b",
            "",
            part,
        )
        if part.strip(" .:—-"):
            return False
    return True


def no_plan_change(text, today, data, lang):
    """プランを組み直さずに受け止められる発話か。"""
    if question(text):
        return False
    return fully_read(text, today, data, lang) or bool(
        re.fullmatch(
            r"(?:もっと)?(?:がっつり|しっかり)歩きたい|(?:昼は|お昼は)?(?:弁当|お弁当)(?:持ってく|持っていく)|帰りに温泉(?:よりたい|寄りたい)|(?:やっぱ)?温泉なしで"
            r"|(?:I (?:will |want to )?)?(?:bring|take|pack) (?:a |my )?(?:packed )?lunch|(?:I want )?more hiking|(?:add )?(?:a )?hot spring(?: on the way back)?|(?:actually,? )?no hot springs?",
            text.strip(),
            re.I,
        )
    )


def _edit_clarification(turn, shown, text: str) -> PlanPayload | None:
    """プランができる前の直しの頼みに、「できてから直せます」を添えた聞き返しを組む。"""
    payload = clarification_payload(shown, text, turn.lang, kind="choose")
    ack = "You can change that once the plan is ready. " if turn.lang == "en" else "プランができてから直せます。"
    body = payload.question.text.removeprefix(payload.question.lead)
    payload.question.lead, payload.question.text = ack, ack + body
    turn.payloads.append(payload)
    return payload


def _remember_remarks(state: PlanState, text: str) -> None:
    """プランの前の雨・子ども向け・お昼の希望を条件として覚える。"""
    rem = remarks(text)
    if rem:
        # プランの前の雨・子ども向け・お昼の希望は条件として覚え、組むときに使う
        if "rain" in rem and "rain_concern" not in state.asked:
            state.asked.append("rain_concern")
        if (
            "rain" in rem
            and ("kids" in rem or "lunch" in rem)
            and re.search(r"雨でも|雨なら|even in (?:the )?rain|if it rains", text, re.I)
        ):
            state.weather_mode = "rain"
        if "lunch" in rem:
            state.learned["lunch_children"] = True


def _pending_ack(turn, text: str, end: int | None, auto: bool, unknown_time: bool, lunch: bool) -> str:
    """読めた答え（帰る時刻・おまかせ・到着未定・お昼）の受け止めの文を組む。"""
    ack = (
        (
            f"I'll aim to finish by {end // 60}:{end % 60:02d}. "
            if turn.lang == "en"
            else (f"{end // 60}時" + (f"{end % 60}分" if end % 60 else "") + "までに帰れるようにしますね。")
        )
        if end is not None
        else ""
    )
    if auto:
        ack = "I'll choose how to spend the day. " if turn.lang == "en" else "過ごし方はおまかせで進めますね。"
    if unknown_time:
        ack += (
            "I'll leave the arrival time undecided for now. " if turn.lang == "en" else "到着時刻は未定で進めますね。"
        )
    if lunch:
        ack += (
            "Lunch suitable for children — got it. "
            if turn.lang == "en"
            else "お昼は持っていく、ですね。"
            if "持" in text
            else "お昼は不要ですね。"
        )
    return ack


def _prepend_ack(payload: PlanPayload, ack: str, lang: str) -> None:
    """受け止めの文を、問い（なければ注記）の先頭に付ける。"""
    if ack and payload.question:
        for stale in {t("intake.help.omakase", lang), t("intake.help.choose", lang)}:
            payload.question.lead = payload.question.lead.replace(stale, "")
            payload.question.text = payload.question.text.replace(stale, "", 1)
    if ack:
        if payload.question:
            payload.question.text = ack + payload.question.text
            payload.question.lead = ack + payload.question.lead
        else:
            payload.notes.insert(0, ack.strip())


async def read_pending(turn, settings, replan: Replan):
    """問いの待ちへの自由な答えを読んで状態へ当て、組み直した（または問いを保った）応答を返す。読めなければ None。"""
    from app.catalog.activity_store import get_planning_data

    shown = turn.plan_payload
    if not shown or not shown.status.startswith("need_") or not active(shown.plan_state):
        return None
    now = turn.now or datetime.now(JST)
    data = get_planning_data(settings)
    text = turn.user_text
    unknown_time = bool(
        re.search(
            r"(?:(?:時|着く|時間).*(?:わからない|わかんない|未定)|(?:arrival|time).*(?:unknown|not sure)|don.t know.*(?:arrive|time))",
            text,
            re.I,
        )
    )
    lunch = bool(
        re.fullmatch(r"(?:お昼いらない|昼は弁当持ってく|お昼は持っていく|ok and lunch somewhere kids like)", text, re.I)
    )
    end = earlier_end(text, turn.current_state().conditions.end_time.value)
    readable = end is not None or fully_read(text, now.date(), data, turn.lang)
    edit = bool(re.search(r"戻して|ちがう|swap .*shorter|finish earlier", text, re.I))
    if not (readable or unknown_time or lunch):
        if edit:
            return _edit_clarification(turn, shown, text)
        return None
    before = turn.current_state()
    state = before.model_copy(deep=True)
    auto = False
    if end is not None:
        state = apply_action(
            state,
            PlanAction(kind="set_condition", key="end_time", value=end),
            today=now.date(),
            data=data,
            current_area=None,
            current_slots={},
            lang=turn.lang,
        ).state
    if shown.question and shown.question.key == "values" and not topic(text):
        if "values_pass:1" in state.asked:
            state.asked.append("values")
            state.asked.append("values_auto")
            auto = True
        else:
            state.asked.append("values_pass:1")
    if unknown_time:
        state.prompted_time = True
        state.asked = list(dict.fromkeys([*state.asked, "start_time", "stay"]))
    if lunch:
        state.day.lunch_packed = turn.lang != "en"
        if turn.lang == "en":
            state.learned["lunch_children"] = True
    _remember_remarks(state, text)
    turn.plan_state = state
    # current_state は渡した payload を優先するので、更新した state をそこへ載せる
    saved = turn.plan_payload
    turn.plan_payload = shown.model_copy(update={"plan_state": state})
    turn.intake_reading = True
    try:
        args = PlanDayArgs()
        effort = re.fullmatch(r"(easy|normal|active)(?: walking)?(?:,? please)?[.!]*", text.strip(), re.I)
        if effort:
            efforts: dict[str, Effort] = {"active": "hard", "normal": "normal", "easy": "easy"}
            args.effort = EffortArg(value=efforts[effort[1].lower()], evidence=text)
        if end is not None:
            # 条件だけ更新し、まだ答えていない問いを保つ
            payload = with_pending_card(shown).model_copy(deep=True)
            payload.plan_state = state
            if payload.question:
                payload.question.text = payload.question.text.removeprefix(payload.question.lead)
                payload.question.lead = ""
            turn.payloads.append(payload)
        else:
            payload = await replan(args, turn, settings)
    finally:
        turn.intake_reading = False
        turn.plan_payload = saved
    ack = _pending_ack(turn, text, end, auto, unknown_time, lunch)
    _prepend_ack(payload, ack, turn.lang)
    return payload
