"""LangGraph によるエージェントループと SSE イベントへの変換（usecases層 / 03編 §3・04編 §2.2）。

グラフ:

    (START) ─(場所の書かれていない質問)→ presearch ─→ agent
    agent ─(tool_calls あり)→ budget_check ─(予算内)→ tools ─→ agent
      │                            └──(枯渇)→ force_answer ─→ agent（ツール無しで回答）
      └─(tool_calls なし)→ END

presearch（placeless.py）: 「トイレはどこ？」のように場所の無い設備・きまりの問いは、候補の場所ごとの
検索をコードが1回の search_knowledge（queries を1本ずつ別に検索してまとめる）として先に実行し、
LLM はツール無しで1回だけ書く。結果が空なら従来どおり LLM に検索させる。

二重予算（03編 §3）: 同一ターンのツール呼び出し **6回** または ツール結果の累積 **12,000字**。
どちらかが尽きたら force_answer で「ここまでの情報で回答」を強制する。
残量は各ツール結果に `budget_remaining` として併記する（tools.py）。

プラン（21編 §7.1・§7.4）: `plan_day` が走ったターンは、組んだプランを SSE `plan` で
`tool_end` より先に送り、続けて**コードが組んだ説明文**（plan_day.plan_answer_text）を流す。
LLM にはプランの説明を書かせない（入れなかった理由の言い換えで誤った。17編 §3.5）。プランだけの
ターンは plan_day のあとに LLM を呼ばずに終える（グラフの tools → END）。
クライアントが `plan_state` を送ったときは、今のプランの要約をシステムプロンプトに足す。
発話がプランと一緒に個別の事実（駐車場・トイレ・料金など）を聞いているときだけ、plan_day の
あとに検索を1回だけ許し、LLM には**その事実の答えだけ**を書かせる。その段落は通常のターンと
同じ照合（check_turn_answer・repair_turn_answer）を通してから、コードの説明文のあとに流す（21編 §17）。

通常のターン（21編 §17）: 本文は従来どおり逐次流し、流し終えてから照合する（言い切り・範囲外の
推測・根拠の無い電話番号／人数／施設名／時期、このターンのツール結果に無い編・見出しの出典）。違反があれば決まった直し方（言い切りは必ず言い換えて
文を残す。根拠の無い記述の文だけ落とす）で直し、それで本文が空になったときだけ LLM の短い書き直し1回
（根拠のある数字・名前を残しているときだけ採る）を挟み、SSE `answer_replace` で差し替える。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import unicodedata
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from app.core.errors import ChokaiError
from app.core.settings import Settings, get_settings
from app.crud.activity_store import get_planning_data
from app.crud.knowledge_store import load_aliases
from app.schemas.chat import (
    AnswerReplaceEvent,
    Citation,
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolEndEvent,
    ToolStartEvent,
)
from app.schemas.plan import PlanPayload, PlanState
from app.usecases import plan_day as plan_day_module
from app.usecases.answer_check import (
    PREF_TOWNS,
    RegionScope,
    TurnCheck,
    TurnSources,
    absence_sentences,
    check_turn_answer,
    describe_violations,
    drop_ungrounded_sentences,
    english_place_vocabulary,
    fact_name_groups,
    fix_citations,
    fix_english_place_names,
    internal_id_table,
    out_of_scope_terms,
    plain_tool_strings,
    repair_absence,
    repair_deterministic,
    replace_internal_ids,
    rewrite_keeps_grounded,
    split_sentences,
    tidy,
)
from app.usecases.answer_display import clean_english_answer, clean_user_wording
from app.usecases.caveats import render_caveats, required_caveats
from app.usecases.contact_check import fix_contacts
from app.usecases.highlights import compute_highlights
from app.usecases.i18n import t
from app.usecases.lang import EN, JA, answer_language, language_block
from app.usecases.llm_pool import endpoint_profile as active_profile
from app.usecases.llm_pool import endpoint_turn
from app.usecases.placeless import (
    _PLAN_REQUEST,
    PRESEARCH_TOP_K,
    PlacelessHint,
    _site_terms,
    asks_back,
    associated_place,
    placeless_hint,
    topic_of,
)
from app.usecases.plan_day import (
    FACT_WORDS,
    PlanTurn,
    asks_fact_beyond_plan,
    bare_recommendation,
    current_plan_block,
    day_shape_request,
    has_question_clause_after_request,
    plan_answer_text,
    strip_change_log,
    unchanged_preference_text,
    wants_plan_first,
)
from app.usecases.prompts import SYSTEM_PROMPT
from app.usecases.question_writer import plan_event_data
from app.usecases.tools import (
    SEARCH_TOOL_NAMES,
    TOOL_ERROR_MESSAGE,
    TOOLS,
    TOOLS_BY_NAME,
    ToolContext,
    recheck_lines,
    recheck_search_hits,
    recheck_topic_terms,
    use_tool_context,
)

logger = logging.getLogger(__name__)


def _filter_tool_args(tool, call):
    """定義が分かるツールだけ、LLM が足した未知の引数を除く。"""
    schema = getattr(tool, "args_schema", None)
    fields = schema.get("properties") if isinstance(schema, dict) else getattr(schema, "model_fields", None)
    if not isinstance(fields, Mapping) or not isinstance(call.get("args"), dict):
        return call
    dropped = call["args"].keys() - fields.keys()
    if dropped:
        logger.info("ツール %s の未知の引数を除去: %s", call.get("name"), sorted(dropped))
        return {**call, "args": {k: v for k, v in call["args"].items() if k in fields}}
    return call

BUDGET_TOOL_MESSAGE = (
    "検索の上限に達したため、この呼び出しは実行されませんでした。追加の検索はできません。"
)
BUDGET_INSTRUCTION = (
    "これ以上の検索はできません。ここまでのツール結果だけを根拠に、出典（編・見出し）を添えて"
    "回答してください。確認できなかった点は「手元の資料では確認できませんでした」と述べ、"
    "推測で補わないでください。検索上限・予算などの内部事情は利用者に説明せず、質問への回答から始めてください。"
)
ERROR_UNREACHABLE = t("error.unreachable")
ERROR_GENERIC = t("error.generic")
# LLM が本文を1文字も返さずに終わったときの定型文（思考モデルが出力枠を推論で使い切る等）。
# 無言で終わると「入ってよいか」等の安全の質問に答えないまま会話が止まるため、必ず何か返す
EMPTY_ANSWER = t("answer.empty")
# 照合で本文がすべて落ちたときの定型文（通常のターン）
NO_GROUNDED_ANSWER = t("answer.no_grounded")
# 日本語でない発話のターン（lang.py）で使う英語版
EMPTY_ANSWER_EN = t("answer.empty", "en")
NO_GROUNDED_ANSWER_EN = t("answer.no_grounded", "en")
BUDGET_INSTRUCTION_EN = (
    "No more searches are possible. Answer in the user's language using only the tool results so far, "
    "with citations (編名 > 見出し). For unconfirmed points, say \"I couldn't confirm this in the materials I have\"; "
    "do not fill gaps with guesses. Do not mention internal search limits or budgets; start with the answer."
)
# 21編 §17: 照合に落ちた本文の書き直し（LLM 1回。温度0・短い出力枠）
REWRITE_INSTRUCTION = (
    "あなたは観光案内の回答の校正係です。下の「回答文」を、「指摘」の箇所だけ直して書き直してください。"
    "指摘の無い文と出典の表記はそのまま残す。新しい事実・数値・電話番号・施設名を足さない。"
    "言い切りは「〜と記載されています」の形にし、一次情報での確認を促す。削るよう指摘された記述は削る。"
    "回答文と同じ言語で書く。書き直した回答文だけを出力する（前置きや説明は書かない）。"
)
POST_PLAN_INSTRUCTION = (
    "これ以上の検索はできません。プランの説明は画面に表示済みなので書かないでください。"
    "聞かれた事実だけを、ここまでの検索結果を根拠に出典（編名 > 見出し）を添えて1〜2文で答えてください。"
    "見つからなければ「手元の資料では確認できませんでした」と書いてください。"
)
# plan_day と同時・以後に実行できる検索（search・grep）の回数（設計書 2026-10-17 §5.3）。3回目は実行せず
# POST_PLAN_INSTRUCTION を返す
POST_PLAN_SEARCH_MAX = 2
# プランと一緒に事実を聞かれたターンで、LLM の段落に混ざったプランの説明（コードが書くので捨てる）
_PLAN_NARRATION = re.compile(r"組みました|組んで|カード|プラン[はをでにの]|見どころ|^\s*(?:午前|午後|昼)は")
_FACT_HINT = re.compile(r"出典|\.md|\d{1,2}編|確認できませんでした")
FACT_NOT_GROUNDED = t("answer.fact_not_grounded")


# 日本語でない発話のターンの、固有名の書き方（fact_audit_r2 §5: S063 は「象潟矢島線」を「Katakai-Yajima line」と
# 作り、S061・S062 は日本語の文の断片を残した）。lang.language_block のあとに足す（固定のプロンプトには入れない）
EN_NAME_RULES = (
    "Names: use the English names above as written. For other Japanese names, romanize only a reading you are "
    "sure of; if unsure, write the Japanese name as it appears in the tool results. Never invent or translate "
    "names. Apart from a name in parentheses, do not put Japanese words or phrases in the answer."
)


def current_date_block(turn=None) -> str:
    from datetime import datetime

    from app.usecases.planning.dates import JST, weekday_ja
    now = getattr(turn, 'now', None) or datetime.now(JST)
    day = now.astimezone(JST).date()
    return f"今日は{day.year}年{day.month}月{day.day}日（{weekday_ja(day)}）（日本時間）"


def english_turn_block(settings: Settings | None = None) -> str:
    return (language_block(settings)
            + '\nFor unconfirmed points, say "I couldn\'t confirm this in the materials I have".\n'
            + EN_NAME_RULES)


_DESCRIPTIVE_CUE = re.compile(
    r"どんな|雰囲気|景色|様子|特徴|魅力|見どころ|おすすめ(?:の|は)|とは|"
    r"what is it like|what's it like|atmosphere|scenery|view|what can (?:we|i) see|highlights",
    re.I,
)
_FACILITY_DETAIL_CUE = re.compile(
    r"予約|料金|電話|営業時間|収容|定員|price|phone|hours|reservation|capacity", re.I,
)


def facility_alias_heads(user_text: str) -> set[str]:
    """対話試験 2026-10-19 E5: 併用案内と事前 grep で同じ施設別名を解決する。"""
    text = unicodedata.normalize("NFKC", user_text).casefold()
    return {head for head, alts in load_aliases().items()
            if any(unicodedata.normalize("NFKC", name).casefold() in text
                   for name in (head, *alts))}


_H_DESCRIPTIVE_CUE = re.compile(
    r"どんな|雰囲気|景色|様子|特徴|魅力|見どころ|what is it like|what's it like|atmosphere|scenery|view", re.I)
_H_PLAN_CUE = re.compile(r"\b(?:plan|itinerary|trip|course)\b", re.I)


def h_shape_head(user_text: str) -> str | None:
    """対話試験 2026-10-19 E5: 単一施設の諸元と描写を聞くH型だけ事前 grep する。"""
    if (_PLAN_REQUEST.search(user_text) or _H_PLAN_CUE.search(user_text)
            or not _FACILITY_DETAIL_CUE.search(user_text)
            or not _H_DESCRIPTIVE_CUE.search(user_text)):
        return None
    heads = facility_alias_heads(user_text)
    return next(iter(heads)) if len(heads) == 1 else None


def tool_combo_hint(user_text: str, tools_so_far: Sequence[str], lang: str) -> str | None:
    """最初のツール結果だけに添える併用の案内（履歴は現在の呼び出しを含む）。"""
    if len(tools_so_far) != 1:
        return None
    if tools_so_far[0] == "grep_knowledge" and _DESCRIPTIVE_CUE.search(user_text):
        return ("Note: use search_knowledge for the descriptive part (atmosphere, scenery)."
                if lang == EN else "※ 雰囲気・景色などの説明は search_knowledge で補えます。")
    if tools_so_far[0] == "search_knowledge" and _FACILITY_DETAIL_CUE.search(user_text):
        if facility_alias_heads(user_text):
            return ("Note: use grep_knowledge for the facility details (reservation, price, phone)."
                    if lang == EN else "※ 予約・料金・電話などの諸元は grep_knowledge で確かめられます。")
    return None


class TurnState(TypedDict, total=False):
    """1ユーザーターンの状態（R10 で確定した4項目＋制御用フラグ）。"""

    messages: Annotated[list[AnyMessage], add_messages]
    tool_call_count: int
    context_chars_used: int
    seen_chunk_ids: list[str]
    forced: bool  # 予算枯渇で「ここまでの情報で回答」を注入済み
    error_tool: str | None  # 直前に例外を出したツール名
    error_streak: int  # 同一ツールの連続例外回数（2でループ打ち切り）
    planned: bool  # plan_day を呼んだ（以後は scope_note を外す。21編 §14）
    plan_end: bool  # plan_day のあと LLM を呼ばずに終える（本文はコードが書く）
    post_plan_searches: int  # plan_day と同時・以後に実行した検索の回数（POST_PLAN_SEARCH_MAX まで。§5.3）
    presearch_queries: list[str]  # 場所の書かれていない質問で、コードが先に検索するクエリ（場所ごと）
    presearched: bool  # 先の検索で結果があった → LLM はツール無しで書くだけ


class ToolFailure(ChokaiError, RuntimeError):
    """同一ツールが2回連続で例外（04編 §5: error で打ち切り）。"""


# ---------------------------------------------------------------------------
# メッセージ変換
# ---------------------------------------------------------------------------


def to_lc_messages(messages: Iterable[Any]) -> list[BaseMessage]:
    """API の {role, content} 列を LangChain メッセージへ（system は受け付けない）。"""
    out: list[BaseMessage] = []
    for m in messages:
        if isinstance(m, BaseMessage):
            out.append(m)
            continue
        role = m["role"] if isinstance(m, dict) else m.role
        content = m["content"] if isinstance(m, dict) else m.content
        if role == "user":
            out.append(HumanMessage(content=content))
        elif role == "assistant":
            out.append(AIMessage(content=content))
        else:  # pragma: no cover - routers 層で 422 にしている
            raise ValueError(f"未対応の role: {role}")
    return out


def build_llm(settings: Settings):
    """vLLM（OpenAI互換）へ接続する ChatModel。LLM を知るのは usecases 層だけ（R11）。"""
    from app.usecases.llm_pool import build_chat_model

    return build_chat_model(settings,
        base_url=active_profile(settings)[1],
        api_key=settings.vllm_api_key,
        model=active_profile(settings)[2],
        temperature=settings.llm_temperature,
        top_p=settings.llm_top_p,
        presence_penalty=settings.llm_presence_penalty,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout_s,
        streaming=True,
        extra_body=llm_extra_body(settings),
    )


def build_rewrite_llm(settings: Settings):
    """照合に落ちた本文の書き直し用（21編 §17。温度0・短い出力枠・流さない）。"""
    from app.usecases.llm_pool import build_chat_model

    return build_chat_model(settings,
        base_url=active_profile(settings)[1],
        api_key=settings.vllm_api_key,
        model=active_profile(settings)[2],
        temperature=0.0,
        max_tokens=settings.answer_rewrite_max_tokens,
        timeout=settings.answer_rewrite_timeout_s,
        streaming=False,
        extra_body=llm_extra_body(settings),
    )


def build_writer_llm(settings: Settings):
    """問いを選び言う短い呼び出し。思考とストリーミングは使わない。"""
    from app.usecases.llm_pool import build_chat_model
    return build_chat_model(settings,
        base_url=active_profile(settings)[1], api_key=settings.vllm_api_key,
        model=active_profile(settings)[2], temperature=settings.question_writer_temperature,
        max_tokens=200, timeout=settings.question_writer_timeout_s, streaming=False,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )


def llm_extra_body(settings: Settings) -> dict:
    """vLLM 固有の生成パラメータ（OpenAI 標準にないもの）。

    `chat_template_kwargs.enable_thinking` は Qwen3 系のチャットテンプレートが解釈する。
    thinking を持たないモデルのテンプレートでは無視されるため、常に送ってよい。
    """
    body: dict[str, Any] = {
        "top_k": settings.llm_top_k,
        "chat_template_kwargs": {"enable_thinking": settings.llm_enable_thinking},
    }
    if settings.llm_enable_thinking and settings.llm_reasoning_effort:
        body["reasoning_effort"] = settings.llm_reasoning_effort
    return body


# ---------------------------------------------------------------------------
# グラフ
# ---------------------------------------------------------------------------


from app.usecases.conversation_memory import (
    activity_hint_known,
    already_said,
    dedupe_confirmation,
    distinct_plan_reply,
    drop_consecutive_repeats,
    drop_recent_sentences,
    drop_repeated_confirmation,
    minimal_ack,
    novel_caveats,
    repeats_recent,
    reply_key,
    small_talk_retry_instruction,
    strip_history_markers,
)
from app.usecases.one_question import keep_first_question
from app.usecases.small_talk import grounded_ack, small_talk_instruction, small_talk_kind

PLAN_TOOL_NAMES = frozenset({'plan_day', 'edit_plan'})
_EDIT_CUES = re.compile(r'増や|減ら|少なく|多く|もっと|いっぱい|たくさん|遅く|早く|出発|帰り|帰着|お昼|昼食|ランチ|外し|入れ|替え|変え|移し|延ば|縮め|\b(?:more|fewer|less|later|earlier|leave|start|back|lunch|add|remove|drop|swap|replace|move|extend)\b', re.I)


_CLAIMS_CHANGE = re.compile(
    r'(?:並べ直|入れ替え|入れ直|組み直|移(?:し|動)|替え|換え|変え|外し|入れ|足し|追加|更新|直し)(?:ます|ました|ますね|ておきます|ておきました)'
    r"|\b(?:I(?:'ll| will|'ve| have)?|Let me)\s+(?:re-?order|re-?arrange|move|swap|replace|remove|add|update|change|put)\b", re.I)


def edit_requested(turn):
    from app.usecases.planning.condition_phrases import condition_only
    if condition_only(turn.user_text) and not plan_day_module.is_question(turn.user_text):
        return False
    from app.usecases.planning.edit_ops import ops_from_text
    from app.usecases.planning.edit_parse import _operation_text, is_plan_question, is_plan_reflection
    if is_plan_question(turn.user_text) or is_plan_reflection(turn.user_text):
        return False
    # 計画62：体力の値の言い直し（「しっかりじゃなくて普通で」）は条件の変更。plan_day が読む（edit_plan の fewer にしない）
    if plan_day_module._named_effort(turn.user_text):
        return False
    from app.usecases.planning.edit_ops import absent_kind_removal, boundary_request
    data = get_planning_data()
    if not turn.ask_only and ((boundary_request(turn.user_text, data) and any(o.op == 'move' for o in ops_from_text(turn.user_text, turn)))
                              or absent_kind_removal(turn.user_text, turn.latest or turn.plan_payload, data)):
        return True
    if not turn.ask_only and any(
            o.kind in ('longer', 'earlier', 'local', 'scenic', 'short_walk', 'water_break') or o.op == 'move'
            for o in ops_from_text(turn.user_text, turn)):
        return True
    if not turn.ask_only and not asks_fact_beyond_plan(turn.user_text) and any(
            o.op in ('fewer', 'more', 'set_start', 'set_end') or (o.op == 'set_lunch' and plan_day_module.lunch_request(turn.user_text))
            for o in ops_from_text(turn.user_text, turn)):
        return True
    if turn.ask_only or plan_day_module.is_question(turn.user_text) or asks_fact_beyond_plan(turn.user_text) or has_question_clause_after_request(turn.user_text):
        return False
    if re.search(r'について|どんな|詳しく|荷物|\b(?:more about|tell me|bags?|luggage)\b', turn.user_text, re.I):
        return False
    return bool(plan_day_module.edit_turn_requested(turn) or day_shape_request(turn.user_text) or _EDIT_CUES.search(_operation_text(turn.user_text))
                or re.search(r'やっぱり.*(?:時|[:：]).*から', turn.user_text))


def _bind_plan_first(llm, tools, name="plan_day"):
    """対話試験 2026-10-19（L2-EN-DATE-003）：OpenAI 互換の名前指定、非対応なら従来束縛。"""
    try:
        return llm.bind_tools(
            tools, tool_choice={"type": "function", "function": {"name": name}},
        )
    except (ValueError, TypeError, NotImplementedError):
        return llm.bind_tools(tools, tool_choice="required")


def build_graph(
    llm=None,
    *,
    settings: Settings | None = None,
    tools: Sequence[Any] | None = None,
    store: Any | None = None,
    system_prompt: str = SYSTEM_PROMPT,
):
    """エージェントループを組み立てる（llm を渡せばテストでモックに差し替えられる）。"""
    settings = settings or get_settings()
    supplied_tools = list(tools if tools is not None else TOOLS)
    tools = [t for t in supplied_tools if t.name != "edit_plan"]
    from app.usecases.plan_edit_tool import edit_plan
    tools_by_name = {t.name: t for t in tools} if tools is not None else TOOLS_BY_NAME
    if "plan_day" in tools_by_name or any(t.name == "edit_plan" for t in supplied_tools):
        tools_by_name["edit_plan"] = edit_plan
    llm = llm if llm is not None else build_llm(settings)
    bound = llm.bind_tools(tools) if tools else llm
    # ターン最初の1回だけツール呼び出しを強制する（05編 §7.1-1）。
    # 「検索せずに事前知識で答え、それらしい出典を書く」失敗をプロンプトでは塞げなかったため、
    # 構造で塞ぐ。挨拶・範囲外は scope_note を選べるので不自然にはならない。
    forced_first = (
        llm.bind_tools(tools, tool_choice="required")
        if tools and settings.force_first_tool_call
        else bound
    )
    # プランのあとに渡すのは検索（search・grep）だけ。回数は POST_PLAN_SEARCH_MAX まで（§5.3。以前は search
    # 1回きり：grep「獅子ヶ鼻湿原」が 01〜03編の行で上限に達し駐車場の行に届かなかったため。2回あれば言い換えられる）
    search_tools = [t for t in tools if t.name in SEARCH_TOOL_NAMES]
    post_plan = llm.bind_tools(search_tools) if search_tools else llm

    def _user_text(config: RunnableConfig | None) -> str:
        turn = (config.get("configurable") or {}).get("plan_turn") if config else None
        return getattr(turn, "user_text", "") or ""

    def _question_turn(config: RunnableConfig | None) -> bool:
        """plan_day を表示中のプランへの質問として扱った（組み直していない。§5.3）。検索して答える。"""
        turn = (config.get("configurable") or {}).get("plan_turn") if config else None
        return bool(getattr(turn, "question", False))

    def _may_search_after_plan(state: TurnState, config: RunnableConfig | None) -> bool:
        """対話試験 2026-10-19 追加ラウンド：plan_day のあとに検索を許すか（POST_PLAN_SEARCH_MAX 回まで。§5.3）。発話が個別の事実を聞いていて、予算が残っている。"""
        return (settings.allow_search_after_plan
                and state.get("post_plan_searches", 0) < POST_PLAN_SEARCH_MAX
                and state.get("tool_call_count", 0) < settings.loop_max_tool_calls
                and state.get("context_chars_used", 0) < settings.turn_budget_chars
                and (asks_fact_beyond_plan(_user_text(config)) or has_question_clause_after_request(_user_text(config))
                     or _question_turn(config)))

    def _model_for(state: TurnState, config: RunnableConfig | None = None):
        if state.get("forced"):  # 予算枯渇後はツール無しで書かせる
            return llm
        if state.get("presearched"):
            # 場所の書かれていない質問: 場所ごとの検索はコードが済ませた。書くだけ（追加の検索で遅くしない）
            return llm
        if state.get("planned"):
            # plan_day のあとはツール無しで短い説明文を書かせる（21編 §14）。ツールを残すと
            # scope_note・plan_day の再呼び出しや検索を挟み、説明文が10〜20秒遅れ、
            # 検索結果の体験名で照合に落ちることがあった（D3 の実測）。
            # ただし発話がプランと一緒に個別の事実を聞いているときは、検索（search・grep）だけを
            # POST_PLAN_SEARCH_MAX 回まで渡す（21編 §17・§5.3。事実を次のターンに回さない）
            return post_plan if _may_search_after_plan(state, config) else llm
        turn = (config.get("configurable") or {}).get("plan_turn") if config else None
        if turn and turn.ask_only:
            if not state.get('tool_call_count', 0) and search_tools and settings.force_first_tool_call:
                return llm.bind_tools(search_tools, tool_choice='required')
            return post_plan
        if turn and plan_day_module.safety_question(turn.user_text):
            if not state.get('tool_call_count', 0) and search_tools:
                return llm.bind_tools(search_tools, tool_choice='required')
            return post_plan
        from app.usecases.forecast import forecast_question
        if turn and forecast_question(turn.user_text) and 'get_forecast' in tools_by_name:
            if not state.get('tool_call_count', 0):
                return _bind_plan_first(llm, [tools_by_name['get_forecast']], 'get_forecast')
            return llm
        shown = bool(turn and turn.plan_payload and turn.plan_payload.status == 'ok')
        active_tools = [*tools, edit_plan] if shown and 'edit_plan' in tools_by_name and not any(t.name == 'edit_plan' for t in tools) else tools
        from app.usecases.pending_reply import (
            default_plan_request,
            new_plan_request,
            pending_plan_allowed,
            plan_intent,
            resume_plan_request,
        )
        from app.usecases.planning.edit_parse import is_plan_question, is_plan_reflection
        # 計画60：プラン無しの曖昧な相談・肯定は聞き取りへ。質問待ちは計画54どおり、
        # 問いへの答え・条件の変更だけを通し、雑談・検索の間もカードを残す
        pending = bool(turn and turn.plan_payload and turn.plan_payload.status.startswith('need_'))
        if turn and (pending or not turn.plan_payload):
            today = (turn.now or plan_day_module.datetime.now(plan_day_module.JST)).date()
            allowed = (pending_plan_allowed(turn.plan_payload, turn.user_text, turn.lang, today, get_planning_data(settings))
                       if pending else (plan_intent(turn.user_text, today)
                                        or default_plan_request(turn.user_text, turn.lang, today)
                                        or resume_plan_request(turn.user_text, turn.prev_assistant, turn.lang)))
            if (plan_day_module.question_not_plan(turn.user_text, turn.lang)
                    and not plan_day_module.conditional_consultation(turn.user_text)):
                allowed = False
            if not allowed:
                ordinary = [tool for tool in tools if tool.name != 'plan_day']
                if not ordinary:
                    return llm
                if not state.get('tool_call_count', 0) and settings.force_first_tool_call:
                    return llm.bind_tools(ordinary, tool_choice='required')
                return llm.bind_tools(ordinary)
        if (turn and not turn.plan_payload and allowed and not state.get("tool_call_count", 0)
                and "plan_day" in tools_by_name):
            return _bind_plan_first(llm, tools)
        if turn and is_plan_reflection(turn.user_text):
            return llm
        if (turn and shown and new_plan_request(turn.user_text) and not state.get("tool_call_count", 0)
                and "plan_day" in tools_by_name):
            return _bind_plan_first(llm, tools)  # 表示中のプランがあっても、新しいプランの相談は plan_day へ
        if pending and not state.get("tool_call_count", 0) and "plan_day" in tools_by_name:
            return _bind_plan_first(llm, tools)  # 問いへの答え・条件の変更（plan_day が読む）
        from app.usecases.pending_reply import info_request, new_plan_request
        if turn and turn.plan_payload and not pending and not new_plan_request(turn.user_text) and (
                is_plan_question(turn.user_text) or info_request(turn.user_text)
                or (plan_day_module.is_question(turn.user_text) and not plan_day_module.recognized_plan_request(turn))):
            # 表示中のプランへの問いは検索だけを渡す。最初の1回は検索を強制する（計画54：強制が無いと
            # 検索せずに「確認できませんでした」と答えた）
            if not state.get("tool_call_count", 0) and search_tools and settings.force_first_tool_call:
                return llm.bind_tools(search_tools, tool_choice="required")
            return post_plan
        if not state.get("tool_call_count", 0):
            if (shown and 'edit_plan' in tools_by_name and edit_requested(turn)
                    and not plan_day_module.normal_plan_readers(turn)):
                return _bind_plan_first(llm, active_tools, 'edit_plan')
            if (turn is not None and turn.plan_payload is not None
                    and turn.plan_payload.status in ("ok", "no_plan")
                    and (plan_day_module.recognized_plan_request(turn) or (
                        turn.plan_payload.question and turn.plan_payload.question.kind == "lunch"
                        and day_shape_request("lunch " + turn.user_text))) and "plan_day" in tools_by_name):
                return _bind_plan_first(llm, tools)
            # 対話試験 2026-10-19（L2-EN-DATE-003）：表示済みプランでは判定しない。
            if (turn is not None and turn.plan_payload is None
                    and "plan_day" in tools_by_name and (wants_plan_first(turn.user_text) or bare_recommendation(turn.user_text))):
                return _bind_plan_first(llm, tools)
            if shown:
                return llm.bind_tools(active_tools, tool_choice="required") if settings.force_first_tool_call else llm.bind_tools(active_tools)
            return forced_first
        return llm.bind_tools(active_tools) if shown else bound

    def _system(conf: dict, state: TurnState, may_search: bool = False) -> str:
        # 21編 §7.1: 今のプランの要約（600字以内）をシステムプロンプトの末尾に足す
        # 場所の書かれていない設備・きまりの問いへの指示（placeless.py）はプランの要約のあと
        hint = conf.get("placeless")
        place_hint = (hint.block(presearched=bool(state.get("presearched")), may_search=may_search)
                      if hint is not None else None)
        # 日本語でない発話のターンは、答えの言語と地名の英語表記の指示を最後に（lang.py）
        extra = [b for b in (current_date_block(conf.get("plan_turn")), conf.get("plan_block"), place_hint, conf.get("lang_block")) if b]
        return "\n\n".join([system_prompt, *extra])

    async def agent(state: TurnState, config: RunnableConfig) -> dict:
        conf = (config.get("configurable") or {}) if config else {}
        messages = [SystemMessage(content=_system(conf, state)), *state["messages"]]
        reply = await _model_for(state, config).ainvoke(messages, config)
        if state.get("presearched") and not state.get("forced") and _unanswered(
                reply, settings.stream_token_grace_chars):
            # 先の検索のあとのツール無しの生成が空だった（実測 S023・S052: Qwen がツール無しの生成で
            # 検索を呼ぼうとし、tool_call の文字列だけ・思考だけを出して本文が空になった）。
            # 通常の流れ（ツールあり）で1回だけ生成し直す。以後は presearched を外す
            logger.warning("placeless: 先の検索のあとの本文が空だった（ツールありで生成し直す）")
            messages = [SystemMessage(content=_system(conf, state, may_search=True)), *state["messages"]]
            reply = await bound.ainvoke(messages, config)
            return {"messages": [reply], "presearched": False}
        return {"messages": [reply]}

    def route_agent(state: TurnState) -> str:
        last = state["messages"][-1]
        return "budget_check" if getattr(last, "tool_calls", None) else END

    async def budget_check(state: TurnState) -> dict:
        return {}

    def route_budget(state: TurnState) -> str:
        """二重予算（03編 §3）。呼び出し回数・累積文字数のどちらかが尽きたら強制回答へ。"""
        if state.get("tool_call_count", 0) >= settings.loop_max_tool_calls:
            return "force_answer"
        if state.get("context_chars_used", 0) >= settings.turn_budget_chars:
            return "force_answer"
        return "tools"

    async def presearch(state: TurnState, config: RunnableConfig) -> dict:
        """場所の書かれていない質問（placeless.py）: 候補の場所ごとの検索を、コードが1回の
        search_knowledge として先に実行する（queries を1本ずつ別に検索してまとめる）。

        LLM が場所ごとに検索を呼ぶと、ツール呼び出しの生成＋大きな結果を読む生成が重なり
        1ターン約25〜55秒かかった。ここで済ませれば LLM の生成は答えの1回だけになる。
        ツールは通常の経路（tool.ainvoke）で呼ぶので、SSE の tool_start／tool_end も普段どおり出る。
        結果が空・失敗なら何も足さず、従来どおり LLM に検索させる。
        """
        # 対話試験 2026-10-19 E5: 通常の実行経路で記録し、描写用のツールは残す。
        head = h_shape_head(_user_text(config))
        if head and "grep_knowledge" in tools_by_name and not state.get("planned"):
            call = {"name": "grep_knowledge", "args": {"pattern": head},
                    "id": "presearch_grep_1", "type": "tool_call"}
            request = AIMessage(content="", tool_calls=[call])
            result = await run_tools({**state, "messages": [*state["messages"], request]}, config)
            return {**result, "messages": [request, *result["messages"]]}
        queries = list(state.get("presearch_queries") or [])
        tool = tools_by_name.get("search_knowledge")
        if not queries or tool is None:
            return {}
        call = {"name": "search_knowledge", "args": {"queries": queries}, "id": "presearch_1",
                "type": "tool_call"}
        ctx = ToolContext(
            settings=settings, store=store, seen_chunk_ids=set(state.get("seen_chunk_ids") or []),
            tool_call_count=1, context_chars_used=state.get("context_chars_used", 0),
            plan_turn=(config.get("configurable") or {}).get("plan_turn") if config else None,
            per_query_top_k=PRESEARCH_TOP_K,
        )
        try:
            with use_tool_context(ctx):
                message = await tool.ainvoke(call, config)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 先の検索に失敗しても従来の流れで続ける
            logger.exception("placeless: 先の検索に失敗した")
            return {}
        content = str(getattr(message, "content", message))
        try:
            hits = (json.loads(content) or {}).get("hits") or []
        except (json.JSONDecodeError, TypeError, AttributeError):
            hits = []
        if not hits:
            logger.info("placeless: 先の検索で何も当たらなかった（LLM に検索させる）")
            return {}
        if not isinstance(message, ToolMessage):
            message = ToolMessage(content=content, tool_call_id=call["id"], name=call["name"])
        return {
            "messages": [AIMessage(content="", tool_calls=[call]), message],
            "tool_call_count": 1,
            "context_chars_used": ctx.context_chars_used + len(content),
            "seen_chunk_ids": sorted(ctx.seen_chunk_ids),
            "presearched": True,
        }

    async def force_answer(state: TurnState, config: RunnableConfig) -> dict:
        """予算枯渇。保留中のツール呼び出しを未実行として閉じ、回答を指示する。"""
        conf = (config.get("configurable") or {}) if config else {}
        last = state["messages"][-1]
        out: list[BaseMessage] = [
            ToolMessage(
                content=BUDGET_TOOL_MESSAGE, tool_call_id=call["id"], name=call["name"]
            )
            for call in getattr(last, "tool_calls", [])
        ]
        out.append(HumanMessage(content=budget_instruction(conf.get("lang", JA))))
        return {"messages": out, "forced": True}

    async def run_tools(state: TurnState, config: RunnableConfig) -> dict:
        """対話試験 2026-10-19（L2-JA-PREF-002）：同じバッチの重複と plan_day の多重実行を防ぐ。"""
        last = state["messages"][-1]
        ctx = ToolContext(
            settings=settings,
            store=store,
            seen_chunk_ids=set(state.get("seen_chunk_ids") or []),
            tool_call_count=state.get("tool_call_count", 0),
            context_chars_used=state.get("context_chars_used", 0),
            plan_turn=(config.get("configurable") or {}).get("plan_turn") if config else None,
        )
        error_tool = state.get("error_tool")
        error_streak = state.get("error_streak", 0)
        planning = state.get("planned", False) or any(c["name"] in PLAN_TOOL_NAMES for c in last.tool_calls)
        post_plan_searches = state.get("post_plan_searches", 0)
        text = getattr(ctx.plan_turn, "user_text", "") or ""
        conf = (config.get("configurable") or {}) if config else {}
        # 同じ生成で併用済み・プランありの場合も案内は不要。履歴の過去ターンは数えない。
        batch_names = {c["name"] for c in last.tool_calls}
        combo_hint = None
        if not planning and not ctx.tool_call_count and not SEARCH_TOOL_NAMES <= batch_names:
            combo_hint = tool_combo_hint(
                text, [last.tool_calls[0]["name"]], conf.get("lang", answer_language(text)))
        fact = asks_fact_beyond_plan(text) or has_question_clause_after_request(text)
        out_by_id: dict[int, BaseMessage] = {}
        seen_calls: set[tuple[str, str]] = set()
        plan_seen = False
        calls = []
        for idx, call in enumerate(last.tool_calls):
            key = (call["name"], json.dumps(call["args"], sort_keys=True,
                                            ensure_ascii=False, separators=(",", ":")))
            reason = None
            if call["name"] in PLAN_TOOL_NAMES and plan_seen:
                reason = "同じターンで plan_day は1回だけ"
            elif key in seen_calls:
                reason = "同じバッチの重複呼び出しは省略しました"
            if reason is not None:
                out_by_id[idx] = ToolMessage(
                    content=reason, tool_call_id=call["id"], name=call["name"])
                continue
            seen_calls.add(key)
            plan_seen = plan_seen or call["name"] in PLAN_TOOL_NAMES
            calls.append((idx, call))
        if out_by_id:
            logger.debug("同じバッチのツール呼び出しを %d 件省略", len(out_by_id))
        # plan_day を同じ生成の検索より先に実行する（plan イベントを先に出す。21編 §7.1）
        calls.sort(key=lambda ic: ic[1]["name"] not in PLAN_TOOL_NAMES)
        with use_tool_context(ctx):
            for idx, call in calls:
                if planning and call["name"] in SEARCH_TOOL_NAMES:
                    # plan_day と同時・以後の検索は、事実を聞かれたときの search・grep を
                    # POST_PLAN_SEARCH_MAX 回まで（21編 §17・設計書 2026-10-17 §5.3）。超えた分は実行せず
                    # POST_PLAN_INSTRUCTION を返す（書くことを明示する）
                    # 質問のターン（plan_day が turn.question を立てた）も事実の問いとして検索を許す
                    if not (settings.allow_search_after_plan and (fact or getattr(ctx.plan_turn, "question", False))):
                        out_by_id[idx] = ToolMessage(
                            content='{"skipped": true}', tool_call_id=call["id"], name=call["name"])
                        continue
                    if post_plan_searches >= POST_PLAN_SEARCH_MAX:
                        out_by_id[idx] = ToolMessage(
                            content=json.dumps({"skipped": True, "instruction": POST_PLAN_INSTRUCTION},
                                               ensure_ascii=False),
                            tool_call_id=call["id"], name=call["name"])
                        continue
                    post_plan_searches += 1
                tool = tools_by_name.get(call["name"])
                if tool is None:
                    out_by_id[idx] = ToolMessage(
                        content=f"未知のツールです: {call['name']}",
                        tool_call_id=call["id"],
                        name=call["name"],
                        status="error",
                    )
                    continue
                if call["name"] == "scope_note" and (
                        state.get("planned") or any(c["name"] in PLAN_TOOL_NAMES for c in last.tool_calls)):
                    # plan_day のあと（同時も含む）の scope_note は意味が無い。定義から外しても
                    # モデルが名前を出すことがあった（D3 の実測）ので、実行せず閉じる
                    out_by_id[idx] = ToolMessage(content='{"skipped": true}', tool_call_id=call["id"],
                                                        name=call["name"])
                    continue
                ctx.tool_call_count += 1  # 実行分だけ数える。2回目以降は top_k を縮小（03編 §3）
                failures = len(ctx.errors)
                try:
                    message = await tool.ainvoke(_filter_tool_args(tool, call), config)
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001 - ツール側で拾えなかった異常（04編 §5）
                    logger.exception("ツール実行に失敗: %s", call["name"])
                    ctx.errors.append(call["name"])
                    message = ToolMessage(
                        content=TOOL_ERROR_MESSAGE,
                        tool_call_id=call["id"],
                        name=call["name"],
                        status="error",
                    )
                if idx == 0 and combo_hint and len(ctx.errors) == failures:
                    message = message.model_copy(update={"content": str(message.content) + "\n" + combo_hint})
                ctx.context_chars_used += len(str(message.content))
                out_by_id[idx] = message
                if len(ctx.errors) > failures:
                    # 同一ツールが2連続で失敗したらターンを打ち切る（04編 §5）
                    error_streak = error_streak + 1 if error_tool == call["name"] else 1
                    error_tool = call["name"]
                    if error_streak >= 2:
                        raise ToolFailure(call["name"])
                else:
                    error_tool, error_streak = None, 0
        out = [out_by_id[i] for i in range(len(last.tool_calls)) if i in out_by_id]
        # プランだけのターンは LLM を呼ばずに終える（説明文はコードが書く）。事実も聞かれたターンは
        # 検索1回とその答えの段落のために LLM へ戻す。plan_day が失敗した（プランが無い）ときも戻す
        plan_end = bool(plan_seen and ctx.plan_turn is not None and ctx.plan_turn.latest is not None
                        and not getattr(ctx.plan_turn, "question", False)
                        and not fact)
        if (planning and post_plan_searches > state.get("post_plan_searches", 0)
                and post_plan_searches >= POST_PLAN_SEARCH_MAX):
            # 検索はこれで最後。ツールの無い生成でツールを呼ぼうとして本文が空になった（実測）ので、
            # 書くことを明示する（force_answer と同じ形）
            out.append(HumanMessage(content=POST_PLAN_INSTRUCTION))
        return {
            "messages": out,
            "tool_call_count": ctx.tool_call_count,
            "context_chars_used": ctx.context_chars_used,
            "seen_chunk_ids": sorted(ctx.seen_chunk_ids),
            "error_tool": error_tool,
            "error_streak": error_streak,
            "planned": planning,
            "post_plan_searches": post_plan_searches,
            "plan_end": plan_end,
        }

    graph = StateGraph(TurnState)
    graph.add_node("agent", agent)
    graph.add_node("budget_check", budget_check)
    graph.add_node("tools", run_tools)
    graph.add_node("force_answer", force_answer)
    graph.add_node("presearch", presearch)
    def route_start(state: TurnState, config: RunnableConfig) -> str:
        return "presearch" if (state.get("presearch_queries") or h_shape_head(_user_text(config))) else "agent"

    graph.add_conditional_edges(START, route_start,
                                {"presearch": "presearch", "agent": "agent"})
    graph.add_edge("presearch", "agent")
    graph.add_conditional_edges("agent", route_agent, {"budget_check": "budget_check", END: END})
    graph.add_conditional_edges(
        "budget_check", route_budget, {"tools": "tools", "force_answer": "force_answer"}
    )
    graph.add_conditional_edges("tools", lambda st: END if st.get("plan_end") else "agent",
                                {"agent": "agent", END: END})
    graph.add_edge("force_answer", "agent")
    return graph.compile()


def budget_instruction(lang: str = JA) -> str:
    return BUDGET_INSTRUCTION_EN if lang == EN else BUDGET_INSTRUCTION


def initial_state(messages: Iterable[Any], presearch_queries: Sequence[str] = ()) -> TurnState:
    return {
        "presearch_queries": list(presearch_queries),
        "presearched": False,
        "messages": to_lc_messages(messages),
        "tool_call_count": 0,
        "context_chars_used": 0,
        "seen_chunk_ids": [],
        "forced": False,
        "error_tool": None,
        "error_streak": 0,
        "planned": False,
        "post_plan_searches": 0,
        "plan_end": False,
    }


# ---------------------------------------------------------------------------
# 応答トークンの取り出し（04編 §2.2: 最終応答のみを流す）
# ---------------------------------------------------------------------------

_THINK_OPEN = "<think>"
_THINK_CLOSE = "</think>"
# 05編 §2.2.1: モデルが `<tool_call>` 開始タグを欠いた出力をすると、vLLM の hermes パーサーが
# 拾えず tool_call の JSON が本文として流れる（50ターンに1回未満）。猶予窓の中で見つけて捨てる
_TOOL_CALL_LEAK = re.compile(r'\{\s*"name"\s*:|</tool_call>')


def _unanswered(reply: Any, grace_chars: int) -> bool:
    """生成が本文を流さずに終わったか（ツール呼び出し・思考だけ・本文へ漏れた tool_call）。

    AnswerStreamer と同じ基準: 猶予窓の中で tool_call が漏れた生成は1文字も流れていない。
    """
    if getattr(reply, "tool_calls", None):
        return True
    text = str(getattr(reply, "content", "") or "")
    text = re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S)
    leak = _TOOL_CALL_LEAK.search(text)
    tag = text.find("<tool_call>")
    cut = min([p for p in (leak.start() if leak else -1, tag) if p >= 0], default=-1)
    if cut >= 0 and len(text[:cut]) < grace_chars:
        return True
    return not text.strip()


def _split_partial_tag(text: str, tag: str) -> tuple[str, str]:
    """末尾がタグの前半かもしれない場合、その分を保留に回す。"""
    for keep in range(min(len(tag) - 1, len(text)), 0, -1):
        if text.endswith(tag[:keep]):
            return text[:-keep], text[-keep:]
    return text, ""


@dataclass
class _RunStream:
    """モデル1回の生成の状態。"""

    buffer: str = ""  # 猶予窓に溜めている本文
    pending: str = ""  # thinking タグの途中かもしれない未確定文字列
    committed: bool = False  # 猶予窓を抜け、逐次送出に移った
    suppressed: bool = False  # ツール引数生成だった → 本文を流さない
    in_think: bool = False


class AnswerStreamer:
    """`on_chat_model_stream` から「最終応答の本文だけ」を取り出す。

    ツール呼び出しの生成では本文を1文字も流さないため、生成の先頭 `grace_chars` 字は
    保留する。その間に tool_call が現れたらその生成は丸ごと破棄する（04編 §2.2）。
    `reasoning_content` は `chunk.text` に含まれないため自然に無視され、
    `<think>…</think>` が本文に混ざる構成向けにタグ内も落とす。
    """

    def __init__(self, grace_chars: int = 48):
        self.grace_chars = grace_chars
        self._runs: dict[str, _RunStream] = {}
        self._withheld: dict[str, str] = {}  # tool_call が現れて捨てた、猶予窓に溜まっていた本文

    def withheld(self, run_id: str) -> str:
        """その生成で tool_call が現れたときに猶予窓から捨てた本文（流していない分）。取り出すと消える。

        plan_day を呼んだ生成の前に書かれた事実の答えを残すため（設計書 2026-10-18 §4.2）。
        """
        return self._withheld.pop(run_id, "")

    def _run(self, run_id: str) -> _RunStream:
        return self._runs.setdefault(run_id, _RunStream())

    def feed(self, run_id: str, chunk: Any) -> list[str]:
        run = self._run(run_id)
        if getattr(chunk, "tool_call_chunks", None) or getattr(chunk, "tool_calls", None):
            if not run.suppressed:
                tail = run.buffer + ("" if run.in_think else run.pending)
                if tail:
                    self._withheld[run_id] = tail
            run.suppressed = True
            run.buffer = run.pending = ""
        if run.suppressed:
            return []
        text = self._strip_think(run, getattr(chunk, "text", "") or "")
        if not text:
            return []
        if run.committed:
            return [text]
        run.buffer += text
        if _TOOL_CALL_LEAK.search(run.buffer):  # 本文へ漏れた tool_call は送らない
            run.suppressed = True
            run.buffer = run.pending = ""
            return []
        if len(run.buffer) >= self.grace_chars:
            run.committed, out, run.buffer = True, run.buffer, ""
            return [out]
        return []

    def close(self, run_id: str) -> list[str]:
        run = self._runs.pop(run_id, None)
        if run is None or run.suppressed:
            return []
        tail = run.buffer + ("" if run.in_think else run.pending)
        if tail and not run.committed and _TOOL_CALL_LEAK.search(tail):
            return []
        return [tail] if tail else []

    def _strip_think(self, run: _RunStream, text: str) -> str:
        run.pending += text
        out = ""
        while run.pending:
            if run.in_think:
                i = run.pending.find(_THINK_CLOSE)
                if i < 0:
                    _, run.pending = _split_partial_tag(run.pending, _THINK_CLOSE)
                    break
                run.pending = run.pending[i + len(_THINK_CLOSE):]
                run.in_think = False
                continue
            i = run.pending.find(_THINK_OPEN)
            if i < 0:
                safe, run.pending = _split_partial_tag(run.pending, _THINK_OPEN)
                out += safe
                break
            out += run.pending[:i]
            run.pending = run.pending[i + len(_THINK_OPEN):]
            run.in_think = True
        return out


# ---------------------------------------------------------------------------
# ツール結果 → tool_end / citations
# ---------------------------------------------------------------------------


def _tool_output_text(output: Any) -> str:
    if isinstance(output, ToolMessage):
        return str(output.content)
    if isinstance(output, str):
        return output
    return ""


@dataclass
class _ToolTrace:
    """ターン内でツールが返した出典（citations の材料）。"""

    pairs: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    def add(self, doc: str, heading_path: Sequence[str]) -> None:
        key = (doc, tuple(heading_path))
        if key not in self.pairs:
            self.pairs.append(key)


def summarize_tool_output(tool: str, run_id: str, output: Any, elapsed_ms: int,
                          trace: _ToolTrace | None = None) -> ToolEndEvent:
    """ツール戻り値（JSON文字列）から tool_end のフィールドを作る（04編 §4.5-3）。"""
    event = ToolEndEvent(id=run_id, tool=tool, elapsed_ms=elapsed_ms)
    try:
        payload = json.loads(_tool_output_text(output))
    except (json.JSONDecodeError, TypeError):
        event.no_hit = True
        return event
    if not isinstance(payload, dict):
        event.no_hit = True
        return event

    items = payload.get("hits")
    if items is None:
        items = payload.get("matches") or []
        event.total_matches = payload.get("total_matches", 0)
        event.expanded_from = payload.get("expanded_from")
        event.no_hit = not items
    else:
        event.no_hit = bool(payload.get("no_hit")) or not items
        scores = [h["score"] for h in items if isinstance(h.get("score"), (int, float))]
        event.top_score = max(scores) if scores else None
    event.hit_count = len(items)
    docs: list[str] = []
    for item in items:
        doc = item.get("doc")
        if not doc:
            continue
        if doc not in docs:
            docs.append(doc)
        if trace is not None:
            trace.add(doc, item.get("heading_path") or [])
    event.docs = docs
    return event


def _doc_mentioned(answer: str, doc: str) -> bool:
    """応答本文がその編に言及しているか（ファイル名・編名・「NN編」のいずれか）。"""
    if doc in answer:
        return True
    stem = doc.removesuffix(".md")
    number, _, title = stem.partition("_")
    if title and title in answer:
        return True
    if number.isdigit():
        forms = {f"{number}編", f"第{number}編", f"{int(number)}編", f"第{int(number)}編"}
        return any(f in answer for f in forms)
    return False


def extract_citations(answer: str, trace: _ToolTrace, per_doc_limit: int = 5) -> list[Citation]:
    """「ツール結果の doc 集合 ∩ 本文中の編名マッチ」の機械抽出（04編 §4.5-4）。

    見出しまで本文に現れていればそれを、編名だけなら**その編の最上位ヒット**を出典にする
    （全ヒットを並べると「未確認・要検証事項」のような無関係な見出しが混ざるため）。
    """
    by_doc: dict[str, list[tuple[str, ...]]] = {}
    for doc, heading in trace.pairs:  # ヒット順（スコア降順）を保つ
        by_doc.setdefault(doc, []).append(heading)
    out: list[Citation] = []
    for doc, headings in by_doc.items():
        if not _doc_mentioned(answer, doc):
            continue
        named = [h for h in headings if h and any(part and part in answer for part in h)]
        for heading in (named[:per_doc_limit] or headings[:1]):
            out.append(Citation(doc=doc, heading_path=list(heading)))
    return out


# ---------------------------------------------------------------------------
# SSE ストリーム
# ---------------------------------------------------------------------------


def _event(name: str, model: Any) -> dict:
    return {"event": name, "data": model.model_dump(exclude_none=True)}


def _tool_start_event(run_id: str, tool: str, args: Any, *, presearch: bool = False) -> ToolStartEvent:
    args = args if isinstance(args, dict) else {}
    queries = args.get("queries")
    pattern = args.get("pattern")
    if tool in PLAN_TOOL_NAMES:
        label = "プランを組んでいます"
    elif queries:
        label = "鳥海の情報を探しています: " + " / ".join(str(q) for q in queries)
    elif pattern:
        label = f"表記で検索中: {pattern}"
    elif tool == "scope_note":
        label = "ご案内できる範囲かを確かめています"
    else:
        label = "検索中"
    return ToolStartEvent(
        id=run_id,
        tool=tool,
        label=label,
        queries=[str(q) for q in queries] if queries else None,
        pattern=str(pattern) if pattern else None,
        presearch=presearch,
        out_of_scope=tool == "scope_note" and bool(re.search(
            r"無関係|関係な|範囲外|関連(?:が)?な|unrelated|out of scope|not related|irrelevant", str(args.get("reason") or ""), re.I)),
    )


def _chat_plan_text(payload, turn, settings):
    outside = next((d.text for d in (getattr(payload, 'decisions', None) or []) if d.key == 'out_of_area_origin'), None)
    if outside:
        return outside
    from app.usecases.planning.peak import append_answer
    text = _base_chat_plan_text(payload, turn, settings)
    return append_answer(text, payload, turn.plan_payload, get_planning_data(settings), turn.lang)


def _base_chat_plan_text(payload, turn, settings):
    from app.usecases.planning.edit_ops import ops_from_text, unchanged_time_reply
    time_ack = unchanged_time_reply(turn.plan_payload, payload, ops_from_text(turn.user_text, turn), turn.lang)
    if time_ack:
        return time_ack
    text = _raw_chat_plan_text(payload, turn, settings)
    if payload.status == 'no_plan':
        # Keep the actual failure and verified recovery visible on every turn.
        # A previous question or an edit record must not replace this narration.
        if turn.user_text and turn.plan_payload and turn.plan_payload.status == 'no_plan':
            recovery = next((d.text for d in payload.decisions if d.key == 'no_plan_recovery'), '')
            if recovery:
                # Tie the failure to this request instead of repeating the previous
                # full narration and the unrelated winter-road footnote.
                if turn.lang == 'en':
                    text = f'With “{turn.user_text}”, ' + recovery[:1].lower() + recovery[1:]
                else:
                    text = f'「{turn.user_text}」で考えても、' + recovery.replace('。ほかの地域なら', 'が、ほかの地域なら', 1)
            else:
                text = (f'With “{turn.user_text}”: ' if turn.lang == 'en' else f'「{turn.user_text}」というご希望ですね。') + text
        return text

    from app.usecases.conversation_memory import omit_repeated_pending_question
    text = omit_repeated_pending_question(text, payload, turn.prev_assistant, turn.lang)
    before = turn.plan_payload
    changed = bool(before and (before.date != payload.date or before.slots != payload.slots))
    text = strip_history_markers(text, turn.lang, changed=changed)
    if payload.question is not None and payload.question.kind == 'edit':
        # 計画54：延ばす・替えるの案（ボタン）を添えた返事は、同じ文でも消さない（案の説明が要る）。
        # 直前と同じなら「さきほどと同じで、」と前置きして、同じ返事の繰り返しに見えないようにする
        from app.usecases.conversation_memory import _plain, reply_key
        if reply_key(text) and reply_key(text) == reply_key(_plain(turn.prev_assistant or '')):
            text = ('As before, ' + text[:1].lower() + text[1:]) if turn.lang == 'en' else 'さきほどと同じで、' + text
        return text
    if payload.status == 'ok':
        # 計画71：行程が無い（組めなかった・聞き返し）ときに「行程はこのままです」と言わない
        text = distinct_plan_reply(text, getattr(turn, 'recent_assistant', []), turn.lang, changed=changed)
    if before is not None and before.status == 'ok' and payload.status == 'ok':
        # 計画54：直しの返事で直前と同じ一文（「お昼は…のままです」・同じ断りの並べ替え）を繰り返さない
        from app.usecases.conversation_memory import _plain
        trimmed = drop_consecutive_repeats(text, _plain(turn.prev_assistant or ''))
        text = trimmed or (text if changed else already_said(turn.lang))
    return text


def _raw_chat_plan_text(payload, turn, settings):
    """Add the values acknowledgement to a completed plan's first reply."""
    data = get_planning_data(settings)
    def distinct_edit_reply(text, previous, lang):
        before = turn.plan_payload
        changed = bool(before and (before.date != payload.date or before.slots != payload.slots))
        return distinct_plan_reply(text, getattr(turn, 'recent_assistant', []) or [previous], lang, changed=changed)
    stale = bool(turn.plan_payload is not None and turn.plan_payload.edit_result == payload.edit_result)
    if payload.status == 'ok' and payload.edit_result and payload.edit_result.get('reply') and not stale:
        # 計画54：前のターンの直しの記録が残ったままのプラン（組み直さずに返った）では、前の返事を繰り返さない
        return distinct_edit_reply(strip_change_log(payload.edit_result['reply'], turn.lang) or payload.edit_result['reply'], turn.prev_assistant, turn.lang)
    before = turn.plan_payload
    if (before and before.status == payload.status == 'ok'
            and before.date == payload.date
            and before.plan_state.conditions.party_size.value == payload.plan_state.conditions.party_size.value
            and before.plan_state.origin == payload.plan_state.origin
            and not payload.suggest_new_conversation):
        from app.usecases.planning.edit_ops import compact_edit_reply
        from app.usecases.planning.edits import describe_change
        # 計画52：好みの経路の変更の記録（「温泉・ひと休みを多めにしました（プランは変わりませんでした）」）は
        # 会話に出さない。消して何も残らなければ、行程の差分か、変わらなかったことを短く言う
        text = strip_change_log(payload.change_note or '', turn.lang)
        if text:
            # 計画57：条件の文のあとに、替えた点を括弧なしの文で、同じだったときは理由を続ける
            from app.usecases.plan_day import _kept_reason
            text = re.sub(r"、(?=[（(])", "", text)
            text = re.sub(r"[（]((?:午前|午後|昼食|お昼|プラン|「|順番|時刻).*(?:替えました|入れました|外しました|調整しました))[）]$", r"。\1。", text)
            text = re.sub(r" \(((?:Changed|Replaced|Added|Removed|Updated) .*)\)$", r". \1.", text)
            text = _kept_reason(text, payload, turn.lang)
        if not text:
            same = [(s.activity_id, s.start) for s in before.slots] == [(s.activity_id, s.start) for s in payload.slots]
            text = unchanged_preference_text(before, data, turn.lang) if same else describe_change(before, payload, data, turn.lang)
        return distinct_edit_reply(compact_edit_reply(text, turn.lang), turn.prev_assistant, turn.lang)
    text = plan_answer_text(payload, turn.user_text, data, turn.lang,
                            first_ok=turn.plan_payload is None or turn.plan_payload.status != "ok", previous=turn.plan_payload)
    if turn.edit is not None and turn.edit.payload is payload:
        return distinct_edit_reply(text, turn.prev_assistant, turn.lang)  # 直しのターンは直しの文だけ（価値の受け答え・前提の1行を重ねない）
    if payload.status == "ok" and payload.plan_state.intake:
        from app.usecases.planning.intake import values_ack
        before = turn.plan_payload.plan_state if turn.plan_payload else turn.plan_state or PlanState()
        ack = values_ack(before, payload.plan_state, data, turn.lang)
        if ack and reply_key(ack) not in reply_key(text):
            text = ack + (" " if turn.lang == "en" else "") + text
    from app.usecases.planning.intake import first_premise
    before = turn.plan_payload.plan_state if turn.plan_payload else turn.plan_state or PlanState()
    premise = first_premise(payload, before, data, turn.lang)
    if premise:
        text = premise + (" " if turn.lang == "en" else "") + text
    if payload.safety_lead:
        text = payload.safety_lead + (" " if turn.lang == "en" else "") + text.replace(payload.safety_lead, "").lstrip()
    return text


