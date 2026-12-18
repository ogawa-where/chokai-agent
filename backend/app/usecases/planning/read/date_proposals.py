"""日付・時刻の提案の判定と、日付の聞き返しに期間のチップを出す処理。
"""
from __future__ import annotations

import re
from datetime import date as Date
from datetime import datetime, timedelta

from app.schemas.plan import DateChip, PlanPayload
from app.usecases.i18n import t as tr
from app.usecases.planning.core.dates import (
    JST,
    Period,
    SunTimes,
    ambiguous_date_choices,
    find_date_phrases,
    find_period,
    parse_date_text,
    parse_time_text,
    period_chip_candidates,
)
from app.usecases.planning.read.matching import strip_punct_lower
from app.usecases.planning.read.request_kind import is_question
from app.usecases.text import nfkc


def turn_anchor(turn) -> Date:
    """月を言わない日付（「21日にして」）の月を決める、今の日付：表示中のプランの日、無ければ決まっている訪問日、
    日付が1つも決まっていなければ今日（今月のその日）。"""
    shown = turn.latest or turn.plan_payload
    if shown is not None and shown.status == 'ok' and shown.date is not None:
        return shown.date
    return turn.current_state().conditions.visit_date.value or (turn.now or datetime.now(JST)).date()


def resolve_date(date_text: str | None, user_text: str, today: Date, anchor: Date | None = None) -> Date | None:
    """日付の語句を解く（LLM に計算させない：§6.5）。

    date_text は、解いた日付が発話の中の日付の語句（長い語句から取り出したもの）のどれかと同じ
    ときだけ採る。「今度の土曜日」と「今度の土曜」のような書き換えは通り、「1月の第3土曜」の中の
    「土曜」（→今度の土曜）や LLM が計算した日付は通らない。発話に「1月中旬」のような解けない
    語句があれば、別の日付に読み替えず None（日付を聞く）。
    """
    phrases = find_date_phrases(user_text, today, anchor)
    if ambiguous_date_choices(user_text, today, anchor):
        return None
    if date_text:
        d = parse_date_text(date_text, today, anchor)
        if d is not None and d in {x for _, x in phrases if x is not None}:
            return d
    return parse_date_text(user_text, today, anchor)


# 日付の提案（「明日はどう？」「明日にできますか」「明日にして」）。質問の形でも日付の変更として組み直す
# 英語（設計書 2026-10-18 §4.4）は大文字小文字を問わず語の境界で当てる。"Is tomorrow sunny?" は提案ではない
_DATE_PROPOSAL = re.compile(
    r"どう|変更|に(?:する|して|しよ|した|変え|かえ|でき|ずら)|で(?:お願い|いい|いけ|組)|でも(?:いい|いけ|大丈夫)|がいい"
    r"|(?i:\b(?:how\s+about|what\s+about|can\s+we\s+change|can\s+we\s+do|change\s+(?:it\s+|the\s+(?:date|day)\s+)?to|let['’]?s\s+make\s+it"
    r"|let['’]?s\s+do|instead|switch\s+to|move\s+(?:it\s+)?to|make\s+it)\b)"
)


# 範囲の合図（is … ok / would … work / 'd rather …）は日付の語句がその範囲の中にあるときだけ（§4.4）。
# "Is it OK to bring a dog tomorrow?" "Will it rain rather than snow tomorrow?" は提案ではない
_DATE_SPAN_PROPOSAL_EN = (
    r"\bis\s+{p}\s+(?:ok|okay)\b|\bwould\s+{p}\s+work\b"
    r"|(?:['’]d|\bwould)\s+rather\s+(?!not\b|than\b)(?:[a-z]+\s+){{0,2}}?{p}\b"
)


# 日付の語句だけの問い（「日曜日は？」「明日なら？」）も日付の提案
_BARE_DATE_TAIL = re.compile(r"日?(?:は|なら|では|だと|だったら)?")  # 「日曜」の後ろの「日」も許す


# 英語の日付の語句だけの発話（"Sunday?" "Sunday then" "Tomorrow instead?" "Saturday, please"。§4.4）
_BARE_DATE_TAIL_EN = re.compile(r"[\s,]*(?:(?:then|instead|please|ok|okay)[\s,]*)?[?.!]*\s*")


_TIME_PROPOSAL_FILLER = re.compile(
    r"\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|o'clock|時(?:半|\d{1,2}分)?|:\d{2})?"
    r"|午前|午後|朝(?:イチ|一|から)?|お?昼(?:過ぎ|から)?|夕方|日没|日の入り|今から|いまから|今日|明日"
    r"|終わり|終了|帰り|帰着|戻り|だけ|のみ|やっぱり|やはり|まま|にして(?:ください|ほしい|欲しい)?|から|まで|に|で|出発|スタート|頃|ごろ|くらい|ぐらい|お願いします|お願い|します|したい|です|ます|ね|よ|の"
    r"|\b(?:from|at|to|until|till|by|start(?:ing)?|leave|leaving|depart(?:ing)?|onwards?|then|ok|okay|please|let's|lets"
    r"|we|i|will|would|like|want|go|set|off|in|the|end|finish|return|back|only|just|make|it|morning|afternoon|evening|noon|midday|sunset|dusk|now|today|tomorrow)\b"
    r"|[\s、。,.!！?？〜~\-–]"
)


