"""読み残しの検出の本体（planning/read/unread.py の節の判定に、既存の読み取りと規則での試し読みを足す）。返事の最後の一言を作る。

節ごとに、(1) 既存の読み取りのどれかが読める（planning/run/unread_reader.Reader）、(2) LLM の引数が根拠にした、
(3) その節だけを plan_day の規則に通すと条件・好み・行程・直しの記録が動く、のどれかなら「読まれた」。
どれでもない節だけを返す。試し読みは状態を書かない（表示中のプランの写しに対して走らせる）。"""

from __future__ import annotations

import copy
import logging
import re
from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState
from app.usecases.i18n import t
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.unread import _EDIT_VERB, clauses, substantive, unread_clauses
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.run.unread_reader import Reader

logger = logging.getLogger(__name__)

# 返事がすでに、何も読めなかったと言っているとき（二重に言わない）。節を引用して言う「反映していません」は、引用が同じ節かで見る
_NOTHING_READ = re.compile(
    r"読み取れませんでした|読めませんでした|分かりませんでした|わかりませんでした|人数はまだ変えていません|日帰りのプランだけ|もう今のプランに入っています|"
    r"couldn'?t (?:read|tell|understand|find)|could not (?:read|understand)|haven'?t changed it yet|single day trip|already how the plan is set up",
    re.I,
)
_QUOTED = re.compile(r'「([^」]+)」|"([^"]+)"')


def already_honest(reply: str) -> bool:
    return bool(_NOTHING_READ.search(reply or ""))


def not_yet_said(parts: list[str], reply: str) -> list[str]:
    """返事がすでに引用して「反映していません」と言った節を除く。"""
    quoted = [q for pair in _QUOTED.findall(reply or "") for q in pair if q]
    return [p for p in parts if not any(q in p or p in q for q in quoted)]


def snapshot(turn: PlanTurn) -> PlanTurn:
    """ターンの始めの表示中のプラン・状態・発話の写し（試し読みの基準。ターンの途中の書き換えを受けない）。"""
    pre = copy.copy(turn)
    pre.plan_payload = turn.plan_payload.model_copy(deep=True) if turn.plan_payload is not None else None
    pre.plan_state = turn.plan_state.model_copy(deep=True) if turn.plan_state is not None else None
    pre.payloads = []
    return pre


def _stops(p: PlanPayload) -> list[tuple]:
    return [(s.kind, s.activity_id, s.title, s.start, s.end, s.lunch.spot_id if s.lunch else None) for s in p.slots]


def _view(st: PlanState) -> str:
    """この発話で読まれた値（条件・好み・出発地・日付の候補・お昼）。履歴や「聞いたか」の記録は含めない。"""
    return repr(
        (
            sorted(st.preferences),
            st.origin,
            st.destination,
            {k: getattr(v, "value", v) for k, v in st.conditions},
            {k: (round(v.mean, 2), v.avoid) for k, v in st.interests.items() if v.mean or v.avoid},
            sorted(st.values),
            sorted(st.chosen_values),
            st.weather_mode,
            sorted((d.id, d.reason) for d in st.dismissed),
            dict(st.pinned),
            sorted(st.excluded_areas),
            st.child_count,
            st.difficulty_cap,
            st.pending_date_choices,
            st.day.model_dump(mode="json"),
            st.learned,
        )
    )


_ADD_WORD = re.compile(r"入れ|足し|追加|加え|組み込|行きたい|寄りたい|見たい|\b(?:add|include|put)\b", re.I)
_REMOVE_WORD = re.compile(r"外し|はずし|抜い|消し|やめ|削|\b(?:remove|drop|skip)\b", re.I)
_ONLY_WORD = re.compile(r"だけ|のみ|\b(?:only|just)\b", re.I)
_AFTER_LUNCH = re.compile(r"昼(?:食|ご飯|ごはん)?の後|お昼の後|午後|\bafter lunch\b|\bafternoon\b", re.I)
_BEFORE_LUNCH = re.compile(r"午前|\bmorning\b", re.I)