def _plan_tool_end(run_id: str, payload: Any, elapsed_ms: int) -> ToolEndEvent:
    """plan_day の tool_end（hit_count＝体験を置いた枠の数、no_hit＝プランが無い）。"""
    if payload is None:
        return ToolEndEvent(id=run_id, tool="plan_day", no_hit=True, elapsed_ms=elapsed_ms)
    n = sum(1 for s in payload.slots if s.activity_id)
    return ToolEndEvent(id=run_id, tool="plan_day", hit_count=n, no_hit=n == 0, elapsed_ms=elapsed_ms)


async def _placeless_hint(turn: PlanTurn, messages: Sequence[Any], settings: Settings) -> PlacelessHint | None:
    """場所の書かれていない設備・きまりの問いなら指示を作る（表示中のプランがあればその場所）。

    表示中のプランは保存済み snapshot の payload（§4.3）。組み直さないので気象も取りに行かない。
    """
    texts = [m["content"] if isinstance(m, dict) else m.content for m in messages]
    try:
        payload = turn.plan_payload if topic_of(turn.user_text) is not None else None
        return placeless_hint(turn.user_text, texts[:-1], payload=payload, settings=settings)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 指示が作れなくても会話は続ける
        logger.exception("placeless: 指示を作れなかった")
        return None


