"""LangGraph ループと SSE 変換（03編 §3・04編 §2.2）。LLM はフェイクに差し替える。"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field, PrivateAttr

from app.core.settings import Settings
from app.schemas.knowledge import GrepMatch, GrepResult, SearchResult
from app.usecases.chat_turn import (
    AnswerStreamer,
    _ToolTrace,
    extract_citations,
    stream_chat_turn,
    summarize_tool_output,
)
from tests.test_tools import FakeStore, hit


class ScriptedChatModel(BaseChatModel):
    """台本どおりに応答するフェイク。tool_calls はチャンクとして流し、実際の解析経路を通す。"""

    script: list[dict] = Field(default_factory=list)
    seen_tools: list[Any] = Field(default_factory=list)
    seen_tool_choice: list[Any] = Field(default_factory=list)
    seen_messages: list[list[BaseMessage]] = Field(default_factory=list)
    _cursor: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools], **kwargs)

    def _next(self, messages: list[BaseMessage], kwargs: dict) -> dict:
        self.seen_messages.append(list(messages))
        self.seen_tools.append(kwargs.get("tools"))
        self.seen_tool_choice.append(kwargs.get("tool_choice"))
        step = self.script[min(self._cursor, len(self.script) - 1)]
        self._cursor += 1
        return step

    def _chunks(self, step: dict) -> Iterator[ChatGenerationChunk]:
        if step.get("tool_calls"):
            if step.get("preamble"):  # ツール引数生成中の本文（流してはいけない）
                yield ChatGenerationChunk(message=AIMessageChunk(content=step["preamble"]))
            for i, call in enumerate(step["tool_calls"]):
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_call_chunks=[{
                            "name": call["name"],
                            "args": json.dumps(call["args"], ensure_ascii=False),
                            "id": call.get("id", f"call_{i}"),
                            "index": i,
                            "type": "tool_call_chunk",
                        }],
                    )
                )
            return
        text = step.get("content", "")
        for i in range(0, len(text), 8):
            yield ChatGenerationChunk(message=AIMessageChunk(content=text[i:i + 8]))

    def _stream(self, messages, stop=None, run_manager: CallbackManagerForLLMRun | None = None,
                **kwargs) -> Iterator[ChatGenerationChunk]:
        for chunk in self._chunks(self._next(messages, kwargs)):
            if run_manager:
                run_manager.on_llm_new_token(chunk.text, chunk=chunk)
            yield chunk

    async def _astream(self, messages, stop=None,
                       run_manager: AsyncCallbackManagerForLLMRun | None = None,
                       **kwargs) -> AsyncIterator[ChatGenerationChunk]:
        for chunk in self._chunks(self._next(messages, kwargs)):
            if run_manager:
                await run_manager.on_llm_new_token(chunk.text, chunk=chunk)
            yield chunk

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        merged: AIMessageChunk | None = None
        for chunk in self._chunks(self._next(messages, kwargs)):
            merged = chunk.message if merged is None else merged + chunk.message
        message = AIMessage(**(merged or AIMessageChunk(content="")).model_dump(
            exclude={"type", "id", "tool_call_chunks"}))
        return ChatResult(generations=[ChatGeneration(message=message)])


ANSWER = (
    "丸池様の水が青く見えるのは、湧水の透明度と光の散乱によるものと記載されています"
    "（出典: 06_水環境と湧水.md > 4. 主要湧水地 > 4.3 丸池様）。"
    "実際の見え方は天候により変わるため、一次情報をご確認ください。"
)

SEARCH_STEP = {
    "tool_calls": [{"name": "search_knowledge", "args": {"queries": ["丸池様の水が青い理由"]},
                    "id": "call_a"}]
}


async def collect(**kwargs) -> list[dict]:
    return [e async for e in stream_chat_turn(**kwargs)]


def kinds(events: list[dict]) -> list[str]:
    return [e["event"] for e in events]


def only(events: list[dict], kind: str) -> list[dict]:
    return [e["data"] for e in events if e["event"] == kind]


@pytest.fixture
def store() -> FakeStore:
    return FakeStore(
        SearchResult(hits=[hit()]),
        GrepResult(matches=[GrepMatch(doc="09_年間カレンダーと運行営業期間.md",
                                      heading_path=["5. 山小屋の開設期間"],
                                      line="| 祓川ヒュッテ | 通年 |",
                                      context="| 祓川ヒュッテ | 通年 |",
                                      match_count_in_doc=3)],
                   total_matches=12),
    )


# --- SSE イベント列（04編 §2.2）----------------------------------------------


@pytest.mark.asyncio
async def test_tool_call_then_answer(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}],
                           llm=llm, store=store)

    assert kinds(events)[0] == "tool_start"
    assert kinds(events)[1] == "tool_end"
    assert kinds(events)[-1] == "done"
    assert "token" in kinds(events)

    (start,) = only(events, "tool_start")
    assert start["tool"] == "search_knowledge"
    assert start["queries"] == ["丸池様の水が青い理由"]
    assert start["label"].startswith("鳥海の情報を探しています: ")

    (end,) = only(events, "tool_end")
    assert end["id"] == start["id"]  # run_id で start/end が対応する（04編 §4.5-2）
    assert end["hit_count"] == 1 and end["no_hit"] is False
    assert end["top_score"] == 0.91
    assert end["docs"] == ["06_水環境と湧水.md"]
    assert "elapsed_ms" in end

    assert "".join(t["text"] for t in only(events, "token")) == ANSWER

    (done,) = only(events, "done")
    assert done["highlights"] == []
    assert done["finish_reason"] == "stop"
    assert done["tool_calls"] == 1
    assert done["context_chars_used"] > 0
    assert done["citations"] == [
        {"doc": "06_水環境と湧水.md", "heading_path": ["4. 主要湧水地", "4.3 丸池様"]}
    ]


@pytest.mark.asyncio
async def test_no_tool_call_for_out_of_scope(store):
    llm = ScriptedChatModel(script=[{"content": "私は鳥海国定公園のご案内が専門です。"}])
    events = await collect(messages=[{"role": "user", "content": "今日の献立は？"}],
                           llm=llm, settings=Settings(force_first_tool_call=False),
                           store=store)
    assert kinds(events) == ["token", "done"]
    assert store.search_calls == []
    assert only(events, "done")[0]["tool_calls"] == 0


@pytest.mark.asyncio
async def test_first_llm_call_forces_a_tool_call(store):
    """05編 §7.1-1: ターン最初の生成だけ tool_choice=required（未検索回答の構造的防止）。"""
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}],
                  llm=llm, store=store)
    assert llm.seen_tool_choice == ["required", None]  # 2回目以降は auto に戻す


@pytest.mark.asyncio
async def test_force_first_tool_call_can_be_disabled(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}],
                  llm=llm, settings=Settings(force_first_tool_call=False), store=store)
    assert llm.seen_tool_choice == [None, None]


@pytest.mark.asyncio
async def test_scope_note_reports_out_of_scope_without_searching(store):
    """挨拶・範囲外は scope_note で抜ける（検索は走らない）。"""
    step = {"tool_calls": [{"name": "scope_note", "args": {"reason": "挨拶"}, "id": "c1"}]}
    llm = ScriptedChatModel(script=[step, {"content": "こんにちは。鳥海国定公園のご案内をします。"}])
    events = await collect(messages=[{"role": "user", "content": "こんにちは"}],
                           llm=llm, store=store)
    (start,) = only(events, "tool_start")
    assert start["tool"] == "scope_note" and start["label"] == "ご案内できる範囲かを確かめています"
    assert store.search_calls == [] and store.grep_calls == []
    assert only(events, "done")[0]["citations"] == []


@pytest.mark.asyncio
async def test_grep_tool_end_fields(store):
    step = {"tool_calls": [{"name": "grep_knowledge", "args": {"pattern": "祓川ヒュッテ"},
                            "id": "call_g"}]}
    llm = ScriptedChatModel(script=[step, {"content": "祓川ヒュッテについて記載があります。"}])
    events = await collect(messages=[{"role": "user", "content": "祓川ヒュッテは？"}],
                           llm=llm, store=store)
    (start,) = only(events, "tool_start")
    assert start["pattern"] == "祓川ヒュッテ"
    (end,) = only(events, "tool_end")
    assert end["total_matches"] == 12 and end["hit_count"] == 1
    assert "top_score" not in end


@pytest.mark.asyncio
async def test_two_tools_in_one_turn(store):
    """03編 §3 制約⑥: 同一ターンでの search と grep の併用。"""
    step = {"tool_calls": [
        {"name": "grep_knowledge", "args": {"pattern": "祓川ヒュッテ"}, "id": "c1"},
        {"name": "search_knowledge", "args": {"queries": ["祓川ヒュッテの雰囲気"]}, "id": "c2"},
    ]}
    llm = ScriptedChatModel(script=[step, {"content": "記載があります。"}])
    events = await collect(messages=[{"role": "user", "content": "祓川ヒュッテは予約が要る？"}],
                           llm=llm, store=store)
    assert [e["tool"] for e in only(events, "tool_start")] == ["grep_knowledge", "search_knowledge"]
    assert only(events, "done")[0]["tool_calls"] == 2


# --- token は最終応答のみ（04編 §2.2）----------------------------------------


@pytest.mark.asyncio
async def test_identical_search_calls_in_one_batch_run_once(store):
    """対話試験 2026-10-19（L2-JA-PREF-002）：重複検索も全 ID に応答し、実行は1回。"""
    step = {"tool_calls": [
        {"name": "search_knowledge", "id": f"s{i}", "args": args}
        for i, args in enumerate([
            {"queries": ["丸池様の水が青い理由"], "top_k": 5},
            {"top_k": 5, "queries": ["丸池様の水が青い理由"]},
            {"queries": ["丸池様の水が青い理由"], "top_k": 5},
        ])
    ]}
    llm = ScriptedChatModel(script=[step, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}],
                           llm=llm, store=store)
    assert len(only(events, "tool_start")) == 1
    assert only(events, "done")[0]["tool_calls"] == 1
    replies = [m for m in llm.seen_messages[1] if getattr(m, "tool_call_id", None)]
    assert [m.tool_call_id for m in replies] == ["s0", "s1", "s2"]


@pytest.mark.asyncio
async def test_tool_argument_tokens_are_not_streamed(store):
    step = dict(SEARCH_STEP, preamble="検索します。少々お待ちください。")
    llm = ScriptedChatModel(script=[step, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}],
                           llm=llm, store=store)
    text = "".join(t["text"] for t in only(events, "token"))
    assert "少々お待ちください" not in text
    assert text == ANSWER


def test_streamer_drops_thinking_and_tool_runs():
    streamer = AnswerStreamer(grace_chars=4)
    out: list[str] = []
    for piece in ["<think>ま", "ず検索", "</think>", "答えは", "こうです"]:
        out += streamer.feed("r1", AIMessageChunk(content=piece))
    out += streamer.close("r1")
    assert "".join(out) == "答えはこうです"
    assert "まず検索" not in "".join(out)

    tool_run = AIMessageChunk(content="", tool_call_chunks=[
        {"name": "search_knowledge", "args": "{}", "id": "x", "index": 0,
         "type": "tool_call_chunk"}])
    assert streamer.feed("r2", AIMessageChunk(content="調べ")) == []  # 猶予窓に保留中
    assert streamer.feed("r2", tool_run) == []
    assert streamer.close("r2") == []  # 破棄される


def test_streamer_drops_tool_call_json_leaked_into_the_body():
    """05編 §2.2.1: `<tool_call>` 開始タグを欠いた生成は本文として流さない。"""
    streamer = AnswerStreamer(grace_chars=48)
    out: list[str] = []
    for piece in [' slugg\n{"name": "grep_knowledge", ', '"arguments": {"pattern": "滝の小屋"}}\n</tool_call>']:
        out += streamer.feed("r1", AIMessageChunk(content=piece))
    out += streamer.close("r1")
    assert out == []

    short = AnswerStreamer(grace_chars=48)  # 猶予窓に届かないまま終わる場合も落とす
    short.feed("r2", AIMessageChunk(content='{"name": "search_knowledge"}'))
    assert short.close("r2") == []

    normal = AnswerStreamer(grace_chars=8)  # 通常の本文は素通し
    text = "".join(normal.feed("r3", AIMessageChunk(content="滝の小屋の定員は20名です。")))
    assert text.startswith("滝の小屋")


def test_streamer_ignores_reasoning_content():
    streamer = AnswerStreamer(grace_chars=0)
    chunk = AIMessageChunk(content="本文", additional_kwargs={"reasoning_content": "内心の声"})
    assert streamer.feed("r", chunk) == ["本文"]


# --- 二重予算（03編 §3）------------------------------------------------------


@pytest.mark.asyncio
async def test_call_budget_forces_an_answer(store):
    settings = Settings(loop_max_tool_calls=2)
    llm = ScriptedChatModel(script=[SEARCH_STEP, SEARCH_STEP, SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=llm, settings=settings, store=store)
    assert len(only(events, "tool_start")) == 2  # 3回目は実行されない
    done = only(events, "done")[0]
    assert done["finish_reason"] == "budget"
    assert done["tool_calls"] == 2
    # 強制回答の生成ではツールを渡さない（＝必ず本文で返させる）
    assert llm.seen_tools[-1] is None
    assert any("これ以上の検索はできません" in str(m.content)
               for m in llm.seen_messages[-1])


@pytest.mark.asyncio
async def test_char_budget_forces_an_answer(store):
    settings = Settings(context_char_budget=200)  # 1回で使い切る
    llm = ScriptedChatModel(script=[SEARCH_STEP, SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=llm, settings=settings, store=store)
    assert len(only(events, "tool_start")) == 1
    assert only(events, "done")[0]["finish_reason"] == "budget"


@pytest.mark.asyncio
async def test_retry_uses_the_smaller_top_k(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, SEARCH_STEP, {"content": ANSWER}])
    await collect(messages=[{"role": "user", "content": "丸池様は？"}], llm=llm, store=store)
    assert [c[1] for c in store.search_calls] == [5, 3]  # TOP_K_DEFAULT → TOP_K_RETRY


@pytest.mark.asyncio
async def test_seen_chunks_survive_across_tool_calls(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=llm, store=store)
    tool_messages = [m for m in llm.seen_messages[-1] if getattr(m, "type", "") == "tool"]
    assert "(既出: 06_水環境と湧水.md > 4. 主要湧水地 > 4.3 丸池様)" in tool_messages[1].content
    assert len(only(events, "tool_end")) == 2


# --- 例外（04編 §5）----------------------------------------------------------


class BoomStore(FakeStore):
    def search(self, queries, top_k=None):
        raise RuntimeError("インデックス破損")


@pytest.mark.asyncio
async def test_tool_error_keeps_the_loop_going():
    store = BoomStore()
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": "確認できませんでした。"}])
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=llm, store=store)
    assert kinds(events)[-1] == "done"  # ループは続き、回答で終わる
    assert any("失敗" in str(m.content) for m in llm.seen_messages[-1])
    # 失敗しても tool_end は必ず出す（UI のバッジが回りっぱなしにならない）
    assert kinds(events)[:2] == ["tool_start", "tool_end"]
    assert only(events, "tool_end")[0]["no_hit"] is True


@pytest.mark.asyncio
async def test_two_consecutive_tool_errors_abort_with_error():
    store = BoomStore()
    llm = ScriptedChatModel(script=[SEARCH_STEP, SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=llm, store=store)
    assert kinds(events)[-1] == "error"
    assert only(events, "error")[0]["recoverable"] is True
    assert "インデックス破損" not in json.dumps(events, ensure_ascii=False)  # 内部例外は流さない


class DeadModel(ScriptedChatModel):
    async def _astream(self, *a, **kw):
        from openai import APIConnectionError

        raise APIConnectionError(request=None)
        yield  # pragma: no cover

    def _stream(self, *a, **kw):
        raise NotImplementedError


@pytest.mark.asyncio
async def test_vllm_unreachable_is_not_recoverable(store):
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=DeadModel(script=[{"content": "x"}]), store=store)
    assert kinds(events) == ["error"]
    assert only(events, "error")[0]["recoverable"] is False
    assert "接続" in only(events, "error")[0]["message"]
    # 画面は code で利用者の言語の文を選ぶ（最終レビュー I3）。message は日本語のまま
    assert only(events, "error")[0]["code"] == "llm_unreachable"


class SlowModel(DeadModel):
    async def _astream(self, *a, **kw):
        import httpx
        from openai import APITimeoutError

        raise APITimeoutError(request=httpx.Request("POST", "http://vllm"))
        yield  # pragma: no cover


@pytest.mark.asyncio
async def test_error_events_carry_a_stable_code(store):
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=SlowModel(script=[{"content": "x"}]), store=store)
    err = only(events, "error")[0]
    assert err["code"] == "llm_timeout" and err["recoverable"] is False and "接続" in err["message"]
    events = await collect(messages=[{"role": "user", "content": "丸池様は？"}],
                           llm=ScriptedChatModel(script=[SEARCH_STEP, SEARCH_STEP, {"content": ANSWER}]),
                           store=BoomStore())
    err = only(events, "error")[0]
    assert err["code"] == "generic" and err["message"] == "答えを作れませんでした。原因を確認できていません。入力した内容は残っています。もう一度送ってください。"


# --- citations（04編 §4.5-4）-------------------------------------------------


def test_citations_are_the_intersection_of_hits_and_the_answer():
    trace = _ToolTrace()
    trace.add("06_水環境と湧水.md", ["4. 主要湧水地", "4.3 丸池様"])
    trace.add("09_年間カレンダーと運行営業期間.md", ["5. 山小屋の開設期間"])
    cites = extract_citations("出典: 06_水環境と湧水.md > 4.3 丸池様 をご覧ください", trace)
    assert [c.doc for c in cites] == ["06_水環境と湧水.md"]

    assert extract_citations("どこにも該当がありません", trace) == []
    # 編名だけ・「NN編」表記でも拾う
    assert [c.doc for c in extract_citations("水環境と湧水に記載", trace)] == ["06_水環境と湧水.md"]
    assert [c.doc for c in extract_citations("09編にあります", trace)] == [
        "09_年間カレンダーと運行営業期間.md"]

    # 編名だけの言及なら、その編の最上位ヒット1件に絞る（無関係な見出しを並べない）
    many = _ToolTrace()
    many.add("02_地形地質.md", ["1. 山体の規模と構造"])
    many.add("02_地形地質.md", ["未確認・要検証事項"])
    assert [c.heading_path for c in extract_citations("02_地形地質.md に記載", many)] == [
        ["1. 山体の規模と構造"]]


def test_summarize_tool_output_handles_broken_payloads():
    event = summarize_tool_output("search_knowledge", "r1", "これはJSONではない", 5)
    assert event.no_hit is True and event.hit_count == 0


# --- Qwen3.8（thinking 既定 ON）対応（05編 §8）-------------------------------


@pytest.mark.asyncio
async def test_empty_answer_falls_back_to_fixed_message(store):
    """本文が空のまま終わっても、無言で done にせず定型文を返す。"""
    llm = ScriptedChatModel(script=[{"content": "\n"}])  # 空白だけの本文＝実質空
    events = await collect(messages=[{"role": "user", "content": "15時に着いたけど入れる？"}],
                           llm=llm, settings=Settings(force_first_tool_call=False), store=store)
    from app.usecases.chat_turn import EMPTY_ANSWER
    assert kinds(events)[-1] == "done"
    assert only(events, "token")[-1]["text"] == EMPTY_ANSWER


def test_llm_extra_body_disables_thinking_by_default():
    from app.usecases.chat_turn import llm_extra_body
    body = llm_extra_body(Settings())
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["top_k"] == 20 and "reasoning_effort" not in body
    on = llm_extra_body(Settings(llm_enable_thinking=True, llm_reasoning_effort="low"))
    assert on["chat_template_kwargs"] == {"enable_thinking": True} and on["reasoning_effort"] == "low"


def test_default_model_is_qwen38():
    assert Settings().vllm_model == "cyankiwi/Qwen3.8-27B-AWQ-INT4"


@pytest.mark.asyncio
async def test_non_h_grep_tool_message_ends_with_combo_hint(store):
    """対話試験 2026-10-19 E5: 事前grep対象外でも既存の併用案内を残す。"""
    from langchain_core.messages import ToolMessage

    question = "祓川ヒュッテってどんな雰囲気の小屋なんでしょう。"
    llm = ScriptedChatModel(script=[
        {"tool_calls": [{"name": "grep_knowledge", "args": {"pattern": "祓川ヒュッテ"},
                         "id": "h01_grep"}]},
        {"content": "手元の資料では確認できませんでした。"},
    ])
    await collect(messages=[{"role": "user", "content": question}], llm=llm, store=store)
    results = [m for messages in llm.seen_messages for m in messages
               if isinstance(m, ToolMessage) and m.tool_call_id == "h01_grep"]
    assert results
    assert results[0].content.endswith("\n※ 雰囲気・景色などの説明は search_knowledge で補えます。")
    assert results[0].content.count("※ 雰囲気・景色などの説明は") == 1


@pytest.mark.asyncio
async def test_h_shape_grep_before_first_model_call(store):
    """対話試験 2026-10-19 E5: H01の事前grepのイベントとToolMessageを生成前に届ける。"""
    from langchain_core.messages import ToolMessage

    llm = ScriptedChatModel(script=[
        {"tool_calls": [{"name": "search_knowledge",
                         "args": {"queries": ["祓川ヒュッテ 雰囲気"]}, "id": "describe_h01"}]},
        # 「確認できませんでした」と書くと既存の裏取り（recheck）がツールをもう一度走らせるので、普通の答えにする
        {"content": "祓川ヒュッテは通年開放の小屋と記載されています（出典: 09_年間カレンダーと運行営業期間.md > 5. 山小屋の開設期間）。"},
    ])
    events = []
    async for event in stream_chat_turn(
        messages=[{"role": "user", "content":
                   "祓川ヒュッテって予約が要りますか？あと、どんな雰囲気の小屋なんでしょう。"}],
        llm=llm, store=store,
    ):
        events.append(event)

    starts = only(events, "tool_start")
    assert [e["tool"] for e in starts] == ["grep_knowledge", "search_knowledge"]
    assert starts[0]["pattern"] == "祓川ヒュッテ"
    assert kinds(events)[:2] == ["tool_start", "tool_end"]
    first = llm.seen_messages[0]
    grep_message = next(m for m in first if isinstance(m, ToolMessage))
    assert grep_message.name == "grep_knowledge"
    assert "祓川ヒュッテ" in grep_message.content
    assert grep_message.tool_call_id == "presearch_grep_1"
    assert any(t["function"]["name"] == "search_knowledge" for t in llm.seen_tools[0])
    assert llm.seen_tool_choice[0] is None
    done = only(events, "done")[0]
    assert done["tool_calls"] == 2
    assert done["context_chars_used"] >= len(grep_message.content)


@pytest.mark.asyncio
async def test_done_highlights_final_answer(store):
    text = "丸池様は湧水で満たされた青い池です。"
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": text}])
    events = await collect(messages=[{"role": "user", "content": "丸池様ってどんなところ？"}],
                           llm=llm, store=store)
    spans = only(events, "done")[0]["highlights"]
    final = only(events, "answer_replace")
    answer = final[-1]["text"] if final else "".join(t["text"] for t in only(events, "token"))
    assert spans
    assert all(answer[s["start"]:s["end"]] == s["text"] for s in spans)

@pytest.mark.parametrize('schema_kind', ['json', 'pydantic', 'missing'])
def test_filter_tool_args(schema_kind, caplog):
    from types import SimpleNamespace

    from pydantic import BaseModel

    from app.usecases.chat_turn import _filter_tool_args

    class Args(BaseModel):
        date: str

    schema = {'json': {'properties': {'date': {'type': 'string'}}},
              'pydantic': Args, 'missing': None}[schema_kind]
    call = {'name': 'plan_day', 'args': {'date': '2026-10-28', 'focus': 'nature'}}
    with caplog.at_level('INFO', logger='app.usecases.chat_turn'):
        result = _filter_tool_args(SimpleNamespace(args_schema=schema), call)
    assert result['args']['date'] == '2026-10-28'
    if schema_kind == 'missing':
        assert result is call
    else:
        assert result['args'] == {'date': '2026-10-28'}
        assert 'focus' in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize('with_caveat', [False, True])
async def test_answer_check_failure_marks_done_and_preserves_body(store, monkeypatch, caplog, with_caveat):
    from app.usecases import chat_turn

    async def repair(*args, **kwargs):
        raise RuntimeError('本文や内部情報を含むかもしれない例外')

    monkeypatch.setattr(chat_turn, 'repair_turn_answer', repair)
    monkeypatch.setattr(chat_turn, '_caveats_apply', lambda *args: with_caveat)
    monkeypatch.setattr(chat_turn, 'caveat_block', lambda *args, **kwargs: '既存の安全注意。')
    body = '資料に記載された案内です。'
    class Graph:
        async def astream_events(self, *args, **kwargs):
            yield {'event': 'on_chat_model_stream', 'run_id': 'answer',
                   'data': {'chunk': AIMessageChunk(content=body)}}
            yield {'event': 'on_chat_model_end', 'run_id': 'answer',
                   'data': {'output': AIMessage(content=body)}}

    llm = ScriptedChatModel(script=[{'content': body}])
    with caplog.at_level('WARNING'):
        events = await collect(messages=[{'role': 'user', 'content': '鳥海山の火山情報を教えて'}],
                               llm=llm, store=store, graph=Graph(),
                               settings=Settings(answer_check_enabled=True, caveats_enabled=True, intent_llm_enabled=False))
    done = only(events, 'done')[-1]
    assert done['answer_check_failed'] is True
    from app.routers.chat import _TurnRecord
    assert _TurnRecord().meta(done)['answer_check_failed'] is True
    replacements = only(events, 'answer_replace')
    text = replacements[-1]['text'] if replacements else ''.join(e['text'] for e in only(events, 'token'))
    assert text == body + ('\n\n既存の安全注意。' if with_caveat else '')
    records = [r for r in caplog.records if 'answer_check(turn)' in r.message]
    assert len(records) == 1 and records[0].levelname == 'WARNING'
    assert records[0].exc_info is None
    assert body not in caplog.text and '本文や内部情報' not in caplog.text