def satisfied_by_result(
    clause: str, shown: PlanPayload | None, real: PlanPayload | None, data, pool: set[str] | None = None
) -> bool:
    """節の頼みが、このターンで返したプランの上ですでに満たされているか（読まれなかったのではなく、読まれて満たされた）。
    入れる：入った体験がある（名前を言えばその体験が入っている）／外す：外れた体験がある（名前を言えばそれが無い）／だけ：言った体験だけが（言った時間帯に）残っている。"""
    if shown is None or real is None or real.status != "ok":
        return False
    from app.usecases.planning.core.plan_view import activities
    from app.usecases.planning.read.edit_parse import mentioned_activities

    before, after = activities(shown), activities(real)
    named = list(mentioned_activities(clause, data))
    if _ONLY_WORD.search(clause) and named:
        scope = {
            a
            for a, row in after.items()
            if (not _AFTER_LUNCH.search(clause) or row.slot != "morning")
            and (not _BEFORE_LUNCH.search(clause) or row.slot == "morning")
        }
        return set(named) <= set(after) and scope == set(named)

    def take(changed: set[str]) -> bool:
        free = changed - (pool if pool is not None else set())
        if free and pool is not None:
            pool.add(sorted(free)[0])
        return bool(free)

    if _REMOVE_WORD.search(clause):
        return (not set(named) & set(after)) if named else take(set(before) - set(after))
    if _ADD_WORD.search(clause):
        return set(named) <= set(after) if named else take(set(after) - set(before))
    return False


_SHIFT = re.compile(
    r"(出発|スタート|発|帰り|帰着|終わり|終了)を?(?:\d+\s*分|\d+\s*時間|少し|もう少し|ちょっと)?(?:遅|早)|\b(?:start|leave|depart|return|finish|end)\b[^.]*\b(?:later|earlier)\b",
    re.I,
)


def unmet_shift(clause: str, shown: PlanPayload | None, real: PlanPayload | None) -> bool:
    """「出発を30分遅く」「帰りを30分早く」のように出発・帰りを動かす頼みで、返したプランの出発（帰り）の時刻が表示中のプランと同じ。
    LLM が根拠を付けて読んだ（読まれた）ことになっても、時刻が動いていなければ、実行されていない。"""
    if shown is None or real is None or real.status != "ok" or not _SHIFT.search(clause):
        return False
    start = re.search(r"出発|スタート|発|\b(?:start|leave|depart)\b", clause, re.I)
    end = re.search(r"帰り|帰着|終わり|終了|\b(?:return|finish|end)\b", clause, re.I)
    same_start = (real.departure.time if real.departure else None) == (
        shown.departure.time if shown.departure else None
    )
    same_end = (real.return_leg.time if real.return_leg else None) == (
        shown.return_leg.time if shown.return_leg else None
    )
    return bool((start and same_start) or (end and same_end and not start))


def _signature(p: PlanPayload) -> tuple:
    """試し読みの結果の印。条件・好み・行程・直しの記録・返事の文が同じなら、同じ読み取りの結果。"""
    er = p.edit_result or {}
    return (
        _view(p.plan_state),
        _stops(p),
        er.get("status"),
        er.get("applied"),
        er.get("not_applied"),
        p.change_note or "",
        p.question.text if p.question else "",
        tuple(p.notes or ()),
        bool(p.suggest_new_conversation),
    )


class _NoLLM:
    """試し読みでは LLM を呼ばない。呼ばれた経路（相づちの返事・価値の分類）は、ここで例外にして「言わない側」に倒す。"""

    def bind(self, **_kwargs):
        return self

    async def ainvoke(self, *_args, **_kwargs):
        raise RuntimeError("the unread check does not call the LLM")


def _quiet(settings: Settings | None) -> Settings:
    from app.core.settings import get_settings

    return (settings or get_settings()).model_copy(update={"intent_llm_enabled": False})


