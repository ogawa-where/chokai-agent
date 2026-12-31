"""プランを変えずに、確認・聞き返し・「そのままにする」だけを返す直しの返事。
質問の形の「外す」（「温泉はいらないかな？」）は、LLM の自由文に任せず決まった文で確認する。"""

from __future__ import annotations

import copy
import re
import unicodedata
from datetime import datetime

from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
from app.schemas.weather import WeatherContext
from app.usecases.i18n import t
from app.usecases.planning.core.dates import JST, LUNCH_TIME, date_choice_question, md_label, parse_time_text, sun_times
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities, title
from app.usecases.planning.core.scoring import base_score, weighted
from app.usecases.planning.core.travel import travel_minutes
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.condition_mentions import DAY_TRIP_ONLY
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions, narrow_to_kind, removal_requested
from app.usecases.planning.read.edit_remove import consulting_removal, negated_removal
from app.usecases.planning.read.edit_request import UNAIMED_HINT, ops_from_text
from app.usecases.planning.read.kind_words import said_kind
from app.usecases.planning.read.lunch_place import lunch_place_noun, lunch_spot_ids, other_lunch_place
from app.usecases.planning.read.request_kind import declined
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_state import record_simple_edit
from app.usecases.planning.run.edit_texts import TAG_NAMES, failure_text
from app.usecases.planning.run.plan_edit import run_plan_edit

MAX_OPTIONS = 4
MAX_ASK_OPTIONS = 3  # 「どれを替えますか？」の替え先のボタンの数


def _unchanged(turn: PlanTurn, shown: PlanPayload, note: str, question: Question | None = None) -> PlanPayload:
    """表示中のプランのまま、返す文（と聞き返し）だけを記録して返す。"""
    result = record_simple_edit(turn, shown, shown.model_copy(deep=True), note, False, [], [], [])
    result.question = question
    return result


def _skip_option(lang: str) -> QuestionOption:
    return QuestionOption(
        label="Keep as is" if lang == "en" else "このままで", action=PlanAction(kind="skip_question", key="edit")
    )


def _consulted(text: str, shown: PlanPayload, data, lang: str) -> tuple[list[str], str] | None:
    """文が言っている体験（名前か種類）の、プランに入っているものの ID と、入っていないときに言う語。何も言っていなければ None。"""
    t_ = unicodedata.normalize("NFKC", text).casefold()
    placed = list(activities(shown))
    named = mentions(t_, data)
    if named:
        inside = [a for a in named if a in placed]
        return inside, data.activities[named[0]].name(lang)
    tags = mentioned_tags(t_)
    if not tags:
        return None
    same = [a for a in placed if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)]
    word = said_kind(t_, removal=True) or (" / " if lang == "en" else "・").join(
        TAG_NAMES[x][lang == "en"] for x in tags
    )
    return narrow_to_kind(t_, tags, same, data), word


def removal_confirmation(turn: PlanTurn, data) -> PlanPayload | None:
    """プランの中の体験を外すかどうかが質問・相談の形で出たとき、「◯◯を外しますか？」と確認する（外すボタン付き）。
    プランに無い体験は「◯◯はもう入っていません」。プランは変えない。外す依頼ではない一般の質問は対象にしない。"""
    shown = turn.latest or turn.plan_payload
    if shown is None or shown.status != "ok" or not consulting_removal(turn.user_text):
        return None
    found = _consulted(turn.user_text, shown, data, turn.lang)
    if found is None:
        return None
    ids, word = found
    lang, rows = turn.lang, activities(shown)
    if not ids:
        return _unchanged(turn, shown, t("edit.absent", lang, word=word))
    options = [
        QuestionOption(
            label=t("edit.remove_pick", lang, name=title(rows[a], data, lang)),
            action=PlanAction(kind="edit", value=EditSpec(op="remove", target=a).dumps()),
        )
        for a in ids[:MAX_OPTIONS]
    ]
    if len(ids) == 1:
        return _unchanged(
            turn,
            shown,
            t("edit.confirm_remove", lang, name=title(rows[ids[0]], data, lang)),
            Question(kind="edit", key="edit", text="", free_text=False, options=[*options, _skip_option(lang)]),
        )
    # 複数あるときは「はい」では決まらない（key='wish'）。名前だけの返事は候補を選んだことになる
    return _unchanged(
        turn,
        shown,
        t("edit.which_remove", lang, word=word, n=len(ids)),
        Question(kind="edit", key="wish", text="", free_text=False, options=options),
    )


