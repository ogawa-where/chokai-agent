"""通常のターンの照合で受け渡す型（地域・出典の束・違反・照合の結果）。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class RegionScope:
    """問いの対象の場所の県（地域の取り違えの照合）。"""

    prefecture: str  # 「秋田県」「山形県」
    other_places: tuple[str, ...] = ()  # もう一方の県の場所の名前（文がそれに触れていれば照合しない）


@dataclass
class TurnSources:
    """通常のターンの照合先。"""

    tool_texts: list[str] = field(default_factory=list)  # このターンのツール結果（LLM に渡した文字列）
    user_text: str = ""  # 最新の発話
    name_text: str = ""  # 名前だけの接地先（検索語など。事実の根拠にはしない）
    history_text: str = ""  # それ以前の会話（施設名だけの照合先）
    region: RegionScope | None = None  # 問いの対象の場所の県（分からなければ None）
    # 山麓のプログラムが中止になる噴火警戒レベル（gate_rules の GATE-VOL。無ければ照合しない）
    foothill_stop_level: int | None = None
    plan_text: str = ""  # 表示中のプランの値（数字・単位の照合先）

    @property
    def tools(self) -> str:
        return "\n".join(self.tool_texts)


@dataclass
class TurnViolation:
    kind: str  # assertion | out_of_scope | phone | count | name | period | relation | region | volcano | citation | number
    span: str
    sentence: int  # split_sentences の添字


@dataclass
class TurnCheck:
    violations: list[TurnViolation] = field(default_factory=list)
    skipped: list[TurnViolation] = field(default_factory=list)  # 外した群の違反（直さない。数えるだけ）

    @property
    def ok(self) -> bool:
        return not self.violations

    @property
    def kinds(self) -> list[str]:
        return sorted({v.kind for v in self.violations})

    def dumps(self) -> str:
        return json.dumps([(v.kind, v.span) for v in self.violations], ensure_ascii=False)[:500]