def _probe(text: str, pre: PlanTurn) -> PlanTurn:
    return PlanTurn(
        plan_state=pre.plan_state.model_copy(deep=True) if pre.plan_state is not None else None,
        plan_payload=pre.plan_payload.model_copy(deep=True) if pre.plan_payload is not None else None,
        user_text=text,
        now=pre.now,
        weather=pre.weather,
        lang=pre.lang,
        prev_assistant=pre.prev_assistant,
        recent_assistant=list(pre.recent_assistant),
        prev_user=pre.prev_user,
    )


async def _outcome(text: str, pre: PlanTurn, messages: list, settings: Settings | None) -> tuple:
    """その文だけを規則に通した結果の印。コードだけで返す経路（取り消し・お昼・確認）が答えればその文、無ければ plan_day の結果。"""
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.entry import route_turn

    if not text.strip():
        return ("none",)
    probe = _probe(text, pre)
    ctx = TurnContext(
        messages=[*(messages[:-1] if messages else []), {"role": "user", "content": text}],
        settings=_quiet(settings),
        turn=probe,
        llm=_NoLLM(),
        rewrite_llm=_NoLLM(),
        dry_run=True,
    )
    events = [e async for e in route_turn(ctx)]
    if ctx.answered:
        return (
            "route",
            "".join(
                (e["data"].get("text", "") if isinstance(e["data"], dict) else getattr(e["data"], "text", ""))
                for e in events
                if e["event"] == "token"
            ),
        )
    after = await run_plan_day(PlanDayArgs(), _probe(text, pre), _quiet(settings))
    return ("plan", _signature(after))


_GENERIC_NOTE = re.compile(r"^[（(]?(?:プランは変わりませんでした|the plan did not change)[）)]?[。.]?$", re.I)


def _nothing(outcome: tuple, pre: PlanTurn, lang: str) -> bool:
    """何も読まれなかった結果か（行程・条件・好みが動かず、直しの記録も無い。コードの経路なら、読めなかったと言う返事）。"""
    if outcome[0] == "route":
        return already_honest(outcome[1])
    if outcome[0] == "none":
        return True
    before = pre.plan_payload
    old = before.plan_state if before is not None else (pre.plan_state or PlanState())
    sig = outcome[1]
    unchanged = sig[0] == _view(old) and (before is None or sig[1] == _stops(before)) and sig[2] is None
    note = sig[5].strip()
    return (
        unchanged and not sig[8] and (not note or bool(_GENERIC_NOTE.match(note)))
    )  # 「もうプランに入っています」のような個別の返事があれば、読まれた


# 直しの記録に「できなかった」と残ったのに、返事が何も言わなかった理由（読めた頼みが実行されなかった）
_SILENT_FAILURES = frozenset(
    {
        "unresolved_kind",
        "unresolved_target",
        "unresolved_replacement",
        "unresolved_lunch",
        "unresolved_or_unchanged_time",
        "missing_period",
        "missing_pair",
    }
)
_SAID_FAILURE = re.compile(
    r"できません|入れられ|入りません|ありません|見つかりませんでした|余地|足せません|分かりません|無理|"
    r"can'?t|couldn'?t|no room|not found|no (?:replacement|match)",
    re.I,
)


def _named_in(clause: str, reply: str) -> bool:
    """節の頭の名前（「学習館を外して」の学習館）が返事に出ている（その節の頼みを実行した返事）。"""
    noun = re.split(r"[をはもがにで]", clause, maxsplit=1)[0].strip()
    return len(noun) >= 2 and noun in (reply or "")


def _join(parts: list[str]) -> str:
    """節をつなぎ直す（読点で。空白でつなぐと、節の境目が消えて別の読みになる）。"""
    return (", " if all(p.isascii() for p in parts) else "、").join(parts)