def _last_user_text(messages: Iterable[Any]) -> str:
    text = ""
    for m in messages:
        # LangChain の HumanMessage（role ではなく type="human"）も受ける
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None) or (
            "user" if getattr(m, "type", None) == "human" else None)
        if role == "user":
            content = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
            text = content if isinstance(content, str) else ""
    return text


# ---------------------------------------------------------------------------
# 問いの対象の場所（地域の取り違えの照合・「無い」の裏取りの絞り込み）
# ---------------------------------------------------------------------------
# 県をまたぐ場所（山頂・ブルーライン）は県を決めない
_CROSS_PREF_ZONES = {"summit"}
_CROSS_PREF_NAMES = ("ブルーライン",)
_BARE_PREF_WORDS = {"秋田", "山形"}  # 「秋田駅」「山形新幹線」のように場所の県を表さないことが多い


def _site_term_map(data) -> list[tuple[Any, set[str]]]:
    groups = fact_name_groups(data)
    return [(site, _site_terms(site.name, groups)) for site in data.sites.values()]


def subject_sites(user_text: str, data, settings: Settings | None = None) -> list[Any]:
    """発話が名指しした場所（data.sites）。名前が無ければ、ほぼ1か所の話にしか出ない語の場所（associated_place）。"""
    t = unicodedata.normalize("NFKC", user_text or "")
    found = [site for site, terms in _site_term_map(data) if any(term in t for term in terms)]
    if found:
        return found
    try:
        short = associated_place(user_text, data, settings=settings)
    except Exception:  # noqa: BLE001 - 見つからなければ場所なし
        logger.exception("subject_sites: associated_place に失敗した")
        short = None
    if not short:
        return []
    return [site for site in data.sites.values() if short in unicodedata.normalize("NFKC", site.name)][:1]


