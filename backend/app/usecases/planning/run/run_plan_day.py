"""plan_day ツールの本体。引数を照合して状態に当て、計画エンジンでプランを組む。

読む順: run_plan_day（入口）→ _run_plan_day（下の段の一覧）→ 各段。段は 2 種類ある。
  段（Stage）     PlanPayload を返せたらそこで終わる。返せなければ None で次へ。
  下ごしらえ（Prepare）  ctx に値を書くだけで何も返さない。名前は prepare_ で始まる。
段は run_plan_day.py・shown_plan_stages.py・plan_build_stages.py の 3 ファイルにあり、各ファイルの中では
実行順に並んでいる。ファイルをまたぐ順序は _run_plan_day の一覧が唯一の定義。
"""
from __future__ import annotations

from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.clients.jma_client import fetch_weather_context
from app.core.settings import Settings, get_settings
from app.schemas.plan import PlanPayload, PlanState
from app.schemas.weather import WeatherContext
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import stated_destination
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import AvoidArg, PlanDayArgs, PlanTurn
from app.usecases.planning.read.condition_mentions import companion_statement
from app.usecases.planning.read.edit_parse import mentioned_tags
from app.usecases.planning.read.matching import has_negative_cue
from app.usecases.planning.read.request_kind import aversion_request, is_question
from app.usecases.planning.run import pending_answers
from app.usecases.planning.run.edit_asks import keep_shown_and_ask
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_build_stages import (
    add_one_for_count,
    ask_experience_or_values,
    describe_priority,
    hold_pending_card,
    prepare_change_note,
    prepare_diff_from_prev,
    prepare_experience_choice,
    prepare_question_and_notes,
    prepare_request,
    prepare_shown_names_and_time,
    rebuild_plan,
)
from app.usecases.planning.run.plan_edit import guard_rebuild
from app.usecases.planning.run.preference_feedback import eligible, read_preferences, rebuild_preferences
from app.usecases.planning.run.shown_plan_stages import (
    answer_question_on_shown,
    ask_date_on_shown,
    destination_and_origin,
    edit_shown_plan,
    keep_shown_plan,
    redirect_shown_plan,
    spec_edit,
)
from app.usecases.planning.run.stage_context import Prepare, RunContext, Stage
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.planning.write.intake_cards import safety_prefix
from app.usecases.planning.write.plan_summary import plan_block_text
from app.usecases.question_intent import area_change_request, conditional_consultation, question_not_plan


async def run_plan_day(args: PlanDayArgs, turn: PlanTurn, settings: Settings | None = None) -> PlanPayload:
    """plan_day の入口。好みの言い直しは専用の経路で返し、それ以外は _run_plan_day で組んで、最初のプランには安全の一文を足す。"""
    shown = turn.latest or turn.plan_payload
    keys = read_preferences(turn.user_text) if shown and shown.status == "ok" and not turn.ask_only else []
    if keys:
        return rebuild_preferences(turn, keys, get_planning_data(settings))
    first = turn.plan_payload is None and not turn.payloads
    payload = await _run_plan_day(args, turn, settings)
    payload = await _keep_shown_when_emptied(shown, payload, turn, settings)
    _drop_stale_edit_result(shown, payload)
    # Before acknowledging an unchanged interest-only turn, give the intent reader
    # the opportunity to recognize a disclosure outside the small rule vocabulary.
    if (shown and shown.status == payload.status == 'ok' and not turn.ask_only
            and not turn.question and eligible(turn.user_text) and not companion_statement(turn.user_text)  # 同行者の知らせ（祖母（80歳））を好みに取り違えない
            and (args.interest_changes or (payload.change_note and ('More ' in payload.change_note or '多め' in payload.change_note)))
            and [(s.activity_id, s.start, s.end) for s in shown.slots] ==
                [(s.activity_id, s.start, s.end) for s in payload.slots]
            and 'preference' not in [e.kind for e in payload.plan_state.history[len(shown.plan_state.history):]]):
        from app.usecases.intent_router import classify_intent
        result = await classify_intent(turn.user_text, {'state': 'shown_plan', 'question': None}, settings=settings)
        if result and result.preference != 'none' and result.confidence >= .7 and result.intent == 'feedback':
            turn.payloads.pop()
            return rebuild_preferences(turn, [result.preference], get_planning_data(settings))
    if first and not turn.question:
        prefix = safety_prefix(turn.user_text, turn.now or datetime.now(JST), get_planning_data(settings),
                               turn.lang, solo_time=True, answer=plan_answer_text(payload, lang=turn.lang))
        if prefix:
            sep = " " if turn.lang == "en" else ""
            if payload.question and payload.status in ("need_question", "need_experience", "need_date", "need_time"):
                payload.question.lead = prefix + sep + (payload.question.lead or "")
                payload.question.text = prefix + sep + payload.question.text
            else:
                payload.safety_lead = prefix
                payload.notes.insert(0, prefix)
    return payload


