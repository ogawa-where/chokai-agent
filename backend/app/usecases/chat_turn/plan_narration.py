"""コードが組んだプランの説明文（chat_plan_text）。LLM にはプランの説明を書かせない。"""

from __future__ import annotations

import logging
import re

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanState
from app.usecases.dialogue.reply_guards import (
    already_said,
    distinct_plan_reply,
    drop_consecutive_repeats,
    omit_repeated_pending_question,
    reply_key,
    strip_history_markers,
    strip_plan_marks,
)
from app.usecases.i18n import t as tr
from app.usecases.planning.core.peak import append_answer
from app.usecases.planning.core.plan_view import describe_change
from app.usecases.planning.read import edit_request as edit_read
from app.usecases.planning.run.edit_texts import compact_edit_reply, unchanged_time_reply
from app.usecases.planning.write import intake_cards
from app.usecases.planning.write.answer_text import (
    kept_reason,
    plan_answer_text,
    remembered_something,
    strip_change_log,
    unchanged_preference_text,
)
from app.usecases.planning.write.intake_cards import first_premise

logger = logging.getLogger(__name__)


def chat_plan_text(payload, turn, settings):
    outside = next((d.text for d in (getattr(payload, "decisions", None) or []) if d.key == "out_of_area_origin"), None)
    if outside:
        return outside
    text = base_chat_plan_text(payload, turn, settings)
    return append_answer(text, payload, turn.plan_payload, get_planning_data(settings), turn.lang)


def _stops(p) -> list[tuple]:
    """行程の見える中身（体験・お昼の店・時刻）。表に出ない欄（理由・固定の印など）の差を「プランが変わった」にしない。"""
    return [(s.kind, s.activity_id, s.title, s.start, s.end, s.lunch.spot_id if s.lunch else None) for s in p.slots]


def base_chat_plan_text(payload, turn, settings):
    time_ack = unchanged_time_reply(
        turn.plan_payload, payload, edit_read.ops_from_text(turn.user_text, turn), turn.lang
    )
    if time_ack:
        return time_ack
    text = raw_chat_plan_text(payload, turn, settings)
    if payload.status == "no_plan":
        # 実際の失敗と、確かめた回復の案は毎ターン見えるようにする。
        # 前の問いや編集の記録で、この説明を置き換えない
        if turn.user_text and turn.plan_payload and turn.plan_payload.status == "no_plan":
            recovery = next((d.text for d in payload.decisions if d.key == "no_plan_recovery"), "")
            if recovery:
                # 前の説明の全文と、関係ない冬季閉鎖の注記を繰り返さず、
                # 失敗をこの依頼に結びつける
                if turn.lang == "en":
                    text = f"With “{turn.user_text}”, " + recovery[:1].lower() + recovery[1:]
                else:
                    text = f"「{turn.user_text}」で考えても、" + recovery.replace(
                        "。ほかの地域なら", "が、ほかの地域なら", 1
                    )
            else:
                text = (
                    f"With “{turn.user_text}”: " if turn.lang == "en" else f"「{turn.user_text}」というご希望ですね。"
                ) + text
        return text

    text = omit_repeated_pending_question(text, payload, turn.prev_assistant, turn.lang)
    before = turn.plan_payload
    changed = bool(before and (before.date != payload.date or _stops(before) != _stops(payload)))
    text = strip_history_markers(text, turn.lang, changed=changed)
    if payload.question is not None and payload.question.kind == "edit":
        # 延ばす・替えるの案（ボタン）を添えた返事は、同じ文でも消さない（案の説明が要る）。
        # 直前と同じなら「さきほどと同じで、」と前置きして、同じ返事の繰り返しに見えないようにする
        if (
            getattr(payload.question, "key", None) != "wish"
            and reply_key(text)
            and reply_key(text) == reply_key(strip_plan_marks(turn.prev_assistant or ""))
        ):  # 候補を挙げる聞き返しは、二巡目も同じ文のまま
            text = ("As before, " + text[:1].lower() + text[1:]) if turn.lang == "en" else "さきほどと同じで、" + text
        return text
    if payload.status == "ok" and not (
        changed and payload.edit_result
    ):  # 行程を変えた直しの返答は事実なので、前と同じ文でも言い換えない
        # 行程が無い（組めなかった・聞き返し）ときに「行程はこのままです」と言わない
        text = distinct_plan_reply(text, getattr(turn, "recent_assistant", []), turn.lang, changed=changed)
    if before is not None and before.status == "ok" and payload.status == "ok":
        # 直しの返事で直前と同じ一文（「お昼は…のままです」・同じ断りの並べ替え）を繰り返さない
        trimmed = drop_consecutive_repeats(text, strip_plan_marks(turn.prev_assistant or ""))
        text = trimmed or (text if changed else already_said(turn.lang))
    return text


def _change_note_text(payload, lang: str) -> str:
    """変更の記録から、会話に出す変更の文を取り出す（好みの経路の記録は消し、差分は 1 文ずつにする）。"""
    text = strip_change_log(payload.change_note or "", lang)
    if text:
        # 条件の文のあとに、替えた点を括弧なしの文で、同じだったときは理由を続ける
        text = re.sub(r"、(?=[（(])", "", text)
        # 括弧の差分が続くとき（「（午前を…に替えました）（「ポニー乗馬」を外しました）」）は、1 つずつ文にする（欲張りに 1 つにつなげて括弧が残らないように）
        for _ in range(4):
            text = re.sub(
                r"[（]((?:午前|午後|昼食|お昼|プラン|「|順番|時刻).*?(?:替えました|入れました|外しました|調整しました))[）](?=（|$)",
                r"。\1。",
                text,
            )
        text = re.sub(r"^。+", "", re.sub(r"。{2,}", "。", text))  # 先頭の差分が文になったときの先頭の「。」も
        text = re.sub(r" \(((?:Changed|Replaced|Added|Removed|Updated) .*)\)$", r". \1.", text)
        text = kept_reason(text, payload, lang)
    return text