def _silent_failures(text: str, parts: list[str], reader: Reader, real: PlanPayload | None, final: str) -> list[str]:
    """直しの記録（not_applied）に理由つきで残った頼みのうち、返事が理由を言っていないものの節。
    節を発話から除いたときに読めなくなる操作（その節が生んだ操作）が、できなかった操作なら、その節。"""
    er = (real.edit_result or {}) if real else {}
    failed = {f.get("op") for f in (er.get("not_applied") or []) if f.get("reason") in _SILENT_FAILURES}
    applied = set(er.get("applied") or [])
    if not failed or _SAID_FAILURE.search(final or ""):
        return []
    whole = [(o.op, o.target, o.kind) for o in reader.edit_ops(text)]
    out = []
    for clause in parts:
        rest = _join([c for c in clauses(text) if c != clause])
        left = [(o.op, o.target, o.kind) for o in reader.edit_ops(rest)]
        made = [o for o in whole if o not in left]
        if any(op[0] in applied for op in made) or any(o.op in applied for o in reader.edit_ops(clause)):
            continue  # 実行された操作を生んだ節（その節だけでも、その操作に読める節）
        if any(op[0] in failed for op in made):
            out.append(clause)  # できなかった操作を生んだ節
        elif _EDIT_VERB.search(clause) and not _named_in(clause, final):
            out.append(clause)  # 実行された操作のどれにも当たらず、返事にも名前の出てこない直しの言い方の節
    return out


async def unread_parts(
    pre: PlanTurn,
    messages: list,
    settings: Settings | None,
    evidence: list[str],
    lang: str,
    real: PlanPayload | None = None,
    final: str = "",
) -> list[str]:
    """このターンの発話のうち、読まれなかった中身のある節（発話のとおりの文字で、順に）。
    節ごとに、(1) 既存の読み取りが読める、(2) LLM の引数が根拠にした、(3) その節を発話から除くと結果が変わる、のどれかなら読まれた。
    節が 1 つだけなら、その文を規則に通して何も動かなければ読まれなかった。
    読めた頼みが実行されず、返事が理由を言っていないとき（直しの記録の not_applied）も、その節を言う。
    real はこのターンの実際の結果、final は返事の本文。LLM の引数が無いのに規則だけの結果と違うときは、規則の外の読み取りが働いたので、ここでは言わない。"""
    text = pre.user_text or ""
    parts = [c for c in clauses(text) if substantive(c)]
    if not parts:
        return []
    data = get_planning_data(settings)
    shown = pre.plan_payload if pre.plan_payload is not None and pre.plan_payload.status == "ok" else None
    today = (pre.now.date() if pre.now is not None else None) or datetime.now(JST).date()
    reader = Reader(data, lang, today, shown=shown, turn=pre, evidence=evidence)
    try:
        silent = _silent_failures(text, parts, reader, real, final)
        silent += [c for c in parts if c not in silent and unmet_shift(c, shown, real)]
        pool: set[str] = (
            set()
        )  # 名前を言わない「入れて」「外して」は、入った・外れた体験 1 つにつき 1 節まで（2 つ頼んで 1 つだけ入ったとき、2 つとも満たされたことにしない）
        open_parts = [c for c in unread_clauses(text, reader) if not satisfied_by_result(c, shown, real, data, pool)]
        if not open_parts:
            return silent
        whole = await _outcome(text, pre, messages, settings)
        if not evidence and real is not None and whole[0] == "plan" and _signature(real)[:5] != whole[1][:5]:
            return silent  # LLM の引数は無いのに、このターンの結果が規則だけの結果と違う（価値の分類など、規則の外の読み取りが働いた）。どの節を読んだか分からないので言わない
        if len(clauses(text)) == 1:
            return open_parts if _nothing(whole, pre, lang) else silent
        out: list[str] = []
        for clause in open_parts:
            rest = _join([c for c in clauses(text) if c != clause])
            if await _outcome(rest, pre, messages, settings) == whole or _nothing(whole, pre, lang):
                out.append(clause)
        return [c for c in parts if c in out or c in silent]
    except Exception:
        logger.debug("unread_check: 試し読みが失敗した", exc_info=True)
        return []


def note_for(parts: list[str], lang: str) -> str:
    quoted = ("」「" if lang != "en" else '", "').join(parts)
    return t("answer.unread_part", lang, parts=quoted)