def region_scope(user_text: str, data, settings: Settings | None = None) -> RegionScope | None:
    """問いの対象の場所の県（1つに決まるときだけ）。山頂など県をまたぐ場所・2県にまたがる問いは None。"""
    t = unicodedata.normalize("NFKC", user_text or "")
    prefs: set[str] = {p for p in PREF_TOWNS if f"{p}側" in t}
    for pref, towns in PREF_TOWNS.items():
        if any(w in t for w in towns if w not in _BARE_PREF_WORDS):
            prefs.add(pref)
    for site in subject_sites(user_text, data, settings):
        if site.zone in _CROSS_PREF_ZONES or any(n in site.name for n in _CROSS_PREF_NAMES):
            return None
        prefs.add(site.prefecture)
    if len(prefs) != 1:
        return None
    (pref,) = prefs
    towns = {w for ws in PREF_TOWNS.values() for w in ws}
    others = sorted({term for site, terms in _site_term_map(data) if site.prefecture != pref
                     for term in terms if term not in towns and len(term) >= 2})
    return RegionScope(prefecture=pref, other_places=tuple(others))


def foothill_stop_level(data) -> int | None:
    """山麓を含む全プログラムが中止になる噴火警戒レベル（gate_rules の GATE-VOL のうち zones=all）。"""
    levels = []
    for rule in getattr(data, "rules", {}).values():
        params = rule.params or {}
        if rule.family == "GATE-VOL" and params.get("min_level") and (
                params.get("zones") == "all" or "foothill" in (params.get("zones") or [])):
            levels.append(int(params["min_level"]))
    return min(levels) if levels else None


def _turn_sources(tool_texts: list[str], user_text: str, messages: Sequence[Any],
                  settings: Settings) -> TurnSources:
    data = get_planning_data(settings)
    try:
        region = region_scope(user_text, data, settings)
    except Exception:  # noqa: BLE001 - 県が決められなくても照合は続ける
        logger.exception("region_scope に失敗した")
        region = None
    return TurnSources(tool_texts=tool_texts, user_text=user_text, history_text=_history_text(messages),
                       region=region, foothill_stop_level=foothill_stop_level(data))


# ---------------------------------------------------------------------------
# 「ナレッジに無い」と答えた点の裏取り（fact_audit S005・E02）
# ---------------------------------------------------------------------------
RECHECK_INSTRUCTION = (
    "直前の回答の次の文では「手元の資料で確認できない」としていましたが、追加の検索結果（直前のツール結果）があります。\n"
    "{numbered}\n"
    "これまでのツール結果と追加の結果にその点の答えがあれば、その文の代わりに入れる文を、出典（編名 > 見出し）を"
    "添えて元の文と同じ言語で書いてください。答えが無い文は書かない。ほかの文は書かない（回答全体を書き直さない）。"
    "回答のほかの文にすでにある事実は繰り返さない。追加の結果でも答えが無かった点は、"
    "代わりの文の中でも「手元の資料では確認できませんでした」と残す（確認できなかった点を消さない）。"
    "形式は1つにつき1行「[番号] 代わりの文」。前置きや説明は書かない。これ以上の検索はできません。"
)
# 裏取りの結果（行＋意味検索）の上限と、文字数の予算を超えていても裏取りをする幅
RECHECK_MAX_CHARS = 2400
RECHECK_CHAR_SLACK = 2000


@dataclass
class _Recheck:
    """裏取りの1回ぶん（コードが実行した検索と、その結果）。"""

    calls: list[dict] = field(default_factory=list)  # AIMessage の tool_calls の形
    outputs: list[str] = field(default_factory=list)  # 呼び出しごとの結果（JSON 文字列）
    new_items: int = 0  # このターンのツール結果に無かった、話題に合う行・ヒットの数


def recheck_needed(answer_text: str, user_text: str, sources_texts: list[str], state: dict | None,
                   settings: Settings, hint: PlacelessHint | None) -> list[str]:
    """裏取りをするなら「無い」と述べた文を返す（しないなら []）。

    通常のターンで、「確認できませんでした」等の文があり、範囲外の問いでなく、予算が尽きていないとき。
    場所の書かれていない問い（hint）は場所ごとに答えが違うので対象にしない。
    """
    if not settings.absence_recheck_enabled or hint is not None:
        return []
    state = state or {}
    # 呼び出しの予算が尽きたターンはしない。文字数の予算は、書き直しの生成にツール定義（約3kトークン）を
    # 積まないぶんの余裕があるので、超過が RECHECK_CHAR_SLACK 以内なら行う（46問 E02 は 4回・10,050字で
    # 強制回答になり、ガイド料を「確認できませんでした」と答えた）
    if state.get("tool_call_count", 0) >= settings.loop_max_tool_calls:
        return []
    if state.get("context_chars_used", 0) > settings.turn_budget_chars + RECHECK_CHAR_SLACK:
        return []
    absence = absence_sentences(answer_text)
    if not absence:
        return []
    try:
        groups = fact_name_groups(get_planning_data(settings))
        if out_of_scope_terms(user_text, TurnSources(tool_texts=sources_texts, user_text=user_text), groups):
            return []
    except Exception:  # noqa: BLE001
        logger.exception("recheck: 範囲外の判定に失敗した")
    return absence


def _search_payload(raw: str) -> dict:
    try:
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (ValueError, TypeError):
        return {}


def _topic_covered(raws: Sequence[str], place_terms: Sequence[str], terms: Sequence[str]) -> bool:
    """最初の検索が、同じ場所（場所が決まるときだけ）・同じ話題の語を含む問いでもう当たっているか（言い回しが違う2回目の検索を省く）。"""
    for raw in raws:
        payload = _search_payload(raw)
        if payload.get("error") or not payload.get("hits"):
            continue
        queries = _nfkc_text(" ".join(str(q) for q in payload.get("queries") or []))
        if place_terms and any(_nfkc_text(p) in queries for p in place_terms) \
                and any(_nfkc_text(t) in queries for t in terms):
            return True
    return False


