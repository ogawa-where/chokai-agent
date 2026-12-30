"""滞在の長さの聞き取りと、その答えの解釈・適用。"""

import re
import unicodedata
from dataclasses import dataclass

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.planning.apply.preferences import ActionError, push_history
from app.usecases.planning.core.dates import clock_label
from app.usecases.planning.core.plan_context import DAY_START, PlanContext


@dataclass(frozen=True)
class StayParse:
    chip_id: str
    start: int | None = None
    end: int | None = None


# 滞在の答えの添え物（「10時くらいからで大丈夫です」「一日のんびり過ごしたいです」）。決まった形の外側だけを外す
_STAY_WORDS = re.compile(r"くらい|ぐらい|ごろ|頃|ほど|あたり|だいたい|約|のんびり|ゆっくり|過ごしたい|過ごす|いたい")
_STAY_TAIL = re.compile(
    r"(?:(?<!ま)で|に|を|は|が|も)?(?:お願い(?:します|いたします)?|大丈夫(?:です)?|いい(?:です)?|ok|です|ます|にします|にしたい(?:です)?|したい(?:です)?)$|(?<!ま)で$"
)
_STAY_EN_HEAD = re.compile(
    r"^(?:i(?:'d| would) like (?:to )?(?:go |have |stay )?|let's (?:go )?|how about |maybe |around |about |roughly )"
)
_STAY_EN_TAIL = re.compile(r"(?: (?:is|would be) (?:fine|good|ok|okay|great)|,? ?(?:please|thanks|thank you))$")


def _stay_clauses(text: str, lang: str) -> list[str]:
    """答えの文を句に分け、各句から添え物を外す。"""
    out = []
    for clause in re.split(r"[、,。.!！?？]", text):
        clause = clause.strip()
        if lang == "en" or clause.isascii():
            for _ in range(3):
                clause = _STAY_EN_TAIL.sub("", _STAY_EN_HEAD.sub("", clause)).strip()
        else:
            clause = _STAY_WORDS.sub("", clause)
            for _ in range(3):
                clause = _STAY_TAIL.sub("", clause).strip()
        if clause:
            out.append(clause)
    return out


def parse_stay(text: str, lang: str = "ja", today: bool = False) -> StayParse | None:
    """滞在の答えを読む。全体が決まった形ならそれ、でなければ句ごとに当て、結果が 1 種類のときだけ採る。"""
    folded = unicodedata.normalize("NFKC", text).strip().lower()
    found = _parse_stay_strict(folded, lang, today)
    if found is not None:
        return found
    parsed = {
        (x.chip_id, x.start, x.end)
        for c in _stay_clauses(folded, lang)
        if (x := _parse_stay_strict(c, lang, today)) is not None
    }
    return StayParse(*next(iter(parsed))) if len(parsed) == 1 else None


def _parse_stay_strict(text: str, lang: str = "ja", today: bool = False) -> StayParse | None:
    text = text.strip().rstrip("。.!")
    text = re.sub(r"(?:でお願いします|お願いします|くらい|ぐらい|ほど|です|please)$", "", text).strip()
    start = None
    m = re.match(r"^(\d{1,2})時(?:(\d{1,2})分)?から", text)
    if m:
        h, minute = int(m[1]), int(m[2] or 0)
        if h > 23 or minute > 59:
            return None
        start, text = h * 60 + minute, text[m.end() :]
    # 今日の「夕方まで」は17時。ほかの日だけ開始時刻のチップにする
    if not today:
        english = re.fullmatch(r"from (9|1[0-5])(?: (am|pm))?", text)
        if english and start is None:
            hour = int(english[1])
            if (english[2] == "am" and hour >= 12) or (english[2] == "pm" and hour < 12):
                return None
            return StayParse(f"stay:from{hour * 60}")
        if start is not None and 540 <= start <= 900 and start % 60 == 0 and text in ("", "日の入りまで", "夕方まで"):
            return StayParse(f"stay:from{start}")
    aliases = {
        "半日": "240",
        "half a day": "240",
        "午前だけ": "am",
        "午前中": "am",
        "morning only": "am",
        "午後だけ": "pm",
        "午後から": "pm",
        "afternoon": "pm",
        "afternoon only": "pm",
        "日の入りまで": "full",
        "until sunset": "full",
        "一日": "full",
        "1日中": "full",
        "一日中": "full",
        "いちにち": "full",
        "終日": "full",
        "丸一日": "full",
        "まる一日": "full",
        "all day": "full",
        "the whole day": "full",
        "whole day": "full",
        "full day": "full",
        "the full day": "full",
        "a full day": "full",
        "the entire day": "full",
        "all day long": "full",
        "夕方まで": "evening",
        "until evening": "evening",
    }
    choice = aliases.get(text)
    if choice == "evening":
        return StayParse("stay:full", start, 1020)
    if not choice:
        m = re.fullmatch(r"(\d+(?:\.5)?)\s*(?:時間|hours?|hrs?)(半)?", text)
        if not m:
            return None
        minutes = int(float(m[1]) * 60) + (30 if m[2] else 0)
        if not 0 < minutes <= 1440:
            return None
        choice = str(minutes)
    return StayParse("stay:" + choice, start, start + int(choice) if start is not None and choice.isdigit() else None)


