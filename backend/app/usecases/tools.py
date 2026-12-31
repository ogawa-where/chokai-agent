"""LLM に渡すツールの実装。

- `search_knowledge`: 意味検索（密＋疎ハイブリッド）
- `grep_knowledge`: 完全一致検索
- `scope_note`: 検索しないことの申告（実体なし。tool_choice 強制の逃げ道）
- `plan_day`: 1日プランを組む（引数の照合と計画は usecases/planning/run/run_plan_day.py）

ツール関数の docstring は LLM へのツール説明そのもの（ツール選択と引数生成はここだけを読んで行う）。
文面を変えると挙動が変わるので、変えるときは評価を見ながら行う。

語の処理（まれな語の補い・語の被覆・grep の並べ替え）は answers/knowledge_terms.py・answers/rare_terms.py にある。
`plan_edit_tool.py` とは互いに関数の中で import する（どちらも、ターン状態や計画エンジンを使うときに読む）。

ターン状態（既出チャンク・呼び出し回数・残り予算）は `ToolContext` を contextvar で渡す。
catalog 層（知識の検索）はターンを知らず（ステートレス）、LangGraph のノードがコンテキストを張る。
"""

from __future__ import annotations

import contextvars
import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field, ValidationError

from app.core.settings import Settings, get_settings
from app.schemas.knowledge import SearchHit
from app.usecases.answers.knowledge_terms import chunk_id, needs_coverage, promote_covering_hit, rank_grep_matches
from app.usecases.answers.rare_terms import add_rare_term_hits
from app.usecases.lang import EN, answer_language
from app.usecases.planning.core.turn_args import PLAN_DAY_SCHEMA, PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.plan_summary import question_summary, summarize_payload
from app.usecases.prompts.answer import SCOPE_NOTE_INSTRUCTION
from app.usecases.text import nfkc

logger = logging.getLogger(__name__)

TOOL_ERROR_MESSAGE = "検索が一時的に失敗しました。別のツールや別の言い換えを試してください。"
# 閾値以上の一致が無く、閾値未満の上位を返すときの案内（low_confidence）
LOW_CONFIDENCE_SUGGESTION = (
    "一致の弱い候補です。質問に答えている記述だけを使い、無ければ言い換えて検索し直してください。"
)


@dataclass
class ToolContext:
    """1ユーザーターンのあいだ共有される状態。

    - `seen_chunk_ids`: 既出チャンクの重複排除（本文を再送せず参照に置換）
    - `tool_call_count`: 実行中の呼び出しが同一ターンの何回目か（1始まり）。
      2回目以降は top_k 既定を縮小する
    - `context_chars_used`: ツール結果として既に LLM へ渡した累積文字数
    """

    settings: Settings = field(default_factory=get_settings)
    store: Any | None = None  # KnowledgeStore（テストで差し替え可能にするため型は緩く持つ）
    seen_chunk_ids: set[str] = field(default_factory=set)
    tool_call_count: int = 0
    context_chars_used: int = 0
    errors: list[str] = field(default_factory=list)  # 例外を出したツール名（ループ側が連続失敗を見る）
    # plan_day の入出力（受け取った状態・最新の発話・組んだプラン）。ターン全体で共有
    plan_turn: PlanTurn | None = None
    # >0 なら search_knowledge は queries を1本ずつ別に検索し、各上位この件数をまとめて返す
    # （場所の書かれていない質問でコードが先に呼ぶとき。LLM には見せない。facility_questions.py）
    per_query_top_k: int = 0
    season_given: bool = False  # その時期の体験の一覧（season_hint）を、このターンの検索結果に付けたか

    @property
    def budget_remaining(self) -> int:
        return max(0, self.settings.turn_budget_chars - self.context_chars_used)

    @property
    def is_retry(self) -> bool:
        """同一ターン2回目以降のツール呼び出しか（top_k 縮小の判定）。"""
        return self.tool_call_count > 1

    def get_store(self):
        if self.store is None:
            from app.core.startup import get_knowledge_store

            self.store = get_knowledge_store()
        return self.store