def _nfkc_text(value: str) -> str:
    return unicodedata.normalize("NFKC", value or "").casefold()


def run_recheck(user_text: str, absence: list[str], tool_texts: list[str], settings: Settings,
                store: Any | None, *, search_outputs: list[str] | None = None) -> _Recheck | None:
    """話題の語（言い換えの組）で行を探し（場所があればその場所に触れた節だけ）、問いで意味検索する。

    探す語が決まらなければ None（裏取りしない）。
    """
    data = get_planning_data(settings)
    sites = subject_sites(user_text, data, settings)
    groups = fact_name_groups(data)
    place_terms = sorted({t for site in sites for t in _site_terms(site.name, groups)}, key=len, reverse=True)
    terms, grep_terms = recheck_topic_terms(user_text, absence, place_terms)
    if not terms:
        return None
    already = "\n".join(plain_tool_strings(tool_texts))
    pattern = " / ".join(grep_terms or terms)
    lines = recheck_lines(settings, terms, place_terms, question=user_text, absence=absence, already=already)
    ctx = ToolContext(settings=settings, store=store)
    searched = False
    covered = False
    try:
        searched = any(
            isinstance(payload, dict) and not payload.get("error")
            and user_text in payload.get("queries", []) and "hits" in payload
            for raw in (search_outputs if search_outputs is not None else tool_texts) for payload in [_search_payload(raw)]
        )
        covered = not searched and _topic_covered(
            search_outputs if search_outputs is not None else tool_texts, place_terms, terms)
        searched = searched or covered
        hits = [] if searched else recheck_search_hits(ctx, user_text, terms, place_terms, already=already)
    except Exception:  # noqa: BLE001 - 意味検索に失敗しても行の結果で続ける
        logger.exception("recheck: 意味検索に失敗した")
        hits = []
    if covered and not lines:
        return None  # 最初の検索で同じ場所・話題を当てていて、原文にも新しい行が無い（言い直しの検索を重ねない）
    while lines or hits:  # 書き直しの文脈を増やしすぎない（行は語の重なりの少ない方から落とす）
        size = len(json.dumps(lines, ensure_ascii=False)) + len(json.dumps(hits, ensure_ascii=False))
        if size <= RECHECK_MAX_CHARS:
            break
        if hits and (len(hits) > 1 or not lines):
            hits.pop()
        else:
            lines.pop()
    rc = _Recheck()
    rc.calls = [
        {"name": "grep_knowledge", "args": {"pattern": pattern}, "id": "recheck_grep", "type": "tool_call"},
        {"name": "search_knowledge", "args": {"queries": [user_text]}, "id": "recheck_search",
         "type": "tool_call"},
    ]
    rc.outputs = [
        json.dumps({"pattern": pattern, "matches": lines, "total_matches": len(lines)}, ensure_ascii=False),
        json.dumps({"queries": [user_text], "hits": hits, "no_hit": not hits}, ensure_ascii=False),
    ]
    if searched:
        rc.calls = rc.calls[:1]
        rc.outputs = rc.outputs[:1]
    rc.new_items = len(lines) + len(hits)
    logger.info("recheck: terms=%s places=%s new_lines=%d new_hits=%d", terms, place_terms[:3],
                len(lines), len(hits))
    return rc


def recheck_instruction(absence: Sequence[str]) -> str:
    numbered = "\n".join(f"[{k}] {a}" for k, a in enumerate(absence, 1))
    return RECHECK_INSTRUCTION.format(numbered=numbered)


async def regenerate_with(state_messages: Sequence[Any], rc: _Recheck, llm, settings: Settings,
                          plan_block: str | None = None, lang_block: str | None = None,
                          absence: Sequence[str] = ()) -> str:
    """これまでのツール結果＋裏取りの結果で、「無い」と述べた文の代わりの文を1回だけ書かせる（ツール無し）。

    返事は「[番号] 代わりの文」の行（answer_check.repair_absence が元の本文に差し込む）。失敗・空は ""。
    """
    msgs = [m for m in state_messages if not isinstance(m, SystemMessage)]
    answered = ""
    while msgs and isinstance(msgs[-1], AIMessage) and not getattr(msgs[-1], "tool_calls", None):
        answered = str(msgs.pop().content or "")  # 「無い」と答えた最後の本文（裏取りの呼び出しと1つにする）
    # 元の本文を見せる（代わりの文で、ほかの文にある事実を繰り返さないため。ライブ E06 で運行期間を2回書いた）
    answered = re.sub(r"<think>.*?(?:</think>|$)", "", answered, flags=re.S).strip()
    msgs.append(AIMessage(content=answered, tool_calls=rc.calls))
    for call, out in zip(rc.calls, rc.outputs):
        msgs.append(ToolMessage(content=out, tool_call_id=call["id"], name=call["name"]))
    msgs.append(HumanMessage(content=recheck_instruction(absence)))
    system = "\n\n".join([SYSTEM_PROMPT, *[b for b in (plan_block, lang_block) if b]])
    try:
        model = llm if llm is not None else build_llm(settings)
        reply = await model.ainvoke([SystemMessage(content=system), *msgs])
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 書き直せなければ元の本文のまま
        logger.warning("recheck: 書き直しに失敗した", exc_info=True)
        return ""
    if _unanswered(reply, settings.stream_token_grace_chars):
        return ""
    text = str(getattr(reply, "content", "") or "")
    return re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()


