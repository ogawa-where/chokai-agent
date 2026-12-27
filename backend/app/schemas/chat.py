"""チャットAPIの入出力スキーマ（docs/04_api.md §2）。

依存の終点。全層から参照可、この層は何も import しない（R11）。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.coordinates import LatLon
from app.schemas.errors import SseErrorCode
from app.schemas.limits import INT64_MAX, UUID_PATTERN, ensure_utf8

# --- SSE イベント種別（04編 §2.2。`plan` は 21編 §7.1、`answer_replace` は 21編 §17 で追加） ---
# `turn`（最初に1回）・`queue`（生成枠の順番待ち）は /chat と /plan の SSE、`result` は /plan の SSE だけ（routers/chat.py・plan.py）
SSEEventType = Literal["turn", "queue", "tool_start", "plan", "tool_end", "token", "answer_replace", "done", "error", "result"]
# answer_replace の理由（照合で見つかった違反の種類。duplicate＝同じ本文の繰り返しを1回に、
# period＝根拠に無い時期の言い方、relation＝根拠に無い位置の関係（「管理棟付近の」）、
# plan_updated＝同じターンでプランを組み直した・前置きが流れた、phone_owner＝電話番号に付けた組織名の
# 取り違え、name_form＝市町村名・部署名の字の誤り（contact_check.py）、caveat＝安全上の注意を末尾に足した（caveats.py））
# 21編 §21.8：地名・内部 ID の置き換え理由も型に含める。
AnswerReplaceReason = Literal["assertion", "out_of_scope", "phone", "count", "name", "period", "relation",
                              "citation", "duplicate", "plan_updated", "region", "volcano", "absence_recheck",
                              "phone_owner", "name_form", "caveat", "place_name", "internal_id", "language_cleanup"]
FinishReason = Literal["stop", "budget", "error"]


class ChatMessage(BaseModel):
    """クライアントが送る1メッセージ。system はサーバー側で付与するため受け付けない。"""

    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """POST /chat のリクエスト（設計書 field-experiment-design §4.3）。ログイン必須。

    履歴と状態はサーバが会話（conversation_id）から読む。conversation_id が無ければサーバが会話を作り、
    応答ヘッダ `X-Conversation-Id` で返す。
    """

    model_config = ConfigDict(extra="forbid")

    conversation_id: int | None = Field(default=None, ge=1, le=INT64_MAX)
    message: str = Field(min_length=1)
    ask_only: bool = False
    here: LatLon | None = None
    client_turn_id: str | None = Field(
        default=None, max_length=64,
        pattern=UUID_PATTERN,
    )

    @field_validator("message")
    @classmethod
    def reject_nul(cls, value: str) -> str:
        """DB に保存できない NUL を拒否する。"""
        if "\x00" in value:
            raise ValueError("NUL is not allowed")
        if not value.strip():
            raise ValueError("a blank message is not allowed")  # 空白だけの発話は保存も LLM 呼び出しもしない
        return ensure_utf8(value)


class Citation(BaseModel):
    """done イベントの出典（04編 §4.5-4）。"""

    doc: str
    heading_path: list[str] = Field(default_factory=list)


class TurnEvent(BaseModel):
    """event: turn（このターンの最初に1回。routers/chat.py）。question_message は保留中の問いを会話に残したときだけ付く。"""

    user_message_id: int
    question_message: str | None = None


class QueueEvent(BaseModel):
    """event: queue（生成枠の順番待ち。position が None なら待ち終わり。routers/chat.py・plan.py）。"""

    position: int | None = None


class ToolStartEvent(BaseModel):
    """event: tool_start（04編 §2.2）。id は astream_events の run_id（§4.5-2）。"""

    id: str
    tool: str
    label: str
    queries: list[str] | None = None
    pattern: str | None = None
    # 場所の書かれていない質問で、LLM より先にコードが候補の場所ごとに検索した（placeless.py）。画面はこれを
    # 「場所が書かれていないので、候補の場所ごとに探しています」と出す（2026-10-20、足すだけ）
    presearch: bool = False
    # scope_note が公園と無関係な話題（範囲外）と判定したとき。画面はこのときだけ「ご案内できる範囲かを確かめています」を出す
    out_of_scope: bool = False
    # プランの操作の足場の行（tool="_plan_action"）だけが持つ段の名前（planning/core/progress.py が流す）
    planKey: str | None = None  # 画面が読む名前のまま


class ToolEndEvent(BaseModel):
    """event: tool_end（フィールドは 04編 §4.5-3 で確定）。"""

    id: str
    tool: str
    hit_count: int = 0
    no_hit: bool = False
    top_score: float | None = None
    docs: list[str] = Field(default_factory=list)
    total_matches: int | None = None  # grep のみ
    expanded_from: dict[str, str] | None = None  # grep のみ
    elapsed_ms: int = 0


class TokenEvent(BaseModel):
    """event: token（最終応答のみ。ツール引数生成中・thinking は流さない）。"""

    text: str


class AnswerReplaceEvent(BaseModel):
    """event: answer_replace（21編 §17）。流し終えた本文が照合に落ちたとき、`done` の直前に1回だけ送る。

    クライアントは、そのターンの吹き出しの本文（それまでの token の連結）を `text` で**置き換える**。
    `done.citations` は置き換えた本文から作る。
    """

    text: str
    reasons: list[AnswerReplaceReason] = Field(default_factory=list)


class Highlight(BaseModel):
    start: int
    end: int
    kind: Literal["answer", "fact", "plan"]
    text: str


class DoneEvent(BaseModel):
    """event: done（04編 §2.2）。"""

    highlights: list[Highlight] = Field(default_factory=list)
    thought: str | None = None
    elapsed_ms: int | None = None
    answer_check_failed: bool | None = None
    finish_reason: FinishReason = "stop"
    citations: list[Citation] = Field(default_factory=list)
    tool_calls: int = 0
    context_chars_used: int = 0
    # 答えの下のカード（天気・本文に出た体験。usecases/answer_cards.py の dict）。作れたときだけ routers/chat.py が足す（計画83）
    cards: list[dict[str, Any]] | None = None


class ErrorEvent(BaseModel):
    """event: error（04編 §5）。

    message は日本語の文（今までどおり）。code は変わらない識別子で、画面は code から利用者の言語の文を選ぶ
    （無い code は message を出す。最終レビュー I3・設計書 field-experiment-design §7.1）。
    """

    message: str
    recoverable: bool = False
    # SSE の error はこの 1 つの形（{message, recoverable, code}）。code は SSE で流すものだけ（schemas/errors.py の SseErrorCode）
    code: SseErrorCode = "generic"
