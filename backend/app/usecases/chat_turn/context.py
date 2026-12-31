"""1 ターンの文脈（TurnContext）と、会話履歴の読み取り。

stream_chat_turn が段から段へ渡す状態を 1 つの dataclass にまとめる。段（rule_answers・dialogue_replies・
agent_run・finalize）は引数でこれを受け取り、外側の変数を直接は読まない。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage

from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.dialogue.plan_day_routing import with_pending_card
from app.usecases.lang import JA
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.text import follow_on


def last_user_text(messages: Iterable[Any]) -> str:
    """履歴のうち最後の user 発話の本文（LangChain の HumanMessage も受ける）。"""
    text = ""
    for m in messages:
        # LangChain の HumanMessage（role ではなく type="human"）も受ける
        role = (
            m.get("role")
            if isinstance(m, dict)
            else getattr(m, "role", None) or ("user" if getattr(m, "type", None) == "human" else None)
        )
        if role == "user":
            content = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
            text = content if isinstance(content, str) else ""
    return text


def message_role(m: Any) -> str | None:
    """メッセージ（dict または LangChain）の役割を user / assistant に揃えて返す。"""
    return (
        m.get("role")
        if isinstance(m, dict)
        else getattr(m, "role", None) or {"human": "user", "ai": "assistant"}.get(getattr(m, "type", ""))
    )


def message_text(m: Any) -> Any:
    """メッセージの本文。"""
    return m.get("content", "") if isinstance(m, dict) else m.content


def assistant_texts(messages: Sequence[Any]) -> list[Any]:
    """履歴のうち assistant の発話の本文を古い順に返す。"""
    return [message_text(m) for m in messages if message_role(m) == "assistant"]


def history_char_count(messages: Sequence[Any]) -> int:
    """履歴の総文字数（初期予算を減らすのに使う）。"""
    return sum(
        len(content) if isinstance(content, str) else len(str(content))
        for message in messages
        for content in [message["content"] if isinstance(message, Mapping) else message.content]
    )


@dataclass
class TurnContext:
    """ルーティング（グラフに入る前の段）が共有する、そのターンの状態。"""

    messages: list[Any]
    settings: Settings
    turn: PlanTurn
    llm: Any = None
    rewrite_llm: Any = None
    store: Any = None
    graph: Any = None  # 呼び出し側が渡したグラフ（無ければグラフの段で作る）
    preference_keys: list[str] = field(default_factory=list)
    llm_question: bool = False
    force_question: bool = False
    answered: bool = False  # どれかの段がイベントを返した（ターンはそこで終わる）
    previous_messages: list[Any] = field(default_factory=list)
    shown: PlanPayload | None = None
    lang: str = JA
    accepted_spec: Any = None
    talk: str | None = None
    choice: bool = False
    consent: bool = False
    resume: bool = False
    intake_payload: PlanPayload | None = None
    payload: PlanPayload | None = None
    dry_run: bool = (
        False  # 読み残しの検出の試し読み。LLM を呼ぶ段（雑談・価値の分類）は走らせない（chat_turn/unread_note.py）
    )
    said: list[str] = field(
        default_factory=list
    )  # このターンで流した token の本文（読み残しの一言を足すかの判断に使う）

    def set_user_text(self, text: str) -> None:
        """このターンの発話の本文を差し替える（保存済みの吹き出しは変えない。LLM と後の段が読む本文だけ）。"""
        for index in range(len(self.messages) - 1, -1, -1):
            m = self.messages[index]
            if isinstance(m, Mapping):
                if m.get("role") == "user":
                    self.messages[index] = {**m, "content": text}
                    break
            elif getattr(m, "type", None) == "human" or getattr(m, "role", None) == "user":
                self.messages[index] = HumanMessage(content=text)
                break
        self.turn.user_text = text

    def pending_answer_text(self, text: str) -> str:
        """質問待ちのカードがあるとき、返答の後ろにその問いを続ける。"""
        shown = self.turn.plan_payload
        if shown and shown.status.startswith("need_") and shown.question:
            pending = with_pending_card(shown)
            if pending.question:
                return text.rstrip() + "\n" + follow_on(self.turn.lang, pending.question.text)
        return text