@endpoint_turn(stream=True)
async def stream_chat_turn(
    messages: Iterable[Any],
    *,
    llm=None,
    settings: Settings | None = None,
    store: Any | None = None,
    graph=None,
    plan_state: PlanState | None = None,
    plan_turn: PlanTurn | None = None,
    rewrite_llm=None,
    plan_payload: PlanPayload | None = None,
) -> AsyncIterator[dict]:
    """1ターンを実行し、04編 §2.2 の SSE イベントを `{"event", "data"}` で順に返す。

    クライアント切断時は呼び出し側でこのジェネレータを閉じる（asyncio のキャンセルが
    LangGraph と vLLM への生成要求に伝播する。04編 §2.3）。
    `plan_turn` はテスト用（現在時刻・気象を固定する）。普段は plan_state から作る。
    `rewrite_llm` は照合に落ちた本文の書き直しに使う（既定: `llm` を渡されていればそれ、
    無ければ温度0・短い出力枠の ChatOpenAI。21編 §17）。
    `plan_payload` は表示中のプラン（会話の最新 snapshot の payload。無ければ None）。「現在のプラン」の
    要約・場所の書かれていない問いの場所・変化の1行はこれから作り、天気や時刻で組み直さない（設計書 §4.3：
    参加者が見たものと一致させる）。None なら要約は足さない（plan_state が嗜好だけで入っていても）。
    """
    settings = settings or get_settings()
    messages = list(messages)
    history_chars = sum(
        len(content) if isinstance(content, str) else len(str(content))
        for message in messages
        for content in [message["content"] if isinstance(message, Mapping) else message.content]
    )
    # 全体レビュー A-I1: 履歴の分だけ初期予算を減らす。設定値を超えず検索用に最低2,000字を残す。
    base = settings.turn_budget_chars
    settings = settings.model_copy(update={
        "context_char_budget": min(base, max(2_000, base - history_chars)),
    })

    turn = plan_turn or PlanTurn(intake_agent_questions=settings.intake_agent_questions)
    if plan_state is not None:
        turn.plan_state = plan_state
    if plan_payload is not None:
        turn.plan_payload = plan_payload
    if turn.plan_payload is not None and turn.plan_payload.question and turn.plan_payload.question.key == "values":
        turn.user_text = turn.user_text or _last_user_text(messages)
    # prepare_turn has already saved the user bubble; emit the next question through
    # the normal plan/answer events so the router persists it after that bubble.
    turn.user_text = turn.user_text or _last_user_text(messages)
    def pending_answer_text(text):
        shown = turn.plan_payload
        if shown and shown.status.startswith('need_') and shown.question:
            from app.usecases.pending_reply import with_pending_card
            pending = with_pending_card(shown)
            if pending.question:
                return text.rstrip() + '\n' + ('Next, ' if turn.lang == 'en' else '続けて、') + pending.question.text
        return text

    from app.usecases.intent_router import classify_intent, resolve_intent, rule_intent
    from app.usecases.planning.edit_parse import quoted_question
    from app.usecases.planning.feedback import eligible, read_preferences, rebuild_preferences
    shown_feedback = turn.latest or turn.plan_payload
    feedback_available = bool(shown_feedback and shown_feedback.status == 'ok' and not turn.ask_only and eligible(turn.user_text))
    preference_keys = read_preferences(turn.user_text) if feedback_available else []
    llm_question = False
    if settings.intent_llm_enabled and not preference_keys:
        rule = rule_intent(turn)
        shown_intent = turn.plan_payload
        context = {
            'state': ('shown_plan' if shown_intent.status == 'ok' else 'intake') if shown_intent else 'empty',
            'question': shown_intent.question.text if shown_intent and shown_intent.question else None,
        }
        result = await classify_intent(turn.user_text, context, settings=settings)
        selected, disagreement = resolve_intent(rule, result)
        if disagreement:
            yield {'event': 'intent_disagreement', 'data': disagreement}
        llm_question = selected == 'question' and rule != selected
        if feedback_available and result and result.intent == 'feedback' and result.preference != 'none' and result.confidence >= .7:
            preference_keys = [result.preference]
            yield {'event': 'intent_disagreement', 'data': dict(rule='none', llm=result.preference, confidence=result.confidence, selected=result.preference, adopted='llm')}
    if preference_keys:
        payload = rebuild_preferences(turn, preference_keys, get_planning_data(settings))
        yield {'event': 'preference_adopted', 'data': dict(keys=preference_keys, source='rule' if read_preferences(turn.user_text) else 'llm')}
        yield {'event': 'plan', 'data': plan_event_data(payload)}
        yield _event('token', TokenEvent(text=payload.change_note))
        # 好みへの返答も、変えた内容の文に黄色の強調を付ける（ほかの返答と同じ規則）
        yield _event('done', DoneEvent(highlights=compute_highlights(payload.change_note or '', turn.user_text, lang=turn.lang, plan_mode=True, plan_payload=payload), finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    # UI の ask_only と注記引用は、LLM の失敗・無効時も質問経路を保つ。
    force_question = turn.ask_only or quoted_question(turn.user_text) or llm_question
    if force_question:
        turn.ask_only = True
        turn.intake_question = bool(turn.plan_payload and turn.plan_payload.status.startswith('need_'))

    from app.usecases.consultation_answers import shown_plan_answer
    reply, confirmation = shown_plan_answer(turn, get_planning_data(settings), settings)
    if reply:
        if confirmation:
            turn.payloads.append(confirmation)
            yield {'event': 'plan', 'data': plan_event_data(confirmation)}
        yield _event('token', TokenEvent(text=reply))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return

    from app.usecases.consultation_answers import area_help_answer, rebuild_areas
    from app.usecases.question_intent import area_change_request, explicit_plan_request, topic
    area_data = get_planning_data(settings)
    selected_areas = area_change_request(turn.user_text, area_data)
    if not force_question and turn.plan_payload and turn.plan_payload.status == 'ok' and selected_areas is not None:
        payload = rebuild_areas(turn, selected_areas, area_data)
        yield {'event': 'plan', 'data': plan_event_data(payload)}
        yield _event('token', TokenEvent(text=payload.change_note))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    if not force_question and turn.plan_payload is None and explicit_plan_request(turn.user_text):
        areas = plan_day_module.area_mentions(turn.user_text, area_data)
        if areas:
            turn.plan_state = turn.current_state()
            turn.plan_state.conditions.areas.value = areas
            turn.plan_state.conditions.areas.status = 'confirmed'
    area_help = area_help_answer(turn.user_text)
    if area_help:
        yield _event('token', TokenEvent(text=pending_answer_text(area_help)))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    if topic(turn.user_text, 'ai_names') and topic(turn.user_text, 'difference'):
        text = ('I build day trips using Chokai Quasi-National Park materials, Japan Meteorological Agency forecasts, road travel times, and facility opening seasons. I remember your preferences from our conversation and use them in the next suggestion.'
                if answer_language(turn.user_text) == 'en' else
                '鳥海国定公園の資料や気象庁の予報、道路の所要時間、施設の営業期間をもとに、日帰りの案を組みます。会話から好みを覚えて、次の案に生かします。')
        yield _event('token', TokenEvent(text=pending_answer_text(text)))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.question_intent import rain_change_request
    if not force_question and turn.plan_payload and turn.plan_payload.status == 'ok' and rain_change_request(turn.user_text):
        from app.usecases.planning.directions import rebuild
        payload = rebuild(turn.plan_payload, 'rain', turn.now or plan_day_module.datetime.now(plan_day_module.JST), turn.weather, get_planning_data(settings), turn.lang)
        turn.payloads.append(payload)
        yield {'event': 'plan', 'data': plan_event_data(payload)}
        yield _event('token', TokenEvent(text=payload.change_note or plan_day_module.plan_answer_text(payload, lang=turn.lang)))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    if not force_question and turn.plan_payload and turn.plan_payload.status == 'ok' and topic(turn.user_text, 'light_meal'):
        from app.usecases.planning.edit_ops import ops_from_text, run_plan_edit
        ops = ops_from_text(turn.user_text, turn)
        if len(ops) == 1 and ops[0].op == 'set_lunch' and ops[0].kind == 'light':
            payload = run_plan_edit(ops, turn, settings=settings)
            turn.payloads.append(payload)
            yield {'event': 'plan', 'data': plan_event_data(payload)}
            yield _event('token', TokenEvent(text=payload.change_note))
            yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
            return
    from app.usecases.consultation_answers import preference_answer, rain_plan_answer
    direct = None
    if topic(turn.user_text, 'sources') and (topic(turn.user_text, 'self') or re.search(r'出典|情報源|根拠|基づ|情報.*(?:もと|元)|データ.*どこ', turn.user_text)):
        direct = ('鳥海国定公園の自治体・観光協会などの公開情報をもとにまとめた資料を使っています。'
                  '天気は気象庁の予報、移動時間は道路地図（OpenStreetMap）の経路の距離から出した目安です。')
    if direct and answer_language(turn.user_text) == 'en':
        direct = ('I use public information from local authorities and tourism associations around Chokai Quasi-National Park, Japan Meteorological Agency forecasts, and road-distance estimates from OpenStreetMap.')
    direct = direct or preference_answer(turn, get_planning_data(settings))
    direct = direct or rain_plan_answer(turn.user_text, turn.plan_payload, get_planning_data(settings), turn.lang)
    if direct:
        yield _event('token', TokenEvent(text=pending_answer_text(direct)))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    # 計画71 第2周：先頭の相づち（「ふーん。お昼はどこ？」）は前置きにせず、続く問いを読む
    from app.usecases.planning.followup import strip_filler
    stripped = strip_filler(turn.user_text)
    if stripped != turn.user_text:
        for index in range(len(messages) - 1, -1, -1):
            m = messages[index]
            if isinstance(m, Mapping):
                if m.get('role') == 'user':
                    messages[index] = {**m, 'content': stripped}
                    break
            elif getattr(m, 'type', None) == 'human' or getattr(m, 'role', None) == 'user':
                messages[index] = HumanMessage(content=stripped)
                break
        turn.user_text = stripped
    from app.usecases.catalog_answers import catalog_answer
    catalog = catalog_answer(turn, get_planning_data(settings))
    if catalog:
        yield _event('token', TokenEvent(text=pending_answer_text(catalog)))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.planning.previous_plan import recall_answer, reuse_requested, reuse_state
    recalled = recall_answer(turn.user_text, turn.previous_plan, turn.lang)
    if recalled:
        yield _event("token", TokenEvent(text=recalled))
        yield _event("done", DoneEvent(highlights=[], finish_reason="stop", citations=[], tool_calls=0, context_chars_used=0))
        return
    if not force_question and reuse_requested(turn.user_text):
        now = turn.now or plan_day_module.datetime.now(plan_day_module.JST)
        state = turn.current_state().model_copy(deep=True)
        if turn.previous_plan:
            state = reuse_state(turn.previous_plan, state, turn.user_text, now.date(), turn.lang)
        else:
            state.intake = settings.intake_questions
        from app.usecases.planning.engine import build_plan, plan
        payload = (plan(state, now, turn.weather, data=get_planning_data(settings), lang=turn.lang)
                   if turn.weather is not None else
                   await build_plan(state, now=now, settings=settings, lang=turn.lang))
        if not turn.previous_plan:
            payload.change_note = ('I couldn’t find your last plan. Let’s make a plan as usual.' if turn.lang == 'en'
                                   else '前回のプランが見つかりません。ふつうに組みますね')
        turn.payloads.append(payload)
        yield {"event": "plan", "data": plan_event_data(payload)}
        yield _event('token', TokenEvent(text=payload.change_note or plan_day_module.plan_answer_text(payload, lang=turn.lang)))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.travel_estimate import known_route_answer, live_route_answer, travel_estimate_answer
    travel_answer = travel_estimate_answer(turn.user_text, turn.lang) or known_route_answer(turn.user_text, get_planning_data(settings)) or await live_route_answer(turn.user_text, get_planning_data(settings), settings)
    if travel_answer:
        yield _event('token', TokenEvent(text=travel_answer))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[],
                                     tool_calls=0, context_chars_used=0))
        return
    if turn.plan_payload is not None:
        from app.usecases.planning.why_plan import why_plan_answer
        explanation = why_plan_answer(turn.user_text, turn.plan_payload, turn.lang)
        if explanation:
            yield _event('token', TokenEvent(text=explanation))
            yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[],
                                         tool_calls=0, context_chars_used=0))
            return
        from app.usecases.proposals import comparison_answer
        comparison = comparison_answer(turn.user_text, turn.plan_payload.comparison_proposals,
                                       turn.plan_payload.proposal_no, turn.lang)
        if comparison:
            yield _event('token', TokenEvent(text=comparison))
            yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[],
                                         tool_calls=0, context_chars_used=0))
            return
    previous_messages = list(messages)
    def message_role(m):
        return m.get('role') if isinstance(m, dict) else getattr(m, 'role', None) or {'human': 'user', 'ai': 'assistant'}.get(getattr(m, 'type', ''))
    def message_text(m):
        return m.get('content', '') if isinstance(m, dict) else m.content
    if previous_messages and message_role(previous_messages[-1]) == 'user':
        previous_messages = previous_messages[:-1]
    turn.recent_assistant = [message_text(m) for m in previous_messages if message_role(m) == 'assistant'][-3:]
    turn.prev_assistant = next((message_text(m) for m in reversed(previous_messages) if message_role(m) == 'assistant'), '')
    turn.prev_user = next((message_text(m) for m in reversed(previous_messages) if message_role(m) == 'user'), '')
    # 出発地を欠く旧 snapshot でも、ツールを呼ばなかった発話から拾う。
    origin = turn.current_state().origin
    if origin is None or origin.status == "device":
        from app.usecases.planning.origin import remember_origin
        turn.plan_state = remember_origin(turn.current_state(),
            [message_text(m) for m in previous_messages if message_role(m) == 'user'],
            get_planning_data(settings), turn.lang)
    shown = turn.plan_payload
    lang = answer_language(turn.user_text)
    from app.usecases.planning.followup import proposal_reply
    proposal = None if force_question else proposal_reply(turn, settings)
    if proposal:
        turn.payloads.append(proposal)
        yield {"event": "plan", "data": plan_event_data(proposal)}
        yield _event('token', TokenEvent(text=proposal.change_note))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.planning.followup import sunset_reply
    sunset = None if force_question else sunset_reply(turn, settings)
    if sunset:
        turn.payloads.append(sunset)
        yield {"event": "plan", "data": plan_event_data(sunset)}
        yield _event('token', TokenEvent(text=sunset.change_note))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.planning.followup import contextual_reply
    contextual = None if force_question else contextual_reply(turn, settings)
    if contextual:
        turn.payloads.append(contextual)
        yield {"event": "plan", "data": plan_event_data(contextual)}
        yield _event('token', TokenEvent(text=contextual.change_note))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.planning.followup import information_reply
    followup = information_reply(turn.user_text, shown, get_planning_data(settings), turn.lang)
    if followup:
        yield _event('token', TokenEvent(text=followup))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.planning.followup import acceptance_edit_spec, pure_acceptance
    accepted_spec = None if force_question else acceptance_edit_spec(turn.latest or shown, turn.user_text)
    if shown and shown.change_note and turn.prev_assistant and shown.change_note.strip() not in turn.prev_assistant:
        accepted_spec = None
    if accepted_spec is not None:
        # 計画71 第2周：案（替える・延ばす・足す）が出ているときの「それで」は、最初の案を選んだのと同じ
        from app.crud.jma_client import fetch_weather_context
        from app.usecases.planning.edit_ops import _from_spec, run_plan_edit
        if turn.weather is None:
            turn.weather = await fetch_weather_context(settings=settings)
        accepted = run_plan_edit([_from_spec(accepted_spec)], turn, settings, user_text=turn.user_text)
        yield {"event": "plan", "data": plan_event_data(accepted)}
        accepted_text = _chat_plan_text(accepted, turn, settings)
        if accepted_text:
            yield _event("token", TokenEvent(text=accepted_text))
        accepted_highlights = []
        try:
            accepted_highlights = compute_highlights(accepted_text, turn.user_text, lang=turn.lang,
                                                     plan_mode=True, plan_payload=accepted)
        except Exception:
            logger.exception("highlights: computation failed")
        yield _event("done", DoneEvent(highlights=accepted_highlights, finish_reason="stop", citations=[], tool_calls=0, context_chars_used=0))
        return
    talk = None if force_question else small_talk_kind(turn.user_text, lang)
    if not talk and not force_question:
        from app.usecases.planning.edit_parse import is_plan_reflection
        talk = 'feeling' if is_plan_reflection(turn.user_text) else None  # 感想（ツール無しの生成が空になることがあった）
    # Preserve meaningful yes/no choices and consent to an edit/evening offer.
    short = plan_day_module._short_reply(turn.user_text)
    choice = bool(shown and shown.question
                  and short in (*plan_day_module._YES, *plan_day_module._NO, 'ok', 'okay')
                  and (shown.question.key in plan_day_module._SITUATIONAL_WORDS
                       or shown.question.kind == 'edit'
                       or any(plan_day_module._short_reply(o.label) == short for o in shown.question.options)))
    consent = bool(plan_day_module.edit_turn_requested(turn))
    if shown and shown.status == 'ok' and accepted_spec is None and pure_acceptance(turn.user_text):
        yield _event('token', TokenEvent(text=(
            'Then this is your plan. You can save it with “Save this plan” in the sheet.' if turn.lang == 'en'
            else 'では、このプランで。シートの「このプランを登録」で残せます。')))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    from app.usecases.pending_reply import resume_plan_request
    resume = not shown and resume_plan_request(turn.user_text, turn.prev_assistant, lang)
    from app.usecases.pending_reply import clarification_payload, omakase_reply, proceed_reply
    # 感想・お礼は聞き取りの答えではない。「それで」「OK」「いつでも」などの進める返事だけは先に読む
    intake_payload = None if force_question or (talk and not (proceed_reply(turn.user_text) or omakase_reply(turn.user_text))) \
        else await plan_day_module.answer_pending_intake(turn, settings)
    clarified = None if force_question or intake_payload or turn.intake_question else clarification_payload(shown, turn.user_text, turn.lang)
    if clarified is not None:
        turn.payloads.append(clarified)
        # 計画60のカードを維持する。説明だけでは新しいプランを発行しない。
        # 直前の返事で言った問いの文（カードの見出し）は繰り返さない（計画62：「はい」で二重に見えた）
        from app.usecases.conversation_memory import omit_repeated_pending_question
        said = omit_repeated_pending_question(clarified.question.text, clarified, turn.prev_assistant, turn.lang)
        yield _event('token', TokenEvent(text=said or clarified.question.text))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    delegated = bool(shown and shown.status.startswith('need_') and omakase_reply(turn.user_text))
    if talk and not intake_payload and not choice and not consent and not resume and not delegated:
        if re.fullmatch(r'[A-Za-z]+(?:\s+[A-Za-z]+){0,2}', turn.user_text.strip()):
            lang = answer_language(turn.prev_assistant) if turn.prev_assistant else turn.lang
            talk = small_talk_kind(turn.user_text, lang) or talk
        model = llm if llm is not None else build_llm(settings)
        if hasattr(model, 'bind'):
            model = model.bind(max_tokens=200)
        recent = [message_text(m) for m in previous_messages if message_role(m) == 'assistant']
        system_text = SYSTEM_PROMPT + "\n\n" + current_date_block(turn) + "\n\n" + small_talk_instruction(lang)
        text = ''
        for attempt in range(2):
            reply = await model.ainvoke([SystemMessage(content=system_text), *to_lc_messages(messages)])
            text = re.sub(r'<think>.*?(?:</think>|$)', '', str(reply.content or ''), flags=re.S).strip()
            text = strip_history_markers(text, lang)
            text = grounded_ack(text, turn.user_text, recent, get_planning_data(settings))
            if text and not repeats_recent(text, recent):
                break
            # 計画54：相づちが続くと同じ返事・同じ締めになりやすい。1回だけ言い換えさせ、だめなら重なる文を落とす
            system_text = (SYSTEM_PROMPT + "\n\n" + small_talk_instruction(lang) + "\n\n"
                           + small_talk_retry_instruction(recent[-1] if recent else '', lang))
        if repeats_recent(text, recent):
            text = drop_recent_sentences(text, recent)
            if not text or any(reply_key(text) == reply_key(old) for old in recent[-3:]):
                text = minimal_ack(recent, lang, talk)
        if settings.answer_check_enabled:
            checked = await repair_turn_answer(text, _turn_sources([], turn.user_text, messages, settings),
                data=get_planning_data(settings), rewrite_llm=rewrite_llm or llm, settings=settings,
                empty_text=NO_GROUNDED_ANSWER_EN if lang == EN else NO_GROUNDED_ANSWER)
            if checked is not None:
                text = checked[0]
        text = grounded_ack(text, turn.user_text, recent, get_planning_data(settings))
        text = dedupe_confirmation(dedupe_repeated_answer(text)).strip() or minimal_ack(recent, lang, talk)
        yield _event('token', TokenEvent(text=text))
        yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[], tool_calls=0, context_chars_used=0))
        return
    pending_values = bool(shown and shown.status == "need_question" and shown.question and shown.question.key == "values")
    if intake_payload is None and talk:
        intake_payload = await plan_day_module.answer_pending_intake(turn, settings)
    payload = intake_payload or (await plan_day_module.answer_pending_values(turn, settings) if pending_values and not force_question else None)
    if not force_question and payload is None and pending_values and plan_day_module.pending_values_answer_guard(turn):
        from app.usecases.value_answer import classify_values_answer

        model = llm if llm is not None else build_llm(settings)
        classified = await classify_values_answer(model, turn.user_text, turn.lang)
        if classified is not None and classified[0]:
            likes, dislikes = classified
            payload = await plan_day_module.apply_pending_values_answer(
                turn, settings,
                plan_day_module.PlanAction(kind="set_condition", key="values", value=",".join(likes)), dislikes)
    # 対象を解けた「別のにして」は LLM に操作を再解釈させず、同じ plan_day の検証を通す。
    if not force_question and payload is None and shown and shown.status == 'ok':
        from app.usecases.planning.edit_ops import ops_from_text
        edits = ops_from_text(turn.user_text, turn)
        if edits and (all(op.op == 'replace' and op.target and op.kind == 'other' for op in edits)
                      or (len(edits) == 1 and edits[0].op == 'more' and edits[0].when in ('morning', 'afternoon') and not edits[0].kind)):
            payload = await plan_day_module.run_plan_day(plan_day_module.PlanDayArgs(), turn, settings)
    if payload is not None:
        yield {"event": "plan", "data": plan_event_data(payload)}
        text = _chat_plan_text(payload, turn, settings)
        if text:
            yield _event("token", TokenEvent(text=text))
        highlights = []
        try:
            highlights = compute_highlights(text, turn.user_text, lang=turn.lang,
                                            plan_mode=True, plan_payload=payload)
        except Exception:
            logger.exception("highlights: computation failed")
        logger.info("highlights: %d", len(highlights))
        yield _event("done", DoneEvent(highlights=highlights, finish_reason="stop", citations=[], tool_calls=0, context_chars_used=0))
        return
    graph = graph if graph is not None else build_graph(llm, settings=settings, store=store)
    turn.user_text = turn.user_text or _last_user_text(messages)

    # 質問と同じ言語で答える（利用者の決定。lang.py）。日本語でなければ指示を足し、コードの文は英語版
    lang = answer_language(turn.user_text)
    lang_block = None
    if lang == EN:
        try:
            lang_block = english_turn_block(settings)
        except Exception:  # noqa: BLE001 - 指示が作れなくても会話は続ける
            logger.exception("言語の指示を作れなかった")
    plan_block = None
    if turn.plan_payload is not None:  # 表示中のプランがあるときだけ（§4.3。保存済み payload の要約）
        try:
            if turn.plan_payload.status == 'ok':
                from app.usecases.plan_edit_tool import shown_plan_block
                plan_block = await shown_plan_block(turn, settings)
            else:
                plan_block = await current_plan_block(turn.plan_payload.plan_state, payload=turn.plan_payload,
                                                      now=turn.now, weather=turn.weather, settings=settings, lang=turn.lang)
        except Exception:  # noqa: BLE001 - 要約が作れなくても会話は続ける
            logger.exception("今のプランの要約を作れなかった")
            plan_block = await current_plan_block(turn.plan_payload.plan_state, payload=turn.plan_payload,
                                                  now=turn.now, weather=turn.weather, settings=settings, lang=turn.lang)
    from app.usecases.planning.followup import sun_note
    sun_text = sun_note(turn, turn.lang)
    if sun_text:
        plan_block = (plan_block + "\n\n" if plan_block else "") + sun_text
    hint = await _placeless_hint(turn, messages, settings)
    if hint is not None:
        logger.info("placeless: topic=%s places=%s from_plan=%s", hint.topic, hint.places, hint.from_plan)

    streamer = AnswerStreamer(settings.stream_token_grace_chars)
    trace = _ToolTrace()
    started_at: dict[str, float] = {}
    answer: list[str] = []
    # plan_day のあとの本文（照合してから流す：21編 §7.4）。生成ごとに分けて持ち、
    # ツール呼び出しを含んだ生成の本文（前置き）は捨てて、最後の生成だけを使う
    held: dict[str, list[str]] = {}
    held_order: list[str] = []
    tool_texts: list[str] = []
    search_outputs: list[str] = []  # Query metadata stays out of factual grounding.
    plan_mode = False
    final_state: dict | None = None
    tool_calls_seen = 0
    # コードが書いたプランの説明文を流したときの payload（同じターンで plan_day が2回走ったら差し替える）
    plan_text_for: Any = None
    plan_text = ""
    streamed_runs: set[str] = set()  # 本文を流した生成（plan_day を呼んだ生成の前置きが流れたかを見る）
    preamble_leaked = False
    # このターンで最初に plan_day を呼んだ生成の本文（流れた前置き＋猶予窓に残っていた文。設計書 2026-10-18 §4.2）
    run_text: dict[str, list[str]] = {}
    text_before_plan = ""
    tools_used: list[str] = []  # このターンで走ったツール（安全の注意を足すかの判定）

    def emit(text: str, run_id: str):
        streamed_runs.add(run_id)
        if plan_mode:
            if run_id not in held:
                held[run_id] = []
                held_order.append(run_id)
            held[run_id].append(text)
            return None
        run_text.setdefault(run_id, []).append(text)
        answer.append(text)
        return _event("token", TokenEvent(text=text))

    try:
        # 予算6回ぶんのノード遷移（agent→budget_check→tools）＋強制回答が収まる上限
        config: RunnableConfig = {
            "recursion_limit": 4 * settings.loop_max_tool_calls + 10,
            "configurable": {"plan_turn": turn, "plan_block": plan_block, "placeless": hint,
                             "lang": lang, "lang_block": lang_block},
        }
        start = initial_state(messages, hint.queries() if hint is not None else ())
        async for event in graph.astream_events(start, config, version="v2"):
            kind = event["event"]
            run_id = str(event.get("run_id", ""))

            if kind == "on_chat_model_stream":
                for text in streamer.feed(run_id, event["data"]["chunk"]):
                    if (ev := emit(text, run_id)) is not None:
                        yield ev

            elif kind == "on_chat_model_end":
                for text in streamer.close(run_id):
                    if (ev := emit(text, run_id)) is not None:
                        yield ev
                out_msg = (event.get("data") or {}).get("output")
                withheld = streamer.withheld(run_id)
                streamed_text = "".join(run_text.pop(run_id, []))
                if not plan_mode and any(
                        c.get("name") in PLAN_TOOL_NAMES for c in getattr(out_msg, "tool_calls", None) or []):
                    # plan_day を呼んだ生成が書いた本文（この直後の on_tool_start で plan_mode になる）
                    text_before_plan = streamed_text + withheld
                if plan_mode and run_id in held and getattr(out_msg, "tool_calls", None):
                    held.pop(run_id)  # ツールを呼んだ生成の前置き（最終応答ではない）
                if not plan_mode and run_id in streamed_runs and any(
                        c.get("name") in PLAN_TOOL_NAMES for c in getattr(out_msg, "tool_calls", None) or []):
                    preamble_leaked = True  # 猶予窓より長い前置きを流してから plan_day を呼んだ

            elif kind == "on_tool_start":
                started_at[run_id] = time.monotonic()
                tool_calls_seen += 1
                tools_used.append(event["name"])
                if event["name"] in PLAN_TOOL_NAMES:
                    plan_mode = True
                yield _event(
                    "tool_start",
                    _tool_start_event(
                        run_id, event["name"], event["data"].get("input"),
                        presearch=(event.get("metadata") or {}).get("langgraph_node") == "presearch",
                    ),
                )

            elif kind == "on_tool_end":
                elapsed = int((time.monotonic() - started_at.pop(run_id, time.monotonic())) * 1000)
                output = event["data"].get("output")
                tool_texts.append(_grounding_text(_tool_output_text(output)))
                if event["name"] == "search_knowledge":
                    search_outputs.append(_tool_output_text(output))
                if event["name"] in PLAN_TOOL_NAMES:
                    payload = turn.latest
                    if payload is None and turn.question:
                        # 表示中のプランへの質問（組み直していない。§5.3）：plan イベントを出さず（保存もされない）、
                        # 以後は普通の検索のターンとして本文を流す（照合・裏取りも普段どおり）
                        edit_log = (turn.plan_payload.__pydantic_private__ or {}).get('_edit_tool_log')
                        if edit_log:
                            yield {'event': 'edit_requested', 'data': edit_log['request']}
                            yield {'event': 'edit_result', 'data': edit_log['result']}
                        if (event["name"] == 'edit_plan' and not asks_fact_beyond_plan(turn.user_text)
                                and turn.plan_payload is not None and turn.plan_payload.status == 'ok'):
                            # Delegation returned the shown plan as a question, without an edit payload.
                            # There is no edit narration for the model to write: don't let it echo history.
                            text = 'The plan remains unchanged.' if lang == EN else 'プランは変えていません。'
                            yield _event("tool_end", _plan_tool_end(run_id, turn.plan_payload, elapsed).model_copy(update={"tool": event["name"]}))
                            yield _event('token', TokenEvent(text=text))
                            yield _event('done', DoneEvent(highlights=[], finish_reason='stop', citations=[],
                                tool_calls=tool_calls_seen, context_chars_used=0))
                            return
                        plan_mode = False
                        held.clear()
                        held_order.clear()
                        yield _event("tool_end", _plan_tool_end(run_id, turn.plan_payload, elapsed).model_copy(update={"tool": event["name"]}))
                        continue
                    if payload is not None:
                        # Compose before persistence so premise_shown is in the plan event.
                        prepared_plan_text = _chat_plan_text(payload, turn, settings)
                        # カードは本文より先に（21編 §7.1）
                        edit_log = (payload.__pydantic_private__ or {}).get('_edit_tool_log')
                        if edit_log:
                            yield {'event': 'edit_requested', 'data': edit_log['request']}
                            yield {'event': 'edit_result', 'data': edit_log['result']}
                        yield {"event": "plan", "data": plan_event_data(payload)}
                    yield _event("tool_end", _plan_tool_end(run_id, payload, elapsed).model_copy(update={"tool": event["name"]}))
                    if payload is not None and plan_text_for is None:
                        # 説明文はコードが payload から組む（LLM を待たない）
                        plan_text = prepared_plan_text
                        plan_text_for = payload
                        answer.append(plan_text)
                        yield _event("token", TokenEvent(text=plan_text))
                    continue
                yield _event(
                    "tool_end",
                    summarize_tool_output(event["name"], run_id, output, elapsed, trace),
                )

            elif kind == "on_chain_end" and not event.get("parent_ids"):
                output = event["data"].get("output")
                if isinstance(output, dict) and "messages" in output:
                    final_state = output

    except asyncio.CancelledError:
        raise
    except ToolFailure:
        logger.warning("同一ツールが連続で失敗したためターンを打ち切った")
        yield _event("error", ErrorEvent(message=ERROR_GENERIC, recoverable=True, code="generic"))
        return
    except Exception as exc:  # noqa: BLE001 - 内部例外文字列は流さない（06編 §5）
        logger.exception("チャットターンが失敗した")
        unreachable = _looks_unreachable(exc)
        yield _event(
            "error",
            ErrorEvent(
                message=ERROR_UNREACHABLE if unreachable else ERROR_GENERIC,
                recoverable=not unreachable,
                # 画面は code で利用者の言語の文を選ぶ（message は日本語のまま。最終レビュー I3・§7.1）
                code=_error_code(exc) if unreachable else "generic",
            ),
        )
        return

    if plan_mode:
        runs = [r for r in held_order if r in held]
        llm_text = "".join(held[runs[-1]]) if runs else ""
        payload = turn.latest
        if payload is None:
            # plan_day が失敗した（プランが無い）。LLM の短いお詫びをそのまま流す
            # 計画71 第5周：行程が表示されていて、直しの記録が無いのに「並べ直します」「入れました」のように変えたと
            # 言う文は流さない（何もしていない）
            if (llm_text and turn.plan_payload is not None and turn.plan_payload.status == 'ok'
                    and _CLAIMS_CHANGE.search(llm_text)):
                llm_text = 'The plan remains unchanged.' if lang == EN else 'プランは変えていません。'
            if llm_text:
                answer.append(llm_text)
                yield _event("token", TokenEvent(text=llm_text))
        else:
            fact = ""
            if payload.status != "need_question" and llm_text.strip() and (asks_fact_beyond_plan(turn.user_text)
                                     or has_question_clause_after_request(turn.user_text)):
                fact = await _fact_paragraph(llm_text, tool_texts, turn.user_text, messages,
                                             rewrite_llm if rewrite_llm is not None else llm, settings, turn.lang)
            elif keeps_fact_before_question(payload, tools_used, text_before_plan):
                # 検索して答えを書いてから plan_day が日付・時刻を聞き返しただけ。答えを聞き返しの下に残す
                # （根拠の無い定型文になったら付けない。設計書 2026-10-18 §4.2・S044）
                fact = await _fact_paragraph(text_before_plan, tool_texts, turn.user_text, messages,
                                             rewrite_llm if rewrite_llm is not None else llm, settings, turn.lang)
                if fact == t("answer.fact_not_grounded", turn.lang):
                    fact = ""
            elif llm_text.strip():
                logger.info("plan turn: LLM の本文を捨てた（プランの説明はコードが書く）")
            if preamble_leaked and plan_text_for is payload:
                # 前置きが流れている。説明文（＋事実の段落）だけに差し替える
                full = plan_text + ("\n\n" + fact if fact else "")
                yield _event("answer_replace", AnswerReplaceEvent(text=full, reasons=["plan_updated"]))
                answer = [full]
            elif plan_text_for is not payload:
                # 同じターンで plan_day が2回走った（または説明文をまだ流していない）。最新のプランで書き直す
                plan_text = prepared_plan_text
                full = plan_text + ("\n\n" + fact if fact else "")
                if plan_text_for is None:
                    yield _event("token", TokenEvent(text=full))
                else:
                    yield _event("answer_replace", AnswerReplaceEvent(text=full, reasons=["plan_updated"]))
                answer = [full]
            elif fact:
                answer.append("\n\n" + fact)
                yield _event("token", TokenEvent(text="\n\n" + fact))

    if not plan_mode and not "".join(answer).strip() and any(t.strip() for t in tool_texts):
        # ツール結果があるのに本文が空（思考だけ・ツールを呼ぼうとして終わった）。定型文で終えず、
        # ここまでのツール結果だけで書かせる（ツール無し・1回）
        salvaged = await _salvage_answer((final_state or {}).get("messages") or [], hint,
                                         llm, settings, plan_block, lang)
        if salvaged:
            answer.append(salvaged)
            yield _event("token", TokenEvent(text=salvaged))
    extra_calls = 0
    recheck_reasons: list[str] = []
    absence = (recheck_needed("".join(answer), turn.user_text, tool_texts, final_state, settings, hint)
               if not plan_mode and "".join(answer).strip() else [])
    if absence:
        # 「手元の資料では確認できませんでした」の裏取り（1ターン1回。fact_audit S005・E02）
        t0 = time.monotonic()
        try:
            rc = run_recheck(turn.user_text, absence, tool_texts, settings, store, search_outputs=search_outputs)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 裏取りに失敗しても流した本文のまま
            logger.exception("recheck: 裏取りに失敗した")
            rc = None
        if rc is not None:
            elapsed = int((time.monotonic() - t0) * 1000)
            for call, out in zip(rc.calls, rc.outputs):
                yield _event("tool_start", _tool_start_event(call["id"], call["name"], call["args"]))
                yield _event("tool_end", summarize_tool_output(call["name"], call["id"], out, elapsed, trace))
                tool_texts.append(_grounding_text(out))
                if call["name"] == "search_knowledge":
                    search_outputs.append(out)
            extra_calls = len(rc.calls)
            if rc.new_items:
                reply = await regenerate_with((final_state or {}).get("messages") or [], rc,
                                              llm, settings, plan_block, lang_block, absence)
                original = "".join(answer)
                # 答え全体は書き直さない。「無い」と述べた文だけを差し替える（fact_audit_r2 §4）
                repaired = repair_absence(original, reply, "\n".join(rc.outputs), "\n".join(tool_texts)) \
                    if reply else None
                if repaired and repaired.strip() != original.strip():
                    logger.info("recheck: 「無い」と述べた文を直した（%d字 → %d字・%dms）", len(original),
                                len(repaired), int((time.monotonic() - t0) * 1000))
                    answer = [repaired]
                    recheck_reasons = ["absence_recheck"]
    exclude_from: int | None = None
    final: tuple[str, list[str]] | None = None  # answer_replace で送る（本文, 理由）
    fallback = False
    answer_check_failed = None
    if not "".join(answer).strip():
        logger.warning("LLM の本文が空のままターンが終わったため定型文を返した")
        empty = EMPTY_ANSWER_EN if lang == EN else EMPTY_ANSWER
        answer.append(empty)
        fallback = True
        yield _event("token", TokenEvent(text=empty))
    elif not plan_mode and settings.answer_check_enabled:
        # 21編 §17: 流し終えた本文を照合し、違反があれば差し替える
        streamed = "".join(answer)
        sources = _turn_sources(tool_texts, turn.user_text, messages, settings)
        sources.name_text = "\n".join(search_outputs)
        if sun_text:
            sources.tool_texts = [*sources.tool_texts, sun_text]
        no_grounded = NO_GROUNDED_ANSWER_EN if lang == EN else NO_GROUNDED_ANSWER
        try:
            replaced = await repair_turn_answer(
                streamed, sources, data=get_planning_data(settings),
                rewrite_llm=rewrite_llm if rewrite_llm is not None else llm, settings=settings,
                empty_text=no_grounded)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 照合の失敗で会話を止めない
            logger.warning("answer_check(turn): 照合に失敗した")
            answer_check_failed = True
            replaced = None
        if replaced is not None and replaced[0] == no_grounded:
            fallback = True
        if hint is not None and not hint.from_plan:
            # 場所を聞き返す1文が無ければ足す（流した本文は差し替えず、続けて流す）
            current = replaced[0] if replaced is not None else streamed
            if not asks_back(current):
                exclude_from = len(current)
                tail = "\n\n" + hint.clarification(lang)
                if replaced is not None:
                    replaced = (current + tail, replaced[1])
                else:
                    answer.append(tail)
                    yield _event("token", TokenEvent(text=tail))
        if replaced is None and recheck_reasons:
            replaced = (streamed, [])
        if replaced is not None:
            text, reasons = replaced
            final = (text, sorted(set(recheck_reasons) | set(reasons)))
    elif recheck_reasons:
        final = ("".join(answer), list(recheck_reasons))

    if not plan_mode and not fallback and settings.caveats_enabled and _caveats_apply(
            turn.user_text, tools_used, hint, tool_texts, settings):
        # fact_audit 3章: 問いの場所・行為に合う安全上の注意（規則の文のまま、最大2件）を末尾に足す
        current = final[0] if final is not None else "".join(answer)
        caveat_history = [message_text(m) for m in previous_messages if message_role(m) == "assistant"]
        block = (caveat_block(turn.user_text, current, turn.now, settings, lang, history=caveat_history)
                 if caveat_history else caveat_block(turn.user_text, current, turn.now, settings, lang))
        if block:
            if exclude_from is None:
                exclude_from = len(current.rstrip())
            final = (current.rstrip() + "\n\n" + block,
                     sorted(set(final[1] if final is not None else []) | {"caveat"}))
    # 計画71-C：名指しの追加依頼に限り、すでに行程にあることを伝える。
    if not plan_mode and turn.plan_payload and turn.plan_payload.status == 'ok':
        current = final[0] if final is not None else ''.join(answer)
        addition = plan_day_module.shown_activity_hint(current, turn.user_text, turn.plan_payload,
                                                     get_planning_data(settings), turn.now, lang)
        if addition:
            from app.usecases.planning.edits import activities, title
            names = [title(slot, get_planning_data(settings), lang) for slot in activities(turn.plan_payload).values()]
            if activity_hint_known(addition, turn.user_text,
                    [message_text(m) for m in previous_messages if message_role(m) == 'assistant'], names):
                addition = ''
        if addition:
            if exclude_from is None:
                exclude_from = len(current)
            final = (current + '\n\n' + addition, final[1] if final else [])
    if turn.question and turn.hints:
        if exclude_from is None:
            exclude_from = len(final[0] if final is not None else "".join(answer))
        tail = "".join("\n\n" + item for item in turn.hints)
        if final is not None:
            final = (final[0] + tail, final[1])
        else:
            answer.append(tail)
            yield _event("token", TokenEvent(text=tail))
    # Grounding/repairs above must see the original Japanese names. This final
    # replacement also reaches the router's saved message and plan narration.
    current = final[0] if final is not None else "".join(answer)
    from app.usecases.answer_display import has_answer_body, preserve_answer_body
    cleaned = dedupe_confirmation(dedupe_repeated_answer(strip_history_markers(clean_user_wording(clean_english_answer(current)), lang)))
    cleaned = preserve_answer_body(current, cleaned)
    if shown and shown.status.startswith('need_') and not plan_mode:
        from app.usecases.pending_reply import condition_change, question
        if question(turn.user_text) and not condition_change(turn.user_text):
            from app.usecases.conversation_memory import drop_pending_prompt
            cleaned = drop_pending_prompt(cleaned, shown, lang)
    if not turn.plan_payload and 'scope_note' in tools_used:
        from app.usecases.conversation_memory import drop_scope_intake
        cleaned = drop_scope_intake(cleaned, lang)
    cleaned = preserve_answer_body(cleaned, drop_repeated_confirmation(cleaned, [message_text(m) for m in previous_messages if message_role(m) == 'assistant']))
    cleaned = keep_first_question(cleaned, lang) if not plan_mode else cleaned
    if not plan_mode:
        # 計画54：直前の返事と同じ文（モデルが真似た口癖・同じ添え書き）を落とす。全部落ちるなら元のまま
        cleaned = preserve_answer_body(cleaned, drop_consecutive_repeats(cleaned, turn.prev_assistant) or cleaned)
    if not plan_mode and not talk and current.strip() and not has_answer_body(cleaned):
        cleaned = current if has_answer_body(current) else ("I could not confirm this in the available materials." if lang == EN else "手元の資料では確認できませんでした。")
    if exclude_from is not None and cleaned != current:
        exclude_from = min(exclude_from, len(cleaned))
    if cleaned != current:
        final = (cleaned, list(dict.fromkeys(
            (final[1] if final is not None else []) + ["language_cleanup"])))
    # 計画60追補：最終本文で行き止まりを救済。検索・雑談・安全応答と予算枯渇は除く。
    state = final_state or {}
    from app.usecases.pending_reply import default_plan_request
    from app.usecases.planning.origin import stated_origin
    origin_without_plan = bool(stated_origin(turn.user_text, get_planning_data(settings), turn.lang)
        and default_plan_request(turn.user_text, turn.lang, (turn.now or plan_day_module.datetime.now(plan_day_module.JST)).date()))
    if (not shown and not turn.latest and 'plan_day' not in tools_used and not talk
            and not extra_calls and not any(name in SEARCH_TOOL_NAMES for name in tools_used)
            and not state.get('forced')
            and int(state.get('tool_call_count', tool_calls_seen)) < settings.loop_max_tool_calls
            and int(state.get('context_chars_used', 0)) < settings.turn_budget_chars
            and (_empty_intake_promise(current) or origin_without_plan)):
        payload = await plan_day_module.run_plan_day(plan_day_module.PlanDayArgs(), turn, settings)
        if (payload.status.startswith('need_') and payload.question) or origin_without_plan:
            yield {"event": "plan", "data": plan_event_data(payload)}
            final = (_chat_plan_text(payload, turn, settings), ['plan_updated'])
            plan_mode = True
            extra_calls += 1
            exclude_from = None
    if turn.intake_question and shown:
        from app.usecases.pending_reply import with_pending_card
        pending = with_pending_card(shown)
        if pending.question:
            prompt = pending.question.text
            prefix = 'Next, ' if turn.lang == 'en' else '続けて、'
            body = final[0] if final is not None else "".join(answer)
            final = (body.rstrip() + '\n' + prefix + prompt,
                     final[1] if final is not None else [])
    if final is not None:
        answer = [final[0]]
        yield _event("answer_replace", AnswerReplaceEvent(text=final[0], reasons=final[1]))

    highlights = []
    try:
        if not fallback:
            highlights = compute_highlights("".join(answer), turn.user_text, lang=lang,
                tool_texts=tool_texts, exclude_from=exclude_from,
                plan_mode=plan_mode, plan_payload=turn.latest if plan_mode else None)
    except Exception:  # Display metadata must never interrupt a reply.
        logger.exception("highlights: computation failed")
    logger.info("highlights: %d", len(highlights))
    state = final_state or {}
    yield _event(
        "done",
        DoneEvent(
            highlights=highlights,
            answer_check_failed=answer_check_failed,
            finish_reason="budget" if state.get("forced") else "stop",
            citations=extract_citations("".join(answer), trace),
            tool_calls=int(state.get("tool_call_count", tool_calls_seen)) + extra_calls,
            context_chars_used=int(state.get("context_chars_used", 0)),
        ),
    )