def date_question(turn: PlanTurn, shown: PlanPayload, choices: list, today=None) -> PlanPayload:
    """表示中のプランがあるときの日付の聞き返し（「来年の12月5日にしますか？」）。問いとして出すだけで、プランも日付も変えない。
    選ぶ・「はい」でその日に組み直し、「このままで」「いいえ」は今のプランのまま。"""
    lang = turn.lang
    options = [
        QuestionOption(
            label=md_label(d, lang), action=PlanAction(kind="set_condition", key="visit_date", value=d.isoformat())
        )
        for d in choices
    ]
    return _unchanged(
        turn,
        shown,
        date_choice_question(choices, lang, today),
        Question(kind="edit", key="visit_date", text="", free_text=False, options=[*options, _skip_option(lang)]),
    )


def period_question(turn: PlanTurn, shown: PlanPayload, label: str, chips: list) -> PlanPayload:
    """表示中のプランがあるときの、幅のある期間（「1月中旬」）の聞き返し。期間の中の候補日を選んでもらう問いとして出すだけで、プランも日付も変えない。"""
    lang = turn.lang
    first = chips[0].date
    example = f"{first.day}日" if lang == "ja" else f"{first.month}/{first.day}"
    options = [
        QuestionOption(
            label=c.label, action=PlanAction(kind="set_condition", key="visit_date", value=c.date.isoformat())
        )
        for c in chips
    ]
    return _unchanged(
        turn,
        shown,
        t("edit.date_period", lang, label=label, example=example),
        Question(kind="edit", key="visit_date", text="", free_text=False, options=[*options, _skip_option(lang)]),
    )


def keep_shown_and_ask(turn: PlanTurn, shown: PlanPayload, asked: PlanPayload) -> PlanPayload:
    """組み直しの結果が聞き返し（今日の時間切れ・閉じた出発地）で、いまプランが出ているなら、プランは変えずその問いだけを添える。
    問いがあればその問い（出発地の選択肢）、無ければ日付の候補（今日の時間切れ）を選択肢にする。"""
    lang = turn.lang
    question = asked.question
    if question is None:
        options = [
            QuestionOption(
                label=c.label, action=PlanAction(kind="set_condition", key="visit_date", value=c.date.isoformat())
            )
            for c in asked.date_chips[:MAX_OPTIONS]
        ]
        question = Question(
            kind="edit", key="visit_date", text="", free_text=False, options=[*options, _skip_option(lang)]
        )
    note = (asked.notes[0] if asked.notes else "") or question.text
    return _unchanged(turn, shown, note, question)


# 最初の案・番号の案・もとの案にまるごと戻す頼み（何段も戻す）。1つ前に戻す頼み（edit_undo）と、体験を戻す頼み（「丸池様を戻して」）は含めない
_REVERT = re.compile(
    r"(?:最初|はじめ|初め|元|もと)の(?:案|プラン|版)|案\s*\d+|\d+\s*案目"
    r"|\b(?:first|original|earlier)\s+(?:plan|proposal|version)\b|\bproposal\s*\d+\b"
)
_BACK = re.compile(
    r"戻(?:して|したい|そう|す)|\b(?:go|take\s+me|change|switch|revert|roll|put)\b.*\b(?:back|revert|restore)\b|\brevert\b|\bundo\b|\brestore\b"
)


def revert_reply(turn: PlanTurn) -> PlanPayload | None:
    """「最初の案に戻して」に、案をまるごと戻す操作は無いと正直に言い、戻したい体験・時刻を聞く（天気の更新の文で答えない）。
    体験の名前・時刻などで読める頼みは対象にしない。プランは変えない。"""
    shown = _shown_ok(turn)
    text = unicodedata.normalize("NFKC", turn.user_text).casefold()
    if shown is None or not (_REVERT.search(text) and _BACK.search(text)) or ops_from_text(turn.user_text, turn):
        return None
    return _unchanged(turn, shown, t("edit.cannot_revert", turn.lang))