def looks_like_time_proposal(user_text: str, sun: SunTimes) -> bool:
    """発話が出発・終了の時刻の提案か（「14時から」「午後2時に出発」「from 2 pm」）。

    表示中のプランがあるときは時刻を LLM の start_text からだけ読むが、LLM が入れない回があり
    「from 2 pm」が無視された（対話試験 2026-10-21）。質問でなく、時刻が解け、時刻と決まり文句を除いた
    残りがほぼ無い発話だけを提案と見る（「14時のバスは何時ですか？」「14時に着く電車で行きたい」は違う）。
    """
    t = nfkc(user_text)
    if not t or is_question(t) or parse_time_text(t, sun) is None:
        return False
    rest = _TIME_PROPOSAL_FILLER.sub("", t.lower())
    return len(rest.strip()) <= 2


def proposes_date(user_text: str, today: Date, anchor: Date | None = None) -> bool:
    """発話が日付の提案か（「明日はどう？」「明日に変更できますか？」「日曜日は？」）。事実の問いは False。

    英語（設計書 2026-10-18 §4.4）は日付の語句があり、提案の合図（"How about tomorrow?"）があるか、
    日付の語句だけの発話（"Sunday?"）のとき。英語は語の境界（空白）が要るので strip_punct_lower 前の文に当てる。
    """
    t = strip_punct_lower(user_text)
    if _DATE_PROPOSAL.search(t):
        return True
    phrases = find_date_phrases(user_text, today, anchor)
    rest = t
    for phrase, _ in phrases:
        rest = rest.replace(strip_punct_lower(phrase), "", 1)
    if bool(t) and rest != t and _BARE_DATE_TAIL.fullmatch(rest) is not None:
        return True
    raw = nfkc(user_text).lower()  # 英語の語句は小文字で返る
    if not phrases or not raw.strip():
        return False
    if _DATE_PROPOSAL.search(raw):
        return True
    for phrase, _ in phrases:
        if re.search(_DATE_SPAN_PROPOSAL_EN.format(p=re.escape(phrase)), raw):
            return True
    rest_raw = raw
    for phrase, _ in phrases:
        rest_raw = rest_raw.replace(phrase, "", 1)
    return rest_raw != raw and _BARE_DATE_TAIL_EN.fullmatch(rest_raw) is not None


ASK_DATE_NOTE = tr("note.need_date")


ASK_DATE_NOTES = {tr("note.need_date", x) for x in ("ja", "en")}


ASK_TIME_NOTES = {tr("note.ask_time", x) for x in ("ja", "en")}


def apply_period_chips(payload: PlanPayload, user_text: str, date_text: str | None, today: Date,
                       lang: str = "ja") -> None:
    """日付が要るとき、発話に「1月中旬」「来月」「年末」のような期間があれば、その期間の候補日を
    日付のチップにする（既定の「明日・今度の土曜…」の代わり）。期間が無ければ何もしない。"""
    if payload.plan_state.pending_date_choices:
        return
    period = find_period(user_text, today) or find_period(date_text, today)
    if period is None:
        return
    # 既定のチップに今日が無い＝今日の行程の時間は過ぎた（engine と同じ判断を、結果から読む）
    from_tomorrow = payload.status == "day_over" or all(c.date != today for c in payload.date_chips)
    chips = period_date_chips(period, today, from_tomorrow=from_tomorrow, lang=lang)
    if not chips:
        return
    payload.date_chips = chips
    if len(payload.notes) == 1 and payload.notes[0] in ASK_DATE_NOTES:
        # 例の日付は期間の中の候補から（「25日」が期間の外にならないように。実機 2026-10-21）
        first = chips[0].date
        example = f"{first.day}日" if lang == "ja" else f"{first.month}/{first.day}"
        payload.notes = [tr("note.period", lang, label=period.label, example=example)]


def carry_period(prev: PlanPayload, payload: PlanPayload, lang: str = "ja") -> None:
    """体験を選ぶ段（need_experience）の前に言われた期間（「来月上旬」）を、選んだあとの日付の聞き返しに引き継ぐ（計画30）。"""
    if prev.status not in ("need_experience", "need_question") or not prev.notes or payload.status != "need_date" or not payload.notes:
        return
    generic = tr("note.need_date", lang)
    head = payload.notes[0].rstrip("。.")  # 聞き取りの文は句点で終わる（計画31）
    if head.endswith(generic):
        payload.date_chips = list(prev.date_chips)
        payload.notes = [head[:-len(generic)] + prev.notes[0], *payload.notes[1:]]


def day_over_is_today(p: PlanPayload) -> bool:
    """day_over が今日の時間切れか（今日でない日は出発が遅すぎる。engine の注記で見分ける。どちらの言語でも）。"""
    return not any(tr("note.day_over_late", lang) in p.notes for lang in ("ja", "en"))


def period_date_chips(period: Period, today, from_tomorrow: bool = False, lang: str = "ja") -> list[DateChip]:
    """幅のある日付の語句（「1月中旬」）の期間の候補日（土日・祝日を先に4つまで）。"""
    first = today + timedelta(days=1) if from_tomorrow else today
    return [DateChip(id=f"date:{d.isoformat()}", label=lab, date=d)
            for lab, d in period_chip_candidates(period, first, lang)]
