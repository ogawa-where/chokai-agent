"""ターンで共有する定数・定型文（エラー文・空の本文の定型文・プランのツール名・プラン後の検索の上限）。"""
from __future__ import annotations

import logging

from app.usecases.i18n import t

logger = logging.getLogger(__name__)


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


# plan_day と同時・以後に実行できる検索（search・grep）の回数（設計書 2026-10-17 §5.3）。3回目は実行せず
# POST_PLAN_INSTRUCTION を返す
POST_PLAN_SEARCH_MAX = 2


FACT_NOT_GROUNDED = t("answer.fact_not_grounded")


PLAN_TOOL_NAMES = frozenset({'plan_day', 'edit_plan'})