def _kept_start(st, ctx):
    """すでに言われた開始時刻。滞在の長さの答えはここから数える。"""
    c = st.conditions.start_time
    if c.status != "confirmed" or c.value is None:
        return None
    return max(c.value, ctx.earliest or 0)


def stay_question(st, ctx, lang="ja"):
    today = ctx.day == ctx.now.date()
    plain = "How long would you like to stay?" if lang == "en" else "どのくらい過ごしますか？"
    if today and _kept_start(st, ctx) is None:
        text = (
            f"I'll plan it starting now (around {clock_label(ctx.earliest or DAY_START, lang)}). How long would you like to stay?"
            if lang == "en"
            else f"今から（{clock_label(ctx.earliest or DAY_START, lang)}ごろ）出発で組みます。どのくらい過ごしますか？"
        )
    else:
        # 開始時刻が決まっているときに「今から」と言わない
        text = plain
    options = (
        [
            ("180", "2〜3時間", "2–3 hours"),
            ("240", "半日（4時間ほど）", "Half a day (about 4 hours)"),
            ("full", "日の入りまで", "Until sunset"),
        ]
        if today
        else [
            ("full", "一日（9時〜日の入り）", "All day (9 am to sunset)"),
            ("from600", "10時から（日の入りまで）", "From 10 am (to sunset)"),
            ("am", "午前だけ（9時〜13時）", "Morning only (9 am to 1 pm)"),
            ("pm", "午後だけ（13時〜日の入り）", "Afternoon only (1 pm to sunset)"),
        ]
    )
    options.append(("custom", "時間で決める", "Choose times"))
    return Question(
        key="stay",
        text=text,
        options=[
            QuestionOption(
                label=en if lang == "en" else ja,
                answer=en if lang == "en" else ja,
                action=PlanAction(kind="chip", chip_id="stay:" + v),
            )
            for v, ja, en in options
        ],
    )


def apply_stay(st, choice, now, data, weather, lang, parsed=None):
    from_start = int(choice[4:]) if re.fullmatch(r"from[0-9]+", choice) else None
    if from_start is not None and not 540 <= from_start <= 900:
        from_start = None
    if (
        from_start is None
        and choice not in ("custom", "full", "am", "pm")
        and not (choice.isdigit() and 0 < int(choice) <= 1440)
    ):
        raise ActionError("Invalid stay length" if lang == "en" else "滞在時間が読み取れません")
    if choice == "custom":
        st.asked = list(dict.fromkeys([*st.asked, "stay_custom"]))
        st.prompted_time = False
        push_history(st, "stay", "custom", None, None)
        return ""
    ctx = PlanContext.build(data, st, now, weather)
    start = (ctx.earliest or DAY_START) if ctx.day == now.date() else (780 if choice == "pm" else DAY_START)
    kept = _kept_start(st, ctx)
    if kept is not None:
        start = max(kept, 780) if choice == "pm" else kept
    if from_start is not None:
        start = from_start
    if parsed and parsed.start is not None:
        start = parsed.start
    end = None
    if choice.isdigit():
        end = start + int(choice)
    elif choice == "am":
        end = 780
    if parsed and parsed.end is not None:
        end = parsed.end
    capped = end is not None and end > ctx.day_end
    if end is not None:
        end = min(end, ctx.day_end)
    for key, value in [("start_time", start), ("end_time", end)]:
        cond = getattr(st.conditions, key)
        cond.value, cond.status = value, "confirmed"
    st.asked = list(dict.fromkeys([*st.asked, "start_time", "stay"]))
    st.prompted_time = True
    push_history(st, "stay", "text" if parsed and from_start is None else choice, "capped" if capped else None, None)
    if capped:
        return (
            f"I've kept it until sunset ({clock_label(ctx.day_end, lang)})."
            if lang == "en"
            else f"日の入り（{clock_label(ctx.day_end, lang)}）までにしました。"
        )
    if from_start is not None:
        if lang == "en":
            hour, minute = divmod(start, 60)
            time = f"{hour if hour <= 12 else hour - 12}" + (f":{minute:02d}" if minute else "")
            return f"From {time} {'am' if hour < 12 else 'pm'}, then."
        return f"{clock_label(start, lang)}からですね。"
    if choice.isdigit():
        hours = int(choice) / 60
        duration = f"{hours:g} hours" if lang == "en" else f"{hours:g}時間"
        return (
            f"From {clock_label(start, lang)} for {duration}."
            if lang == "en"
            else f"{clock_label(start, lang)}から{duration}ですね。"
        )
    if choice == "full" and ctx.day == now.date():
        return "Until sunset, then." if lang == "en" else "日の入りまでですね。"
    labels = {
        "full": ("一日ですね。", "All day, then."),
        "am": ("午前だけですね。", "Morning only, then."),
        "pm": ("午後だけですね。", "Afternoon only, then."),
    }
    return labels[choice][lang == "en"]
