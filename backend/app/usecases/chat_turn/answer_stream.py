"""on_chat_model_stream から最終応答の本文だけを取り出す（AnswerStreamer。04編 §2.2）。"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


# 応答トークンの取り出し（04編 §2.2: 最終応答のみを流す）
# ---------------------------------------------------------------------------

_THINK_OPEN = "<think>"


_THINK_CLOSE = "</think>"


# 05編 §2.2.1: モデルが `<tool_call>` 開始タグを欠いた出力をすると、vLLM の hermes パーサーが
# 拾えず tool_call の JSON が本文として流れる（50ターンに1回未満）。猶予窓の中で見つけて捨てる
_TOOL_CALL_LEAK = re.compile(r'\{\s*"name"\s*:|</tool_call>')


def unanswered(reply: Any, grace_chars: int) -> bool:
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