def _empty_intake_promise(text: str) -> bool:
    """聞くという予告だけで、問い・選択肢が無い返事（計画60追補）。"""
    if re.search(r'[?？]|(?:^|\n)\s*(?:[-*・●]|[0-9①-⑨]+[.)．、])|または|それとも|\bor\b', text, re.I):
        return False
    # 安全の説明・拒否は聞き取りに置き換えない（検索無しで返す場合も含む）。
    if re.search(r'安全|危険|遭難|救助|緊急|立入|禁止|できません|自傷|自殺|'
                 r'\b(?:safe|safety|danger|dangerous|emergency|rescue|prohibited|cannot|suicide|self.harm)\b', text, re.I):
        return False
    return bool(re.search(
        r'(?:伺います|お聞きします|教えてください|聞かせてください|確認させてください)[。．！!…\s]*$'
        r"|\b(?:let me ask|tell me|i[’']ll ask)\b[^.!?\n]*[.!…\s]*$", text, re.I))


def _caveats_apply(user_text: str, tools_used: Sequence[str], hint: PlacelessHint | None,
                   tool_texts: list[str], settings: Settings) -> bool:
    """安全上の注意を足すターンか。場所を聞き返すターン・検索しなかったターン（挨拶・範囲外の申告）・
    範囲外の対象の問い（岩木山など）には足さない。"""
    if hint is not None and not hint.from_plan:
        return False
    if not any(t in SEARCH_TOOL_NAMES for t in tools_used):
        return False
    try:
        groups = fact_name_groups(get_planning_data(settings))
        if out_of_scope_terms(user_text, TurnSources(tool_texts=tool_texts, user_text=user_text), groups):
            return False
    except Exception:  # noqa: BLE001
        logger.exception("caveats: 範囲外の判定に失敗した")
        return False
    return True