_context: contextvars.ContextVar[ToolContext | None] = contextvars.ContextVar("chokai_tool_context", default=None)


@contextmanager
def use_tool_context(ctx: ToolContext) -> Iterator[ToolContext]:
    """ツール実行のあいだ、ターン状態を有効にする。"""
    token = _context.set(ctx)
    try:
        yield ctx
    finally:
        _context.reset(token)


def current_context() -> ToolContext:
    """有効なコンテキストを返す。無ければ使い捨てのコンテキストを作る（単体実行・テスト用）。"""
    ctx = _context.get()
    if ctx is None:
        ctx = ToolContext()
        _context.set(ctx)
    return ctx


def source_label(doc: str, heading_path: list[str]) -> str:
    """出典表示（編 > 見出し）。"""
    return " > ".join([doc, *heading_path])


def _encode(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _fit(payload: dict, items_key: str, limit: int) -> str:
    """戻り値を上限内に収める（1回の戻り値は最大約6,000字）。

    削る順序: ①末尾の項目から長い補助テキストを短縮 → ②それでも超えたら末尾の項目を落とす。
    上位ヒットの本文は最後まで残す（中間位置の劣化を避けるため、先頭を優先して守る）。
    """
    text = _encode(payload)
    if len(text) <= limit:
        return text
    items: list[dict] = payload.get(items_key) or []
    for key, keep in (("section_context", 400), ("context", 300), ("section_context", 0)):
        for item in reversed(items):
            value = item.get(key)
            if not value:
                continue
            item[key] = (value[:keep] + "…") if keep else None
            if item[key] is None:
                item.pop(key, None)
            text = _encode(payload)
            if len(text) <= limit:
                return text
    while len(items) > 1 and len(text) > limit:
        items.pop()
        payload["truncated_by_budget"] = True
        text = _encode(payload)
    # 残り1件でも超える（予算の残りが少ない）→ その本文を縮める。JSON の途中で切ると、LLM には
    # 壊れた結果、tool_end には「該当なし」、出典の材料からは編が消える
    for key in ("chunk_text", "line", "context"):
        for _ in range(4):
            if len(text) <= limit or not items or not isinstance(items[0].get(key), str) or not items[0][key]:
                break
            value = items[0][key].rstrip("…")
            items[0][key] = value[: max(0, len(value) - (len(text) - limit) - 8)] + "…"
            payload["truncated_by_budget"] = True
            text = _encode(payload)
    if len(text) > limit and items:
        items.clear()
        payload["truncated_by_budget"] = True
        text = _encode(payload)
    return text if len(text) <= limit else text[:limit]


def _finalize(payload: dict, items_key: str, ctx: ToolContext) -> str:
    """上限に収めたうえで budget_remaining を実値に差し替える。"""
    limit = max(600, min(ctx.settings.tool_result_max_chars, ctx.budget_remaining))
    if ctx.plan_turn and (
        ctx.plan_turn.lang == "en" or (ctx.plan_turn.user_text and answer_language(ctx.plan_turn.user_text) == EN)
    ):
        from app.catalog.activity_store import get_planning_data

        data = get_planning_data(ctx.settings)
        # 引用本文を保ち、同じヒットにある名前の英訳を添える。予算内で送る。
        for item in payload.get(items_key, []):
            source = json.dumps(item, ensure_ascii=False)
            names = {a.title: a.name("en") for a in data.activities.values() if a.title in source}
            names.update({s.name: s.display_name("en") for s in data.sites.values() if s.name in source})
            if names:
                item["english_names"] = names
    payload["budget_remaining"] = 0
    text = _fit(payload, items_key, limit - 16)  # 残量の桁が増えるぶんを空けておく
    for _ in range(3):  # budget_remaining は自分自身の長さに影響するので数回で収束させる
        remaining = max(0, ctx.budget_remaining - len(text))
        if payload["budget_remaining"] == remaining:
            break
        payload["budget_remaining"] = remaining
        text = _encode(payload)
    return text


class SearchKnowledgeArgs(BaseModel):
    queries: list[str] = Field(
        description=(
            "検索クエリ。1〜3本。通常は1本。直前の検索が外れたときだけ、"
            "語彙を変えた言い換えを2〜3本入れる（配列内は融合されるので同じ論点の言い換えのみ）"
        )
    )
    top_k: int | None = Field(
        default=None, description="返すヒット数。既定5、最大10。**省略する**（既定より小さい値は無視される）"
    )


class GrepKnowledgeArgs(BaseModel):
    pattern: str = Field(
        description="ナレッジ本文にそのまま現れるはずの文字列（固有名詞・法令名・番号など）。正規表現は不可"
    )
    max_matches: int | None = Field(
        default=None,
        description="返すマッチ行数。既定8、最大20。**省略する**（既定より小さい値は無視される）",
    )


class ScopeNoteArgs(BaseModel):
    reason: str = Field(description="検索しない理由を一言で（例:「挨拶」「鳥海国定公園と無関係な話題」）")


def _retrieve(ctx: ToolContext, queries: list[str], top_k: int):
    """ストアの検索＋語の取りこぼしの補い（promote_covering_hit）。SearchResult を返す。"""
    settings = ctx.settings
    result = ctx.get_store().search(list(queries), top_k=top_k)
    pool = settings.search_promote_pool
    if not result.no_hit and pool > top_k and needs_coverage(result.hits, list(queries)):
        deeper = ctx.get_store().search(list(queries), top_k=pool)
        picked = promote_covering_hit(list(deeper.hits), top_k, list(queries))
        if picked and picked[-1] not in result.hits:
            result = result.model_copy(update={"hits": [*result.hits[: top_k - 1], picked[-1]]})
    return result


def _hit_item(hit: SearchHit, ctx: ToolContext) -> dict[str, Any]:
    """ヒット1件の戻り値（既出のチャンクは本文を再送しない）。"""
    cid = chunk_id(hit)
    if cid in ctx.seen_chunk_ids:
        return {
            "doc": hit.doc,
            "heading_path": hit.heading_path,
            "score": round(hit.score, 4),
            "chunk_text": f"(既出: {source_label(hit.doc, hit.heading_path)})",
        }
    ctx.seen_chunk_ids.add(cid)
    item: dict[str, Any] = {
        "doc": hit.doc,
        "heading_path": hit.heading_path,
        "score": round(hit.score, 4),
        "chunk_text": hit.chunk_text,
    }
    if hit.section_context:
        item["section_context"] = hit.section_context
        item["truncated"] = hit.truncated
    return item


def _search_each(ctx: ToolContext, queries: list[str], k: int) -> str:
    """クエリを**1本ずつ別に**検索し、1つの結果にまとめる（場所の書かれていない質問。facility_questions.py）。

    通常の search_knowledge は配列内のクエリを融合する（同じ論点の言い換え用）。場所ごとの問い
    （「獅子ヶ鼻湿原のトイレ」「鉾立のトイレ」…）は論点が別なので、融合すると両方薄まる。
    各クエリの上位 k 件を順位ごとに交互に並べる（上限で末尾が削られても、場所ごとの1位は残る）。
    同じチャンクは1回だけ。
    """
    ranked: list[list[SearchHit]] = []
    failed = 0
    for q in queries:
        try:
            ranked.append(list(_retrieve(ctx, [q], k).hits)[:k])
        except Exception:  # 1本の失敗で全体を止めない
            logger.exception("search_knowledge(per query) が失敗した: %s", q)
            failed += 1
            ranked.append([])
    if failed == len(queries):
        ctx.errors.append("search_knowledge")
        return _finalize({"queries": queries, "hits": [], "no_hit": True, "error": TOOL_ERROR_MESSAGE}, "hits", ctx)
    hits: list[dict] = []
    seen: set[str] = set()
    for rank in range(k):
        for row in ranked:
            if rank < len(row) and (cid := chunk_id(row[rank])) not in seen:
                seen.add(cid)
                hits.append(_hit_item(row[rank], ctx))
    payload: dict[str, Any] = {"queries": queries, "hits": hits, "no_hit": not hits}
    return _finalize(payload, "hits", ctx)


@tool("search_knowledge", args_schema=SearchKnowledgeArgs)
def search_knowledge(queries: list[str], top_k: int | None = None) -> str:
    """鳥海国定公園ナレッジ（01〜12・15編）を意味検索する。概念・理由・説明・言い換えを含む問いに使う。

    自然文の意味で探すため、ナレッジと表現が違っていても引ける。逆に、電話番号・正式名称・
    法令名など「その表記どおりに書かれているはず」のものは grep_knowledge の方が確実。

    **queries の書き方:**

    1. **自立させる。** 会話の代名詞・省略を解決し、この文だけで検索が成立する形にする
       （「そこの営業時間は？」→「元滝伏流水の営業時間・見学可能時間」）。
    2. **1回目は1本だけ、自立した簡潔な自然文で書く。キーワードの羅列にしない。**
       「〜を教えてください」等の依頼表現・挨拶は含めない。
    3. **固有名詞はユーザーの表記のまま残す。** 勝手に修正・正規化しない。
    4. **論点が複数ある質問は、1論点1クエリで別々のツール呼び出しに分ける。**
       queries 配列に複数入れてよいのは「同じ論点の言い換え」だけ
       （配列内は融合されるため、別論点を混ぜると両方薄まる）。
    5. **直前の検索が外れたときだけ**、語彙を変えた言い換えを2〜3本まとめて渡す。
       失敗したクエリの再送は禁止。言い換えは (a) 同義語・別表現（山小屋↔ヒュッテ↔宿泊施設）、
       (b) 上位概念化（丸池様→青く澄んだ湧水の池）、(c) 具体化・関連語の追加、の異なる方向で作る。
       このときも各言い換えは自然文を基本とし、キーワード列は3本のうち1本まで。

    例:
    - ユーザー「子どもと8月に行くんだけど、あそこの湿原って歩ける？」（文脈: 獅子ヶ鼻湿原の話題中）
      → 1回目: ["獅子ヶ鼻湿原は夏に子ども連れで散策できるか"]
      → 外れたら: ["中島台レクリエーションの森の遊歩道は家族向けか",
                   "獅子ヶ鼻湿原の木道と所要時間", "獅子ヶ鼻湿原 夏 子ども 散策"]

    引数:
      queries: 上記の規約に従った検索クエリ 1〜3本。
      top_k: 返すヒット数（既定5・最大10）。通常は省略する。

    戻り値（JSON文字列）:
      hits[]: doc（編のファイル名）、heading_path（見出しパス。**出典表示にそのまま使う**）、
              chunk_text（ヒット本文）、section_context（所属セクション全文。表の続きや前提条件が
              ここに入っていることが多い）、truncated、score（密コサイン。1.0に近いほど確か）。
      no_hit: true なら一致なし（hits は空）。low_confidence: true なら一致の弱い候補だけ。
              suggestion に従い、答えが無ければ「手元の資料では確認できない」と回答。推測で補わない。
      budget_remaining: このターンで残り何文字ぶん検索できるか。0 に近づいたら検索をやめて回答する。

    同一ターンで既に返したチャンクは本文を再送せず「(既出: 編 > 見出し)」に置換される。
    それは失敗ではなく、既に手元にある情報なので、前の結果を読み直すこと。
    """
    ctx = current_context()
    settings = ctx.settings
    default_k = settings.top_k_retry if ctx.is_retry else settings.top_k_default
    # 既定より小さい値は無視する（モデルが top_k=1 のような値を入れて必要なヒットを
    # 落とすことがある。上限側は catalog 層が丸める）
    top_k = max(top_k, default_k) if top_k else default_k
    if ctx.per_query_top_k:
        return _search_each(ctx, list(queries), ctx.per_query_top_k)
    try:
        result = _retrieve(ctx, list(queries), top_k)
    except Exception:  # LLM には失敗として返し、ループは継続する
        logger.exception("search_knowledge が失敗した")
        ctx.errors.append("search_knowledge")
        return _finalize(
            {"queries": list(queries), "hits": [], "no_hit": True, "error": TOOL_ERROR_MESSAGE},
            "hits",
            ctx,
        )

    question = getattr(ctx.plan_turn, "user_text", "") or ""
    low = False
    found = list(result.hits)
    if result.no_hit and result.low_hits:
        # 閾値以上の一致が無い: 何も返さないと、すぐに「確認できない」・scope_note に進んでしまう
        # 閾値未満の上位を low_confidence として返す
        found = list(result.low_hits)[: settings.top_k_retry]
        low = True
    found, rare = add_rare_term_hits(
        found, max(top_k, len(found)), list(queries), question, settings, seen_ids=ctx.seen_chunk_ids
    )
    hits = [_hit_item(hit, ctx) for hit in found]
    for item, h in zip(hits[len(hits) - len(rare) :], found[len(found) - len(rare) :]):
        item["matched_term"] = next((t for t in rare if t in nfkc(h.chunk_text)), rare[0])
    payload: dict[str, Any] = {
        "queries": list(queries),
        "hits": hits,
        "no_hit": not hits,
        "suggestion": result.suggestion,
    }
    if low:
        payload["low_confidence"] = True
        payload["suggestion"] = LOW_CONFIDENCE_SUGGESTION + (result.suggestion or "")
    if not ctx.season_given and question:
        hint = _season_hint_for(ctx, question)
        if hint is not None:
            payload["season"] = hint
            ctx.season_given = True
    return _finalize(payload, "hits", ctx)


def _season_hint_for(ctx: ToolContext, question: str) -> dict | None:
    """「10月の見どころは？」のとき、その時期に実施できる体験の一覧（資料の期間つき）。月が読めなければ None。"""
    from datetime import datetime

    from app.catalog.activity_store import get_planning_data
    from app.usecases.answers.answer_cards import season_hint
    from app.usecases.planning.core.dates import JST

    now = getattr(ctx.plan_turn, "now", None) or datetime.now(JST)
    lang = "en" if answer_language(question) == EN else "ja"
    return season_hint(question, now.astimezone(JST).date(), get_planning_data(ctx.settings), lang)


@tool("grep_knowledge", args_schema=GrepKnowledgeArgs)
def grep_knowledge(pattern: str, max_matches: int | None = None) -> str:
    """鳥海国定公園ナレッジ（01〜12・15編）を**文字列の完全一致**で走査し、一致した行とその前後を返す。

    表記どおりに書かれているはずのものに使う: 固有名詞（祓川ヒュッテ、丸池様）、施設名、
    電話番号、法令名（自然公園法）、ID（GATE-VOL-2、BIZ-07）、年号や数値、統制語彙。
    表の1行を丸ごと取りたいときにも有効。

    **pattern の書き方:**

    - **リテラル文字列を1つだけ**渡す。正規表現・ワイルドカード・複数語のOR は使えない。
    - **短く、確実に本文に現れる形にする。**「祓川ヒュッテの予約」ではなく「祓川ヒュッテ」。
      文や助詞を含めると0件になる。
    - 表記ゆれ（滝ノ小屋↔滝の小屋 など）は内部のエイリアス辞書で常に正式表記へ展開され、
      正式表記と入力どおりの表記の両方で探す。展開した場合は expanded_from に出る。
    - 0件だったら、同じ語で粘らずに search_knowledge へ切り替える（意味で探せば当たることが多い）。

    引数:
      pattern: 探すリテラル文字列。
      max_matches: 返すマッチ行数（既定8・最大20）。通常は省略する。

    戻り値（JSON文字列）:
      matches[]: doc、heading_path（**出典表示にそのまま使う**）、line（マッチした行そのもの。
                 表の行ならセル区切りのまま）、context（同一ブロック内の前後。表なら見出し行を含む）、
                 match_count_in_doc。
      total_matches: 全編での一致行数（max_matches で切る前）。0 なら該当なし。
      expanded_from: エイリアス展開が発火した場合、入力と展開後の表記。**回答では正式表記を使う。**
      budget_remaining: このターンで残り何文字ぶん検索できるか。

    concept 的な問い（「なぜ」「どんな」「おすすめ」）にこのツールを使ってはいけない。
    """
    ctx = current_context()
    # 既定より小さい値は無視する。max_matches=1 を渡して 187件中1件しか読まず、
    # 「記載がありません」と誤答した例があった
    default_matches = ctx.settings.grep_max_matches_default
    max_matches = max(max_matches, default_matches) if max_matches else default_matches
    question = getattr(ctx.plan_turn, "user_text", "") or ""
    try:
        if question:
            # 問いに沿う行を先に（「鉾立山荘」の38行のうち編の順に先頭8行を返すと、料金の行
            # （05編・10編）に届かず「料金は確認できませんでした」と答えた）。多めに取って並べ替えて切る
            pool = max(max_matches, ctx.settings.grep_max_matches_limit)
            result = ctx.get_store().grep(pattern, max_matches=pool)
            result = result.model_copy(
                update={"matches": rank_grep_matches(list(result.matches), pattern, question)[:max_matches]}
            )
        else:
            result = ctx.get_store().grep(pattern, max_matches=max_matches)
    except Exception:  # LLM には失敗として返し、ループは継続する
        logger.exception("grep_knowledge が失敗した")
        ctx.errors.append("grep_knowledge")
        return _finalize(
            {"pattern": pattern, "matches": [], "total_matches": 0, "error": TOOL_ERROR_MESSAGE},
            "matches",
            ctx,
        )
    matches = [
        {
            "doc": m.doc,
            "heading_path": m.heading_path,
            "line": m.line,
            "context": m.context,
            "match_count_in_doc": m.match_count_in_doc,
        }
        for m in result.matches
    ]
    payload: dict[str, Any] = {
        "pattern": pattern,
        "matches": matches,
        "total_matches": result.total_matches,
        "expanded_from": result.expanded_from,
    }
    return _finalize(payload, "matches", ctx)


@tool("scope_note", args_schema=ScopeNoteArgs)
def scope_note(reason: str) -> str:
    """**検索が要らない**と判断したときの申告。ナレッジは一切参照しない。

    短く自然に応じる場面だけ: 挨拶・お礼・雑談／鳥海国定公園と**明らかに**無関係な話題。
    公園の地名・施設・体験・交通・自然に少しでも関わる質問には**使ってはいけない**。
    鳥海山・飛島・遊佐町・酒田市・にかほ市・由利本荘市の周辺に関わりうる名前は、
    聞いたことがなくても `search_knowledge` でナレッジに無いことを確かめてから答える。

    引数:
      reason: 検索しない理由を一言で。
    """
    return _encode({"searched": False, "reason": reason, "instruction": SCOPE_NOTE_INSTRUCTION})


PLAN_ERROR_MESSAGE = "プランを組めませんでした。もう一度お試しいただくよう短く伝えてください。"


def validate_plan_args(raw: dict) -> PlanDayArgs:
    """LLM の引数の一部が範囲外（party_size=0 など）でも、その項目だけ捨てて組む
    （発話の読み取りが先。「プランの作成でエラーが出ました」で会話を止めない）。"""
    try:
        return PlanDayArgs.model_validate(raw)
    except ValidationError as exc:
        bad = {str(e["loc"][0]) for e in exc.errors() if e.get("loc")}
        logger.info("plan_day: 範囲外の引数を捨てた %s", sorted(bad))
        return PlanDayArgs.model_validate({k: v for k, v in raw.items() if k not in bad})


@tool("plan_day", args_schema=PLAN_DAY_SCHEMA)
async def plan_day(
    date_text: str | None = None,
    start_text: str | None = None,
    end_text: str | None = None,
    party_size: Any = None,
    youngest: Any = None,
    has_75plus: Any = None,
    has_car: Any = None,
    pets: Any = None,
    wheelchair: Any = None,
    effort: Any = None,
    interest_changes: Any = None,
    avoid: Any = None,
    weather_mode: Any = None,
    area_hint: Any = None,
    values: Any = None,
    edit: Any = None,
) -> str:
    """鳥海国定公園の1日を計画・再計画。企画・計画・旅行・観光の依頼（条件が無くても）、表示中のプランの自由文修正に使う。体験・時間はコードが決めて表示。
    引数は最新発話の内容だけ（無い項目は省略）。evidence は発話の逐語引用。
    youngest: none=大人のみ preschool=未就学 elementary_low=小1〜3 elementary_high=小4〜6 junior_high_plus=中学生以上。effort: easy=木道1〜2時間 normal=山道3〜5時間 hard=6時間以上の登山。
    tag: mountain=山歩き・登山 wetland_forest=湿原・森・花 water=滝・湧水・海 faith_history=歴史・信仰・祭り food=食・酒・牧場 onsen=温泉 snow=雪あそび drive_cycle=ドライブ・自転車。"""
    ctx = current_context()
    turn = ensure_plan_turn(ctx)
    raw = {
        "date_text": date_text,
        "start_text": start_text,
        "end_text": end_text,
        "party_size": party_size,
        "youngest": youngest,
        "has_75plus": has_75plus,
        "has_car": has_car,
        "pets": pets,
        "wheelchair": wheelchair,
        "effort": effort,
        "interest_changes": interest_changes or [],
        "avoid": avoid or [],
        "weather_mode": weather_mode,
        "area_hint": area_hint,
        "values": values or [],
    }
    raw = {k: to_plain_data(v) for k, v in raw.items()}
    # 直しの引数は補助（発話の読み取りが先）。形が崩れていても plan_day 全体は落とさない
    try:
        from app.usecases.planning.core.turn_args import EditArg

        raw["edit"] = EditArg.model_validate(to_plain_data(edit)).model_dump() if edit else None
    except Exception:  # noqa: BLE001
        logger.info("plan_day: 形の崩れた edit を捨てた %r", edit)
        raw["edit"] = None
    try:
        args = validate_plan_args(raw)
        started = time.monotonic()
        text_ops = []
        if turn.plan_payload is not None and turn.plan_payload.status == "ok":
            from app.usecases.plan_edit_tool import engine

            text_ops = engine().ops_from_text(turn.user_text, turn)
        payload = await run_plan_day(args, turn, ctx.settings)
        if payload.edit_result:
            from app.usecases.plan_edit_tool import record_edit

            record_edit(payload, text_ops, source="text", started=started)
    except Exception:  # LLM には失敗として返し、ループは継続する
        logger.exception("plan_day が失敗した")
        ctx.errors.append("plan_day")
        return _encode({"status": "error", "error": PLAN_ERROR_MESSAGE})
    # 表示中のプランへの質問（組み直していない）は、今のプランの要約と検索して答える指示を返す
    if turn.plan_payload:
        payload.other_proposals = turn.plan_payload.other_proposals
    text = (
        question_summary(turn.plan_payload or payload, lang=turn.lang, user_text=turn.user_text)
        if turn.question
        else summarize_payload(
            payload,
            lang=turn.lang,
            previous=next((p for p in reversed(turn.payloads) if p is not payload), turn.plan_payload),
        )
    )
    turn.summaries.append(text)
    return text


def ensure_plan_turn(ctx: ToolContext) -> PlanTurn:
    """プラン系ツールの共通のターン状態。"""
    if ctx.plan_turn is None:
        ctx.plan_turn = PlanTurn()
    return ctx.plan_turn


def to_plain_data(v: Any) -> Any:
    if isinstance(v, BaseModel):
        return v.model_dump()
    if isinstance(v, list):
        return [to_plain_data(x) for x in v]
    if isinstance(v, dict):
        return {k: to_plain_data(x) for k, x in v.items()}
    return v


@tool
async def get_forecast(when: str, area: str | None = None) -> str:
    """天気・降水確率・気温を気象庁で確認。when は日付の語句のまま、area は地名（省略で沿岸・庄内の両方）。結果だけで1〜3文で答え、発表時刻を添える。"""
    from app.usecases.answers.forecast import forecast_result

    ctx = current_context()
    return _encode(await forecast_result(when, area, ensure_plan_turn(ctx), ctx.settings))


TOOLS = [search_knowledge, grep_knowledge, scope_note, plan_day, get_forecast]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
# 検索を伴うツール（ループ側が「まだ一度も検索していない」を判定するのに使う）
SEARCH_TOOL_NAMES = frozenset({"search_knowledge", "grep_knowledge"})