def removal_without_plan(turn: PlanTurn, data) -> str | None:
    """日付が決まっておらず、まだプランが無いときの「温泉を外して」。外した・外しますと言わず、先に日付を聞く（返す文。無ければ None）。"""
    shown = turn.latest or turn.plan_payload
    if (
        shown is None
        or shown.status not in ("need_date", "need_time")
        or shown.slots
        or not removal_requested(turn.user_text, data)
    ):
        return None
    return t("edit.no_plan_yet", turn.lang)


def declined_pending(turn: PlanTurn) -> PlanPayload | None:
    """出した確認・案（外す・お昼の変更・替え先・延ばす・足す）への断り（「いいえ」「やっぱりいい」「大丈夫です」）に、何も変えず、そのままにすると返す。
    確認を出した直後の返事だけ（そのあと別の話をしていれば、確認は引きずらない）。確認の問いはここで下ろす。"""
    shown = _shown_ok(turn)
    question = shown.question if shown else None
    if shown is None or question is None or question.kind != "edit" or not declined(turn.user_text):
        return None
    if turn.prev_assistant and shown.change_note and shown.change_note.strip() not in turn.prev_assistant:
        return None
    return _unchanged(turn, shown, t("edit.keep_as_is", turn.lang))


def declined_date(turn: PlanTurn) -> str | None:
    """日付の確認（「来年の12月5日にしますか？」）への断り。日付はまだ決まっていないので、そのままにすると言わず、行く日を聞き直す。"""
    shown = turn.latest or turn.plan_payload
    if (
        shown is None
        or shown.status != "need_date"
        or shown.question is None
        or shown.question.key != "visit_date"
        or not declined(turn.user_text)
    ):
        return None
    if turn.prev_assistant and shown.question.text.strip() not in turn.prev_assistant:
        return None
    return t("note.need_date", turn.lang)


def _day_shape(plan: PlanPayload) -> tuple[list[tuple[str, str]], str | None]:
    """体験とその時間帯の並び・帰着の時刻（お昼の場所以外が動いたかを見る）。"""
    return [(a, row.slot) for a, row in activities(plan).items()], plan.return_leg.time if plan.return_leg else None


def _same_day(before: PlanPayload, after: PlanPayload) -> bool:
    (b_acts, b_end), (a_acts, a_end) = _day_shape(before), _day_shape(after)
    later = bool(a_end and b_end and tuple(map(int, a_end.split(":"))) > tuple(map(int, b_end.split(":"))))
    return b_acts == a_acts and not later and (a_end is None) == (b_end is None)


def _shown_ok(turn: PlanTurn) -> PlanPayload | None:
    shown = turn.latest or turn.plan_payload
    return shown if shown is not None and shown.status == "ok" and not turn.ask_only else None


def wants_lunch_place(turn: PlanTurn, data) -> bool:
    """お昼の場所の頼みとして読める文か（組み直す前の絞り込み。天気を取るのは、これが真のときだけ）。"""
    if _shown_ok(turn) is None:
        return False
    if lunch_spot_ids(turn.user_text, data):
        ops = ops_from_text(turn.user_text, turn)
        return len(ops) == 1 and ops[0].op == "set_lunch" and ops[0].target in data.lunch_spots
    return bool(lunch_place_noun(turn.user_text) or other_lunch_place(turn.user_text))


def unaimed_kind(turn: PlanTurn) -> str | None:
    """対象を言っていない頼み（vague・ask・offer・absent）なら、その種類（読む前に語で絞る。天気を取るのは ask・offer のときだけ）。"""
    if _shown_ok(turn) is None or not re.search(UNAIMED_HINT, unicodedata.normalize("NFKC", turn.user_text).casefold()):
        return None
    ops = ops_from_text(turn.user_text, turn)
    return (
        ops[0].kind
        if len(ops) == 1 and ops[0].op == "replace" and ops[0].kind in ("vague", "ask", "offer", "absent")
        else None
    )


