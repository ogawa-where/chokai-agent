"""通常のターンの答えの照合。

流し終えた本文を文ごとに見て（check_turn_answer）、違反があれば直して SSE `answer_replace` で差し替える。
プランを返したターンは、説明文をコードが書く（planning/write/answer_text.py）ので、LLM の文章の照合は無い。

違反の種類（TurnViolation.kind）:
  - assertion: 「安全です」「行けます」などの言い切り・断定（日本語・英語）
  - out_of_scope: ナレッジ対象外の場所・山・温泉などについての推測と、そのとき出てくる根拠の無い市町村・県の名前
  - phone・count・name: 電話番号・「◯名／◯人」・施設名が、ツール結果・発話に無い
  - period: 「10月末」「11月上旬」「7月〜9月」のような時期が、根拠に無い
  - relation: 根拠に無い位置の関係（「管理棟付近の」）
  - region: 問いの場所と別の県（秋田・山形）の連絡先・組織
  - volcano: 山麓のプログラムの中止を、規則より低い噴火警戒レベルで述べた
  - citation: このターンのツール結果に返っていない編、返った編に無い見出し
  - number: 根拠の無い数字と単位（numbers.py。設定 answer_check_number が有効なときだけ）
連絡先の持ち主の取り違え（phone_owner）・市町村名と部署名の字の誤り（name_form）・内部 ID・作られた英語の地名は、
照合のあとで決定的に直す。料金・時間・距離などの数字と単位は、既定では照合しない（number 群を有効にしたときだけ）。

モジュールの分担:
  turn_check・turn_types・repair   照合の入口・型・コードでの書き直し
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
    "check_turn_answer",
    "citation_violations",
    "dedupe_sentences",
    "describe_violations",
    "doc_mentions",
    "drop_relation_phrase",
    "drop_ungrounded_sentences",
    "english_place_vocabulary",
    "fact_name_groups",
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