_EMPTY_STATUSES = ('no_plan', 'day_over', 'need_date', 'need_time', 'need_question', 'need_experience')
_RESET_KEYS = ('visit_date', 'party_size', 'youngest', 'has_75plus', 'pets', 'wheelchair')


async def _keep_shown_when_emptied(shown: PlanPayload | None, payload: PlanPayload, turn: PlanTurn, settings: Settings | None) -> PlanPayload:
    """表示中のプランがあるのに、このターンの結果が空（組めない・時間切れ・最初の聞き取りに戻る）になったときの最後の守り。
    編集の操作（足す・外す・替える・移す・入れ替える・絞る・昼食・時刻）や条件の言い直しのどの経路で空になっても、プランは消さず、理由と問いを返す
    （chat_turn の組み直しの守りと /plan の _keep_shown_plan と同じ決まり）。日付・人数・同行者を変えた結果は、決まりどおりそのまま置き換える。"""
    if (shown is None or shown.status != 'ok' or not activities(shown) or payload.status not in _EMPTY_STATUSES or activities(payload)
            or turn.question or payload.suggest_new_conversation):
        return payload
    before, after = shown.plan_state, payload.plan_state
    if (any(getattr(before.conditions, key).value != getattr(after.conditions, key).value for key in _RESET_KEYS)
            or before.excluded_areas != after.excluded_areas):
        return payload  # 条件を変えた結果が組めないときは、決まりどおり置き換える
    s = settings or get_settings()
    data = get_planning_data(s)
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    if payload.status in ('no_plan', 'day_over'):
        weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
        guarded = guard_rebuild(shown, payload, after, now, weather, data, turn.lang, timed=False)
        if guarded is not None:
            turn.edit = guarded
            kept = guarded.payload
        else:
            kept = keep_shown_and_ask(turn, shown, payload)
    else:
        kept = keep_shown_and_ask(turn, shown, payload)
    if turn.payloads and turn.payloads[-1] is payload:
        turn.payloads.pop()
    if not turn.payloads or turn.payloads[-1] is not kept:
        turn.payloads.append(kept)
    return kept


def _drop_stale_edit_result(shown: PlanPayload | None, payload: PlanPayload) -> None:
    """このターンで何も直さなかった返事が、表示中のプランの写しで、前のターンの edit_result（applied・changed）をそのまま持っているときは、
    変えていない記録（unchanged）に置き換える。文（change_note）と記録が食い違うと、画面が前の変更を今の変更と見る。"""
    if shown is None or not shown.edit_result or payload.edit_result != shown.edit_result:
        return
    if (payload.change_note or '') == shown.edit_result.get('reply', ''):
        return
    payload.edit_result = {'status': 'unchanged', 'applied': [], 'not_applied': [], 'reply': payload.change_note or '', 'changed': False}


async def answer_pending_intake(turn: PlanTurn, settings: Settings | None = None) -> PlanPayload | None:
    """聞き取りの途中の答えを読む（読めなければ None）。組み直しが要るときは run_plan_day を呼び戻す。"""
    return await pending_answers.answer_intake(turn, settings, run_plan_day)


async def _run_plan_day(args: PlanDayArgs, turn: PlanTurn, settings: Settings | None = None) -> PlanPayload:
    """引数を照合して状態に当て、計画エンジンで組む。結果は turn.payloads に積む。

    表示中のプランがあるとき（設計書 field-experiment-design §5.3）:
    - ask_only が真で表示中のプランが ok → 条件・嗜好を更新せず、質問として表示中のプランを返す。
    - 日付の変更（date_text が別の日。「やっぱり明日にする」）→ 条件の変更として組み直す（日が変われば固定を
      外す：preferences の visit_date。変化の1行「日付を…にしました。固定を外しました」）。
    - 新しい相談（「別の日のプランも作って」：wants_another_plan の追加の合図）→ 組み直さず、表示中のプランの
      写しに suggest_new_conversation を立てて積む。
    - 条件・嗜好・時刻・日付が何も変わらず、発話が個別の事実を聞いている → 質問のターン。組み直さず積まず
      （turn.question を立てる）、表示中のプランを返す。
    表示中のプランが無ければ（保存済みの payload が無いか、need_date・need_time・day_over の聞き返し）、
    いつもどおり組む。聞き返しへの打ち込みの答え（「10月20日でお願いします」「午後からで」）は、date_text・
    start_text が無くても発話の日付・時刻の語句から読む。
    """
    ctx = RunContext(args=args, turn=turn, settings=settings)
    steps: tuple[Stage | Prepare, ...] = (
        # 1. 読む：このターンの前提を決める。問い・聞き取りの答え・表示中のプランへの依頼はここで返す
        _early_shortcuts,                # 問いの形・避けたい語・聞き取りの途中の答え
        prepare_turn,                    # 今・データ・前の状態・表示中のプラン
        redirect_shown_plan,             # 表示中のプランへの地域の変更・「別の案」（shown_plan_stages）
        answer_question_on_shown,        # 表示中のプランへの質問
        edit_shown_plan,                 # 表示中のプランへの直し
        prepare_shown_names_and_time,    # 表示中の名前と、時刻の提案か（plan_build_stages）
        prepare_request,                 # 引数を発話と照合して状態に当てる（apply_args、§6.5）
        destination_and_origin,          # 出発地・到着地（shown_plan_stages）
        spec_edit,                       # 決まった直しの操作で組み直す
        # 2. 決める：何を聞くか。変わらなければ表示中のプランを返す
        prepare_diff_from_prev,          # 前の状態との差（この発話で言った関心）
        prepare_experience_choice,       # 体験を選ぶ段への答えを記録する
        hold_pending_card,               # 答えていない問いのカードを進めない
        ask_experience_or_values,        # 最初のプランでの価値・体験の問い
        ask_date_on_shown,               # 表示中のプランがあるときの日付の聞き返しは、問いだけ出す（shown_plan_stages）
        keep_shown_plan,                 # 新しい相談・変更のない質問は表示中のプランを返す（shown_plan_stages）
        # 3. 組む：計画エンジンで組み直して、説明を付ける
        rebuild_plan,                    # engine.plan で組み直す
        add_one_for_count,               # 件数を増やす依頼は 1 件追加で試す
        prepare_question_and_notes,      # 聞き返しの文・注記
        prepare_change_note,             # 変化の 1 行
        describe_priority,               # 言った関心の説明と一日の形の説明を足して返す
    )
    for step in steps:
        payload = await step(ctx)
        if payload is not None:
            return payload
    raise AssertionError("最後の段（describe_priority）は必ず payload を返す")