def lunch_place_reply(turn: PlanTurn, data, settings=None) -> PlanPayload | None:
    """「お昼は道の駅でとりたいな」を、お昼の場所の指定として読む（好み・地元の味ではない）。すでにその場所なら、何も変えず「もうその予定です」。
    変えるときも、体験の並びや帰着は動かさない（動くなら、動くことを言って確かめる）。場所の名前らしい語が昼食先に無ければ、変えずにそう言う。"""
    shown = _shown_ok(turn)
    if shown is None:
        return None
    text, lang = turn.user_text, turn.lang
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    ids = lunch_spot_ids(text, data)
    if (
        not ids and lunch and other_lunch_place(text)
    ):  # 「お昼を別の店にして」：今のお昼を除いた、行程に入る候補を並べる
        from app.usecases.planning.run.shown_plan_replies import lunch_options

        return lunch_options(
            turn, shown, data, activities(shown), text, lang, lang == "en", settings, other_than=lunch.spot_id
        )
    word = None if ids else lunch_place_noun(text)
    if not ids and not word:
        return None
    ops = ops_from_text(text, turn)
    if not ids:
        if word and lunch and all(o.op == "set_lunch" for o in ops):
            return _unchanged(turn, shown, t("edit.lunch_none", lang, word=word, name=lunch.name))
        return None
    if len(ops) != 1 or ops[0].op != "set_lunch" or ops[0].target not in data.lunch_spots:
        return None
    if lunch and lunch.spot_id in ids:
        return _unchanged(turn, shown, t("edit.lunch_already", lang, name=lunch.name))
    trial = run_plan_edit(ops, copy.deepcopy(turn), settings, user_text=text)
    moved = lunch_changed = False
    if trial.edit_result and trial.edit_result.get("changed"):
        lunch_changed = True
        moved = not _same_day(shown, trial)
    if not moved:
        return run_plan_edit(ops, turn, settings, user_text=text)
    name = data.lunch_spots[ops[0].target].name.get(lang) or ops[0].target
    option = QuestionOption(
        label=t("edit.lunch_pick", lang, name=name),
        action=PlanAction(kind="edit", value=EditSpec(op="lunch", target=ops[0].target).dumps()),
    )
    return (
        _unchanged(
            turn,
            shown,
            t("edit.lunch_moves", lang, name=name),
            Question(kind="edit", key="edit", text="", free_text=False, options=[option, _skip_option(lang)]),
        )
        if lunch_changed
        else None
    )


# 「そのままでいい」「leave it as it is」（体験の名前か種類を言っているときだけ、そのままにする言い方）
_LEAVE = re.compile(
    r"\bleave\s+(?:the\s+|it\b|them\b|that\b|this\b)|\bkeep\s+(?:the\s+)?[\w\s-]+?\s+as\s+(?:it\s+is|is)\b|(?:そのまま|このまま)で(?:いい|よい|大丈夫)"
)


# 外すかを聞かれた直後の、名前を言わない「そのままでいい」「leave it」
_LEAVE_BARE = re.compile(
    r"(?:please\s+)?(?:just\s+)?(?:leave|keep)\s+(?:it|that|them)(?:\s+as\s+(?:it\s+is|is))?|(?:そのまま|このまま)で(?:いい|よい|大丈夫)(?:です|よ|です?よ)?"
)


def keep_as_is(turn: PlanTurn, data) -> PlanPayload | None:
    """「温泉は外さなくていいよ」「leave the hot spring as it is」は、何も変えず、そのままにすると返す（外す案を勧めない）。
    ほかの操作（時刻や足す依頼）が一緒に言われているときは対象にしない。"""
    shown = turn.latest or turn.plan_payload
    text = unicodedata.normalize("NFKC", turn.user_text).casefold()
    if (
        shown is None
        or shown.status != "ok"
        or turn.ask_only
        or re.search(r"[?？]|迷|かどうか|か[なね]?[。.!！]*$|でしょうか|\bwhether\b", text)
    ):
        return None
    pending = shown.question is not None and shown.question.kind == "edit"
    bare = pending and _LEAVE_BARE.fullmatch(text.strip(" .!。！"))
    if not (
        negated_removal(text) or bare or (_LEAVE.search(text) and _consulted(text, shown, data, turn.lang) is not None)
    ):
        return None
    if ops_from_text(turn.user_text, turn):
        return None
    return _unchanged(turn, shown, t("edit.keep_as_is", turn.lang))


