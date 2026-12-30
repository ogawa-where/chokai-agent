"""返事の本文の強調範囲（schemas層）。/chat の done と /plan の応答が同じ形を使う。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Highlight(BaseModel):
    start: int
    end: int
    kind: Literal["answer", "fact", "plan"]
    text: str