async def _early_shortcuts(ctx: RunContext) -> PlanPayload | None:
    """問いの形の発話・避けたい語・聞き取りの途中の答えは、プランを組まずに返す（返せたらその payload）。"""
    args, settings, turn = ctx.args, ctx.settings, ctx.turn
    s = settings or get_settings()
    # Place information questions restrict tool selection, but an actual plan_day
    # call keeps the existing planning contract. Topic questions must never start intake.
    if question_not_plan(turn.user_text, turn.lang, include_place=False) and not conditional_consultation(turn.user_text) and not (turn.plan_payload and turn.plan_payload.status == 'ok'):
        turn.question = True
        return turn.latest or turn.plan_payload or PlanPayload(status='no_plan', plan_state=turn.current_state().model_copy(deep=True))
    if not args.avoid and aversion_request(turn.user_text) and has_negative_cue(turn.user_text) and not is_question(turn.user_text):
        args = args.model_copy(update={'avoid': [AvoidArg(tag=tag, evidence=turn.user_text) for tag in mentioned_tags(turn.user_text)]})
    shortcut = await answer_pending_intake(turn, s)
    if shortcut is not None:
        return shortcut
    if turn.intake_question and turn.plan_payload is not None:
        turn.question = True
        return turn.plan_payload
    ctx.args = args
    ctx.s = s
    return None


async def prepare_turn(ctx: RunContext) -> None:
    """このターンの今・データ・前の状態・表示中のプランなどを決める。"""
    s, turn = ctx.s, ctx.turn
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    data = get_planning_data(s)
    prev = turn.current_state()
    if turn.plan_payload is None and not turn.payloads and turn.intake_questions:
        prev.intake = True
        if turn.intake_agent_questions and 'agentq' not in prev.asked:
            prev.asked.append('agentq')
        if turn.intake_voi and "voi" not in prev.asked:
            prev.asked.append("voi")  # Flow marker, like intake_done.
    # 表示中のプラン（status ok）があるときは、日付・時刻は date_text・start_text（明示の語句）からだけ取る
    # （§5.3）。最初のプランと聞き返し（need_date・need_time・day_over）の答えは発話の語句も読む
    asking = turn.plan_payload is not None and turn.plan_payload.status != "ok"
    lang = turn.lang
    shown = turn.latest if turn.latest is not None else turn.plan_payload
    selected_areas = None if stated_destination(turn.user_text, data, lang) else area_change_request(turn.user_text, data)
    ctx.asking = asking
    ctx.data = data
    ctx.lang = lang
    ctx.now = now
    ctx.prev = prev
    ctx.selected_areas = selected_areas
    ctx.shown = shown


async def current_plan_block(state: PlanState, *, now: datetime | None = None,
                             weather: WeatherContext | None = None,
                             settings: Settings | None = None,
                             payload: PlanPayload | None = None, lang: str = "ja") -> str:
    """今のプランの要約。payload（保存済み snapshot の payload）があればそれを要約し、組み直さない
    （§4.3：参加者が見たものと一致させる。天気の再取得で変わらない）。

    payload が無いときだけ state から組み直す（eval の stage2 の抽出評価が使う。/chat は payload を渡す）。
    """
    s = settings or get_settings()
    data = get_planning_data(s)
    if payload is not None:
        return plan_block_text(payload, payload.plan_state, data, lang)
    now = (now or datetime.now(JST)).astimezone(JST)
    if weather is None:
        weather = await fetch_weather_context(settings=s)
    p = plan(state, now, weather, data=data)
    return plan_block_text(p, state, data)