def lunch_time_unsupported(turn: PlanTurn) -> PlanPayload | None:
    """「お昼を12時にして」は、お昼の時刻の指定。お昼の時刻は行程に合わせて決まり、指定できないと言う（出発の時刻にしない）。"""
    shown = _shown_ok(turn)
    if (
        shown is None
        or not LUNCH_TIME.search(unicodedata.normalize("NFKC", turn.user_text).lower())
        or re.search(r"[?？]", turn.user_text)
    ):
        return None
    if shown.date is not None and parse_time_text(
        turn.user_text, sun_times(shown.date)
    ):  # 出発・終了の時刻も言っているときは、そちらの直しに任せる
        return None
    return _unchanged(turn, shown, t("edit.lunch_time_fixed", turn.lang))


def overnight_declined(turn: PlanTurn) -> PlanPayload | None:
    """「2泊3日にしたい」「泊まりで行きたい」は、日帰りだけだと言う（日付や体験の頼みとして読まない）。プランは変えない。
    ほかの直しも一緒に言われた文、泊まっている前提（「ホテルから」）、問いは対象にしない。"""
    shown = _shown_ok(turn)
    text = unicodedata.normalize("NFKC", turn.user_text).lower()
    if (
        shown is None
        or not DAY_TRIP_ONLY.search(text)
        or re.search(r"[?？]", text)
        or re.search(r"泊まってる|泊まっている|ホテルから|旅館から|staying at|from (?:the |my )?(?:hotel|inn)", text)
    ):
        return None
    ops = ops_from_text(turn.user_text, turn)
    if (
        ops and not all(o.op == "add" for o in ops)
    ):  # ほかの直し（時刻・外す）も言っていれば、そちらを直す。「1泊2日で行きたい」が拾う宿泊の体験の追加は、日帰りだけと断る側
        return None
    return _unchanged(turn, shown, t("answer.day_trip_only", turn.lang))


MAX_CHECKED = 14  # 代わりの候補として、組み直して確かめる体験の数


def _replacements(turn: PlanTurn, shown: PlanPayload, aid: str, data, limit: int) -> list:
    """aid の代わりに、今日実際に入れられる体験（同じ種類・タグを先に）。判定で入れられ、替えたプランが条件に収まると確かめたものだけ。"""
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    weather = turn.weather or WeatherContext(fetched_at=now)
    state = shown.plan_state
    ctx = PlanContext.build(data, state, now, weather)
    want = data.activities[aid]
    sub = str(want.raw.get("subcategory") or "")
    skip = set(activities(shown)) | {d.id for d in state.dismissed}
    pool = [
        a
        for a in data.activities.values()
        if a.id not in skip and evaluate(a, ctx, rain_mode=shown.mode == "rain").block is None
    ]
    anchor = data.activities[
        next(iter(activities(shown)))
    ].first_site  # 今の行程の最初の場所に近い順（入る見込みが高い）
    pool.sort(
        key=lambda a: (
            not (sub and a.raw.get("subcategory") == sub),
            a.primary_tag != want.primary_tag,
            travel_minutes(data, anchor, a.first_site)[0],
            -weighted(base_score(a, ctx), 0),
        )
    )
    fits = []
    for a in pool[:MAX_CHECKED]:
        spec = EditSpec(op="replace", target=aid, with_id=a.id)
        if edit_satisfied(
            spec, shown, engine.plan(prepare(spec, state, shown, data), now, weather, data=data, lang=turn.lang), data
        ):
            fits.append(a)
        if len(fits) == limit:
            break
    return fits