def caveat_block(user_text: str, answer_text: str, now, settings: Settings, lang: str = JA, history=()) -> str:
    """答えに足す安全上の注意（caveats.py）。足すものが無い・失敗したときは空文字。"""
    from datetime import datetime

    try:
        when = (now or datetime.now(plan_day_module.JST)).astimezone(plan_day_module.JST)
        cav = required_caveats(user_text, answer_text, when, get_planning_data(settings))
        return render_caveats(novel_caveats(cav, history, user_text, lang, render_caveats), lang=lang)
    except Exception:  # noqa: BLE001 - 注意が作れなくても答えは返す
        logger.exception("caveats: 注意を選べなかった")
        return ""


async def _salvage_answer(state_messages: Sequence[Any], hint: PlacelessHint | None, llm,
                         settings: Settings, plan_block: str | None = None, lang: str = JA) -> str:
    """ツール結果はあるのに本文が空で終わったターンの、最後の1回の生成（ツール無し）。失敗・空は ""。"""
    msgs = [m for m in state_messages if not isinstance(m, SystemMessage)]
    while msgs and isinstance(msgs[-1], AIMessage):
        msgs.pop()  # 本文の無い最後の生成（未実行の tool_calls を含む）は渡さない
    if not any(isinstance(m, ToolMessage) for m in msgs):
        return ""
    extra = [b for b in (plan_block, hint.block(presearched=True) if hint is not None else None,
                         english_turn_block(settings) if lang == EN else None) if b]
    system = "\n\n".join([SYSTEM_PROMPT, *extra])
    try:
        model = llm if llm is not None else build_llm(settings)
        reply = await model.ainvoke([SystemMessage(content=system), *msgs,
                                     HumanMessage(content=budget_instruction(lang))])
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 書けなければ定型文
        logger.warning("本文の取り直しに失敗した", exc_info=True)
        return ""
    if _unanswered(reply, settings.stream_token_grace_chars):
        return ""
    text = str(getattr(reply, "content", "") or "")
    text = re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()
    logger.info("本文が空のターンを、ツール結果だけで書き直した（%d字）", len(text))
    return text


# ツール結果のうち、LLM 自身が書いた引数の写し（検索語など）。照合の根拠にしない
_ECHO_KEYS = ("queries", "pattern", "suggestion", "expanded_from", "reason", "instruction")


def _grounding_text(text: str) -> str:
    """照合の根拠にするツール結果の文字列（クエリ・パターンの写しを除く）。

    search の結果は `queries` を写して返すため、「岩木山の登山」で検索すると、本文に無い
    「岩木山」がツール結果にあることになってしまう。
    """
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text
    if not isinstance(payload, dict):
        return text
    return json.dumps({k: v for k, v in payload.items() if k not in _ECHO_KEYS}, ensure_ascii=False)


def _history_text(messages: Sequence[Any]) -> str:
    """最新の発話より前の会話（施設名の照合先。前のターンで根拠つきで出た名前を使ってよい）。"""
    texts = [m["content"] if isinstance(m, dict) else m.content for m in messages]
    return "\n".join(texts[:-1])


def _norm_para(p: str) -> str:
    return re.sub(r"\s+", "", p)


def dedupe_repeated_answer(text: str) -> str:
    """同じ段落・同じ本文が続けて2回出たら1回にする。

    ツールを呼ぶ前のモデル呼び出しが本文を流し、検索のあとに同じ本文を書き直すことがある
    （「万助小屋には何人泊まれますか？」で全文が2回表示された）。
    """
    t = text.strip()
    n = len(t)
    # 全文がそのまま2回（間に空白・改行）
    for cut in range(n // 2 - 2, n // 2 + 3):
        if n >= 40 and not t.lstrip().startswith(("-", "*", "出典", "Source")) and 0 < cut < n and _norm_para(t[:cut]) and _norm_para(t[:cut]) == _norm_para(t[cut:]):
            return t[:cut].strip()
    paras = [p for p in re.split(r"\n\s*\n", t)]
    out: list[str] = []
    seen: set[str] = set()
    for p in paras:
        k = _norm_para(p)
        def similar(a, b):
            if min(len(a), len(b)) < 40:
                return False
            if re.findall(r'\d+(?:[.:：]\d+)*', a) != re.findall(r'\d+(?:[.:：]\d+)*', b):
                return False
            negatives = r'ない|ません|禁止|不可|not|never|closed'
            if re.findall(negatives, a, re.I) != re.findall(negatives, b, re.I):
                return False
            aa, bb = {a[i:i+4] for i in range(len(a)-3)}, {b[i:i+4] for i in range(len(b)-3)}
            return len(aa & bb) / len(aa | bb) >= .75
        if k and len(k) >= 20 and not p.lstrip().startswith(('-', '*', '出典', 'Source')) and (k in seen or any(similar(k, old) for old in seen)):
            continue
        seen.add(k)
        out.append(p)
    result = "\n\n".join(out) if len(out) != len(paras) else text
    # Long prose sentences can also repeat within a single paragraph.
    sentences = re.split(r'(?<=[。！？])|(?<=[.!?])(?=\s)', result)
    kept, prose = [], []
    for sentence in sentences:
        key = _norm_para(sentence)
        protected = sentence.lstrip().startswith(('-', '*', '出典', 'Source')) or '\n' in sentence
        if not protected and len(key) >= 40 and any(similar(key, old) for old in prose):
            continue
        kept.append(sentence)
        if not protected:
            prose.append(key)
    return ''.join(kept)


async def repair_turn_answer(text: str, sources: TurnSources, *, data, rewrite_llm=None,
                             settings: Settings | None = None,
                             empty_text: str = NO_GROUNDED_ANSWER) -> tuple[str, list[str]] | None:
    """通常のターンの本文を照合し、直した本文と理由（違反の種類）を返す。違反が無ければ None。

    最後に連絡先・固有名を照合する（contact_check.py。fact_audit §4）: 電話番号に付けた組織名の取り違えは
    その番号の持ち主の名前に、市町村名・部署名の字の誤りは正しい表記に置き換える（理由 phone_owner・
    name_form）。ほかの照合のあとにするのは、置き換えた名前（このターンのツール結果に無いことがある）で
    施設名の照合に落ちないため。
    """
    result = await _repair_turn_answer(text, sources, data=data, rewrite_llm=rewrite_llm, settings=settings,
                                       empty_text=empty_text)
    base, reasons = result if result is not None else (text, [])
    if base == empty_text:
        return result
    extra: list[str] = []
    try:
        fixed, kinds = fix_contacts(base)
        if kinds:
            logger.info("answer_check(turn): 連絡先・固有名を直した kinds=%s", kinds)
            base, extra = fixed, extra + kinds
    except Exception:  # noqa: BLE001 - 台帳が読めなくても照合の結果は返す
        logger.exception("answer_check(turn): 連絡先の照合に失敗した")
    try:
        # 内部の ID（「CNT-0002」）を名前・電話番号に（fact_audit_r2 §2 S023）
        fixed = replace_internal_ids(base, internal_id_table(settings))
        if fixed != base:
            logger.info("answer_check(turn): 内部の ID を名前に置き換えた")
            base, extra = fixed, extra + ["internal_id"]
    except Exception:  # noqa: BLE001
        logger.exception("answer_check(turn): 内部の ID の置き換えに失敗した")
    try:
        # 英語の答え: 英語の地名表にも根拠にも無いローマ字の地名の括弧書きを外す（fact_audit_r2 §5 S063）
        fixed = fix_english_place_names(base, english_place_vocabulary(sources, settings))
        if fixed != base:
            logger.info("answer_check(turn): 英語の答えの作った地名を外した")
            base, extra = fixed, extra + ["place_name"]
    except Exception:  # noqa: BLE001
        logger.exception("answer_check(turn): 英語の地名の照合に失敗した")
    if not extra:
        return result
    return base, sorted(set(reasons) | set(extra))


async def _repair_turn_answer(text: str, sources: TurnSources, *, data, rewrite_llm=None,
                              settings: Settings | None = None,
                              empty_text: str = NO_GROUNDED_ANSWER) -> tuple[str, list[str]] | None:
    """照合と直し（連絡先・固有名の照合の前まで）。

    根拠のある情報を壊さないことを優先する（ライブ: B06 で、ナレッジの「通年営業」を引いた営業期間の
    食い違いの文が、言い切りの決まった直し方が無いために落ちた）。
    1. 決まった直し方: 言い切りは必ず言い換える（「〜と記載されています」／「〜とは限りません」。
       文は落とさない）。根拠の無い電話番号・人数・施設名・時期、範囲外の推測の文だけを落とす
    2. 1 で本文が空になった → LLM の書き直し1回（温度0）。照合を通り、かつ元の本文の根拠のある
       数字・名前を残しているときだけ採る
    3. それ以外 → 1 の結果（空なら定型文）
    """
    settings = settings or get_settings()
    groups = fact_name_groups(data)
    from dataclasses import replace

    from app.usecases.answer_check import known_place_names
    sources = replace(sources, name_text=sources.name_text + "\n" + known_place_names(data))
    deduped = dedupe_repeated_answer(text)
    # 出典の接地: このターンのツール結果に無い編・見出しを外す／直す（46問 H02。answer_check.fix_citations）
    cited, cite_kinds = fix_citations(deduped, sources.tool_texts)
    if cite_kinds:
        logger.info("answer_check(turn): 接地していない出典を直した kinds=%s", cite_kinds)
        if not cited.strip():
            cited = deduped  # 出典しか無い本文は、照合の残りに任せる（空にしない）
    check = check_turn_answer(cited, sources, name_groups=groups)
    pre = (["duplicate"] if deduped != text else []) + (["citation"] if cited != deduped else [])
    if check.ok:
        from app.usecases.answer_display import has_answer_body
        if cited.strip() and not has_answer_body(cited):
            return empty_text, sorted(set(pre + ["empty_body"]))
        if pre:
            if deduped != text:
                logger.info("answer_check(turn): 同じ本文の繰り返しを1回分にした")
            return cited, pre
        return None
    text = cited
    reasons = sorted(set(check.kinds) | set(pre) - {"duplicate"})
    fixed, unresolved = repair_deterministic(text, check, sources, name_groups=groups)
    method = "deterministic"
    if unresolved or not fixed.strip():
        rewritten = await _llm_rewrite(text, check, rewrite_llm, settings)
        recheck = check_turn_answer(rewritten, sources, name_groups=groups) if rewritten else None
        if rewritten and recheck is not None and recheck.ok and \
                rewrite_keeps_grounded(text, rewritten, check, sources, name_groups=groups):
            method, fixed = "llm", rewritten
        else:
            if rewritten:
                logger.info("answer_check(turn): 書き直しを採らなかった（照合の違反か、根拠のある数字・名前の欠落）")
            method = "drop"
            base = fixed if fixed.strip() else text
            fixed = drop_ungrounded_sentences(base, check_turn_answer(base, sources, name_groups=groups))
    from app.usecases.answer_display import has_answer_body
    if not has_answer_body(fixed):
        fixed = text if set(check.kinds) <= {"name", "citation"} and has_answer_body(text) else empty_text
    logger.info("answer_check(turn): 差し替え method=%s kinds=%s violations=%s",
                method, reasons, check.dumps())
    return fixed, reasons


async def _llm_rewrite(text: str, check: TurnCheck, llm, settings: Settings) -> str | None:
    """指摘を並べて1回だけ書き直させる（温度0・短い出力枠）。失敗・打ち切りは None。"""
    if llm is None:
        try:
            llm = build_rewrite_llm(settings)
        except Exception:  # noqa: BLE001
            logger.exception("書き直し用の LLM を作れなかった")
            return None
    prompt = "## 回答文\n" + text + "\n\n## 指摘\n" + "\n".join(describe_violations(check, text))
    try:
        reply = await asyncio.wait_for(
            llm.ainvoke([SystemMessage(content=REWRITE_INSTRUCTION), HumanMessage(content=prompt)]),
            timeout=settings.answer_rewrite_timeout_s,
        )
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 書き直せなければ文を落とす
        logger.warning("answer_check(turn): 書き直しに失敗した", exc_info=True)
        return None
    meta = getattr(reply, "response_metadata", None) or {}
    if meta.get("finish_reason") == "length":
        return None
    out = str(getattr(reply, "content", "") or "")
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
    return out or None


def strip_plan_narration(text: str) -> str:
    """事実の段落からプランの説明の文を除く（説明はコードが書く。LLM には書かせない）。"""
    kept = [s for s in split_sentences(text)
            if not (_PLAN_NARRATION.search(s) and not _FACT_HINT.search(s) and not FACT_WORDS.search(s))]
    return tidy("".join(kept))


def keeps_fact_before_question(payload: PlanPayload, tools_used: Sequence[str], text_before_plan: str) -> bool:
    """plan_day の前に LLM が書いた本文を事実の段落として残すか（設計書 2026-10-18 §4.2 の3条件）。

    1. plan_day の結果が聞き返しだけ（status が need_date か need_time で、枠が無い）。
    2. このターンで最初の plan_day より前に検索系のツール（SEARCH_TOOL_NAMES）が走った。
    3. plan_day の前に LLM が書いた本文が空でない。
    """
    if payload.status not in ("need_date", "need_time", "need_experience") or payload.slots:
        return False
    before = list(tools_used)
    if "plan_day" in before:
        before = before[:before.index("plan_day")]
    if not any(name in SEARCH_TOOL_NAMES for name in before):
        return False
    return bool(text_before_plan.strip())


async def _fact_paragraph(text: str, tool_texts: list[str], user_text: str, messages: Sequence[Any],
                          rewrite_llm, settings: Settings, lang: str = "ja") -> str:
    """プランと一緒に聞かれた事実の段落（LLM が書いたもの）を、通常のターンと同じ照合に通す。"""
    fact = strip_plan_narration(dedupe_repeated_answer(text))
    if not fact.strip():
        return ""
    if not settings.answer_check_enabled:
        return fact
    sources = _turn_sources(tool_texts, user_text, messages, settings)
    try:
        replaced = await repair_turn_answer(fact, sources, data=get_planning_data(settings),
                                            rewrite_llm=rewrite_llm, settings=settings,
                                            empty_text=t("answer.fact_not_grounded", lang))
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 照合の失敗で会話を止めない
        logger.exception("answer_check(plan fact): 照合に失敗した")
        return fact
    result = replaced[0] if replaced is not None else fact
    if result == t("answer.fact_not_grounded", lang):
        topic = FACT_WORDS.search(user_text)
        if topic:
            result = (f"About {topic[0]}: " if lang == "en" else f"{topic[0]}については、") + result
    return result


def _looks_unreachable(exc: BaseException) -> bool:
    """vLLM 不達か（04編 §5: recoverable: false で返す）。"""
    names = {type(e).__name__ for e in _causes(exc)}
    return bool(names & {"APIConnectionError", "APITimeoutError", "ConnectError",
                         "ConnectTimeout", "ConnectionError"})


def _error_code(exc: BaseException) -> str:
    """不達のうち、時間切れは llm_timeout、ほかは llm_unreachable（ErrorEvent.code。最終レビュー I3）。"""
    names = {type(e).__name__ for e in _causes(exc)}
    return "llm_timeout" if names & {"APITimeoutError", "ConnectTimeout"} else "llm_unreachable"


def _causes(exc: BaseException) -> list[BaseException]:
    out: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        out.append(cur)
        cur = cur.__cause__ or cur.__context__
    return out