def _lead_with_hints(text: str, hints: list[str], lang: str) -> str:
    """頼みへの返事（日帰りだけ・日付が読めない）を先に言い、天気の更新の文を添える。"""
    lead = [h.strip() for h in hints if h.strip() not in text]
    text = (" " if lang == "en" else "").join(
        [*(h if h[-1:] in "。.!?！？" else h + ("." if lang == "en" else "。") for h in lead), text]
    )
    return text


def raw_chat_plan_text(payload, turn, settings):
    """完了したプランの最初の返事に、価値の受け止めを足す。"""
    data = get_planning_data(settings)

    def distinct_edit_reply(text, previous, lang):
        before = turn.plan_payload
        changed = bool(before and (before.date != payload.date or _stops(before) != _stops(payload)))
        return distinct_plan_reply(text, getattr(turn, "recent_assistant", []) or [previous], lang, changed=changed)

    asking = getattr(payload.question, "key", None) == "wish"  # 同じ聞き返しの二巡目も、候補を挙げる文をそのまま返す
    offering = (
        payload.question is not None
        and payload.question.kind == "edit"
        and any(o.action.kind == "edit" for o in payload.question.options)
    )  # 案（ボタン）を添えた聞き返しは、二巡目も案を言う文のまま（言い換えて案の説明を消さない）
    stale = bool(turn.plan_payload is not None and turn.plan_payload.edit_result == payload.edit_result and not asking)
    if payload.status == "ok" and payload.edit_result and payload.edit_result.get("reply") and not stale:
        # 前のターンの直しの記録が残ったままのプラン（組み直さずに返った）では、前の返事を繰り返さない
        said = strip_change_log(payload.edit_result["reply"], turn.lang) or payload.edit_result["reply"]
        if asking or (turn.plan_payload is not None and turn.plan_payload.slots != payload.slots):
            return said  # 行程を変えた直しの返答は事実なので、前と同じ文でも「プランを更新しました」に言い換えない（外す→戻す→また外す）
        return distinct_edit_reply(said, turn.prev_assistant, turn.lang)
    before = turn.plan_payload
    same_stops = bool(
        before
        and [(s.kind, s.activity_id, s.title) for s in before.slots]
        == [(s.kind, s.activity_id, s.title) for s in payload.slots]
    )
    if (
        before
        and before.status == payload.status == "ok"
        and before.date == payload.date
        and (
            same_stops
            or (
                before.plan_state.conditions.party_size.value == payload.plan_state.conditions.party_size.value
                and before.plan_state.origin == payload.plan_state.origin
            )
        )  # 人数・出発地を変えても行程が同じなら、変更の文だけで答える（初回の要約を付け直さない）
        and not payload.suggest_new_conversation
    ):
        # 好みの経路の変更の記録（「温泉・ひと休みを多めにしました（プランは変わりませんでした）」）は
        # 会話に出さない。消して何も残らなければ、行程の差分か、変わらなかったことを短く言う
        if tr("answer.party_restated", turn.lang) in turn.hints:
            return tr(
                "answer.party_restated", turn.lang
            )  # 人数の言い直しが決められなかったとき、人数は聞き直す（天気の更新の文より先）
        text = _change_note_text(payload, turn.lang)
        weather_said = tr("note.weather_updated", turn.lang) in text
        if weather_said and turn.hints:
            # 頼みへの返事（日帰りだけ・日付が読めない）を先に言い、天気の更新は添える。天気の文だけで答えない
            text = _lead_with_hints(text, turn.hints, turn.lang)
        if not text:
            same = [(s.activity_id, s.start) for s in before.slots] == [(s.activity_id, s.start) for s in payload.slots]
            text = (describe_change(before, payload, data, turn.lang) if not same else "") or unchanged_preference_text(
                payload,
                data,
                turn.lang,
                remembered=remembered_something(before.plan_state, payload.plan_state),
                user_text=turn.user_text,
            )
        return (
            compact_edit_reply(text, turn.lang)
            if asking or offering
            else distinct_edit_reply(compact_edit_reply(text, turn.lang), turn.prev_assistant, turn.lang)
        )
    text = plan_answer_text(
        payload,
        turn.user_text,
        data,
        turn.lang,
        first_ok=turn.plan_payload is None or turn.plan_payload.status != "ok",
        previous=turn.plan_payload,
    )
    if turn.edit is not None and turn.edit.payload is payload:
        return distinct_edit_reply(
            text, turn.prev_assistant, turn.lang
        )  # 直しのターンは直しの文だけ（価値の受け答え・前提の1行を重ねない）
    if payload.status == "ok" and payload.plan_state.intake:
        before = turn.plan_payload.plan_state if turn.plan_payload else turn.plan_state or PlanState()
        ack = intake_cards.values_ack(before, payload.plan_state, data, turn.lang)
        if ack and reply_key(ack) not in reply_key(text):
            text = ack + (" " if turn.lang == "en" else "") + text
    before = turn.plan_payload.plan_state if turn.plan_payload else turn.plan_state or PlanState()
    premise = first_premise(payload, before, data, turn.lang)
    if premise:
        text = premise + (" " if turn.lang == "en" else "") + text
    if payload.safety_lead:
        text = payload.safety_lead + (" " if turn.lang == "en" else "") + text.replace(payload.safety_lead, "").lstrip()
    return text
