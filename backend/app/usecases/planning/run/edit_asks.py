"""プランを変えずに、確認・聞き返し・「そのままにする」だけを返す直しの返事。
質問の形の「外す」（「温泉はいらないかな？」）は、LLM の自由文に任せず決まった文で確認する。"""
from __future__ import annotations

import unicodedata

from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
from app.usecases.i18n import t
from app.usecases.planning.core.plan_view import activities, title
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions, narrow_to_kind
from app.usecases.planning.read.edit_remove import consulting_removal
from app.usecases.planning.read.kind_words import said_kind
from app.usecases.planning.run.plan_edit import _TAG_NAMES, _record

MAX_OPTIONS = 4


def _unchanged(turn: PlanTurn, shown: PlanPayload, note: str, question: Question | None = None) -> PlanPayload:
    """表示中のプランのまま、返す文（と聞き返し）だけを記録して返す。"""
    result = _record(turn, shown, shown.model_copy(deep=True), note, False, [], [], [])
    result.question = question
    return result


def _skip_option(lang: str) -> QuestionOption:
    return QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))


def _consulted(text: str, shown: PlanPayload, data, lang: str) -> tuple[list[str], str] | None:
    """文が言っている体験（名前か種類）の、プランに入っているものの ID と、入っていないときに言う語。何も言っていなければ None。"""
    t_ = unicodedata.normalize('NFKC', text).casefold()
    placed = list(activities(shown))
    named = mentions(t_, data)
    if named:
        inside = [a for a in named if a in placed]
        return inside, data.activities[named[0]].name(lang)
    tags = mentioned_tags(t_)
    if not tags:
        return None
    same = [a for a in placed if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)]
    word = said_kind(t_) or (' / ' if lang == 'en' else '・').join(_TAG_NAMES[x][lang == 'en'] for x in tags)
    return narrow_to_kind(t_, tags, same, data), word


def removal_confirmation(turn: PlanTurn, data) -> PlanPayload | None:
    """プランの中の体験を外すかどうかが質問・相談の形で出たとき、「◯◯を外しますか？」と確認する（外すボタン付き）。
    プランに無い体験は「◯◯はもう入っていません」。プランは変えない。外す依頼ではない一般の質問は対象にしない。"""
    shown = turn.latest or turn.plan_payload
    if shown is None or shown.status != 'ok' or not consulting_removal(turn.user_text):
        return None
    found = _consulted(turn.user_text, shown, data, turn.lang)
    if found is None:
        return None
    ids, word = found
    lang, rows = turn.lang, activities(shown)
    if not ids:
        return _unchanged(turn, shown, t('edit.absent', lang, word=word))
    options = [QuestionOption(label=t('edit.remove_pick', lang, name=title(rows[a], data, lang)), action=PlanAction(kind='edit', value=EditSpec(op='remove', target=a).dumps()))
               for a in ids[:MAX_OPTIONS]]
    if len(ids) == 1:
        return _unchanged(turn, shown, t('edit.confirm_remove', lang, name=title(rows[ids[0]], data, lang)),
                          Question(kind='edit', key='edit', text='', free_text=False, options=[*options, _skip_option(lang)]))
    # 複数あるときは「はい」では決まらない（key='wish'）。名前だけの返事は候補を選んだことになる
    return _unchanged(turn, shown, t('edit.which_remove', lang, word=word, n=len(ids)),
                      Question(kind='edit', key='wish', text='', free_text=False, options=options))
