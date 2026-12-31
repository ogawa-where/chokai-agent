"""LLM の文章の照合。

前半はプランを返したターン、後半（check_turn_answer）は通常のターン（流し終えてから見て、
違反があれば SSE `answer_replace` で差し替える）。

LLM の説明文はためてから照合し、通ったら流す。違反があればコードの定型文に差し替える。
  - 体験名: 76件の名前・別称のうち、プラン（枠・入れなかった体験）にも発話にも無いもの
  - 数字: 「◯時」「◯分」「◯円」「◯m」「◯km」「◯日」「◯℃」「◯%」がプランの JSON・ツール結果・発話に無い
  - 曜日: 日付に添えた曜日が暦と合わない／プランの日と違う曜日（発話・プランに無いもの）
  - URL: check_links.json・体験の出典・プランのリンクに無い
  - 電話番号・「◯名／◯人」・施設名（aliases.json と場所名）がプラン・ツール結果・発話に無い
  - 禁止表現: 「安全です」「大丈夫です」など（prompts/system.py の絶対規則6）
  - ツール名・バッククォート・後の動作の約束（「呼び直します」）・車椅子／ペットで行けるという断定
  - 出典（通常のターン）: このターンのツール結果に返っていない編、返った編に無い見出し（fix_citations）
表現の規則違反はプロンプトでは頭打ちなので、出力後の機械チェックで確実にする。

モジュールの分担:
  plan_check          プランを返したターンの照合と定型文
  turn_check・turn_types・repair   通常のターンの照合の入口・型・コードでの書き直し
  facts・scope・citations・absence   事実・範囲外・出典・「無い」の言い切りの照合
  assertions・english_places・internal_ids   断定のぼかし・作られた英語の地名・内部 ID の置き換え
  common              共有の正規表現と文の分割
  contact_check       連絡先・固有名の照合（決定的。LLM を使わない）
"""

from __future__ import annotations

from app.usecases.answer_check.absence import (
    absence_indices,
    absence_sentences,
    append_paragraph,
    missing_key_facts,
    parse_absence_repairs,
    repair_absence,
)
from app.usecases.answer_check.assertions import ASSERTION_EXEMPT, ASSERTION_PATTERNS, HEDGE, hedge_english
from app.usecases.answer_check.citations import citation_violations, doc_mentions, fix_citations, retrieved_sources
from app.usecases.answer_check.common import dedupe_sentences, split_sentences, tidy
from app.usecases.answer_check.english_places import english_place_vocabulary, fix_english_place_names
from app.usecases.answer_check.facts import (
    drop_relation_phrase,
    fact_name_groups,
    grounding_violations,
    known_place_names,
    relation_violations,
)
from app.usecases.answer_check.internal_ids import internal_id_table, replace_internal_ids
from app.usecases.answer_check.plan_check import check_answer, fallback_text
from app.usecases.answer_check.repair import (
    describe_violations,
    drop_ungrounded_sentences,
    repair_deterministic,
    rewrite_keeps_grounded,
)
from app.usecases.answer_check.scope import (
    PREF_TOWNS,
    REGION_EMERGENCY_POINTER,
    out_of_scope_terms,
    plain_tool_strings,
    region_violations,
    scoped_phones,
)
from app.usecases.answer_check.turn_check import check_turn_answer
from app.usecases.answer_check.turn_types import RegionScope, TurnCheck, TurnSources, TurnViolation

__all__ = (
    "ASSERTION_EXEMPT",
    "ASSERTION_PATTERNS",
    "HEDGE",
    "PREF_TOWNS",
    "REGION_EMERGENCY_POINTER",
    "RegionScope",
    "TurnCheck",
    "TurnSources",
    "TurnViolation",
    "absence_indices",
    "absence_sentences",
    "append_paragraph",
    "check_answer",
    "check_turn_answer",
    "citation_violations",
    "dedupe_sentences",
    "describe_violations",
    "doc_mentions",
    "drop_relation_phrase",
    "drop_ungrounded_sentences",
    "english_place_vocabulary",
    "fact_name_groups",
    "fallback_text",
    "fix_citations",
    "fix_english_place_names",
    "grounding_violations",
    "hedge_english",
    "internal_id_table",
    "known_place_names",
    "missing_key_facts",
    "out_of_scope_terms",
    "parse_absence_repairs",
    "plain_tool_strings",
    "region_violations",
    "relation_violations",
    "repair_absence",
    "repair_deterministic",
    "replace_internal_ids",
    "retrieved_sources",
    "rewrite_keeps_grounded",
    "scoped_phones",
    "split_sentences",
    "tidy",
)