def _replace_option(shown: PlanPayload, data, aid: str, new, lang: str) -> QuestionOption:
    name = title(activities(shown)[aid], data, lang)
    return QuestionOption(
        label=t("edit.replace_pick", lang, name=name, new=new.name(lang)),
        action=PlanAction(kind="edit", value=EditSpec(op="replace", target=aid, with_id=new.id).dumps()),
    )


def _offer_replacements(turn: PlanTurn, shown: PlanPayload, data, aid: str) -> PlanPayload:
    """aid を替える候補を出す（替えない）。入れ替えられるものが無ければ、そう言う。"""
    lang = turn.lang
    fits = _replacements(turn, shown, aid, data, 3)
    if not fits:
        now = (turn.now or datetime.now(JST)).astimezone(JST)
        return _unchanged(
            turn,
            shown,
            failure_text(
                [{"reason": "no_matching_place", "target": aid}],
                shown,
                data,
                now,
                turn.weather or WeatherContext(fetched_at=now),
                lang,
            ),
        )
    names = [a.name(lang) for a in fits]
    listed = ", ".join(f"“{n}”" for n in names) if lang == "en" else "・".join(f"「{n}」" for n in names)
    options = [_replace_option(shown, data, aid, a, lang) for a in fits]
    note = t("edit.swap_offer", lang, name=title(activities(shown)[aid], data, lang), names=listed)
    return _unchanged(turn, shown, note, Question(kind="edit", key="wish", text="", free_text=False, options=options))


def _ask_which_to_replace(turn: PlanTurn, shown: PlanPayload, data, when: str | None) -> PlanPayload:
    """どれを替えるか聞く。入れ替えられる体験があるものだけを、替え先つきのボタンにする。"""
    lang = turn.lang
    found = {
        aid: _replacements(turn, shown, aid, data, MAX_ASK_OPTIONS)
        for aid, row in activities(shown).items()
        if not when or row.slot == when
    }
    # 体験ごとに 1 つずつ先に並べ、枠が余れば同じ体験の次の候補で埋める（替えられる体験が 1 つだけでも最大 3 つ出す）
    order = [(aid, fits[i]) for i in range(MAX_ASK_OPTIONS) for aid, fits in found.items() if i < len(fits)][
        :MAX_ASK_OPTIONS
    ]
    options = [_replace_option(shown, data, aid, new, lang) for aid, new in order]
    if not options:
        now = (turn.now or datetime.now(JST)).astimezone(JST)
        return _unchanged(
            turn,
            shown,
            failure_text(
                [{"reason": "no_matching_place"}],
                shown,
                data,
                now,
                turn.weather or WeatherContext(fetched_at=now),
                lang,
            ),
        )
    return _unchanged(
        turn,
        shown,
        t("edit.which_replace", lang),
        Question(kind="edit", key="wish", text="", free_text=False, options=options),
    )


def unaimed_reply(turn: PlanTurn, data) -> PlanPayload | None:
    """何を替えるか・どこを変えたいかが決まらない頼み（「別のものにして」「入れ替えたいんだけど」「いい感じにして」）に、プランを変えずに聞き返す。
    対象が決まるなら（午後が1つ・直前の返答が1つだけ話題にした体験）その体験を替える候補を出す。"""
    shown = _shown_ok(turn)
    if shown is None:
        return None
    ops = ops_from_text(turn.user_text, turn)
    if len(ops) != 1 or ops[0].op != "replace" or ops[0].kind not in ("vague", "ask", "offer", "absent"):
        return None
    op, lang = ops[0], turn.lang
    if op.kind == "vague":
        return _unchanged(turn, shown, t("edit.ask_change", lang))
    if op.kind == "ask":
        return _ask_which_to_replace(turn, shown, data, op.when)
    assert op.target is not None
    if op.kind == "offer":
        return _offer_replacements(turn, shown, data, op.target)
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    name = data.activities[op.target].name(lang)
    if lunch and op.target in data.lunch_spots[lunch.spot_id].activity_ids:
        return _unchanged(turn, shown, t("edit.lunch_swap_hint", lang, name=name))
    return _unchanged(turn, shown, t("edit.absent", lang, word=name))
