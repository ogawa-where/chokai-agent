"""チャット 1 ターンのストリームから、保存する assistant の文と meta を組み立てる。"""

from __future__ import annotations

from app.schemas.plan import PlanPayload


class TurnRecord:
    """ストリームから、保存する assistant の文と meta を積む（messages.meta）。"""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.replace_reasons: list[str] = []
        self.snapshot_id: int | None = None
        self.payload: PlanPayload | None = None
        self.answer_saved = False
        self.queries: dict[str, list[str]] = {}
        self.tools: list[dict] = []
        self.trace: list[dict] = []

    def observe(self, name: str, data: dict) -> None:
        if name == "token":
            self.parts.append(data.get("text", ""))
        elif name == "answer_replace":
            self.parts = [data.get("text", "")]
            self.replace_reasons = list(data.get("reasons", []))
        elif name == "tool_start" and data.get("planKey"):
            self.trace.append({"key": data["planKey"]})
            self.tools.append({"tool": "_plan_action", "planKey": data["planKey"]})
        elif name == "tool_start":
            self.trace.append(
                {
                    "id": data.get("id", ""),
                    "tool": data.get("tool", ""),
                    "label": data.get("label", ""),
                    "queries": data.get("queries", []),
                    "pattern": data.get("pattern", ""),
                    "presearch": data.get("presearch", False),
                }
            )
            if data.get("queries"):
                self.queries[data.get("id", "")] = list(data["queries"])
        elif name == "tool_end":
            summary = {"tool": data.get("tool"), "hit_count": data.get("hit_count", 0)}
            if data.get("id") in self.queries:
                summary["queries"] = self.queries[data["id"]]
            self.tools.append(summary)

    def meta(self, done: dict, llm_calls: list[dict] | None = None) -> dict:
        return {
            **done,
            "highlights": done.get("highlights", []),
            "highlight_count": len(done.get("highlights", [])),
            "plan": self.snapshot_id is not None,
            "snapshot_id": self.snapshot_id,
            "replace_reasons": self.replace_reasons,
            "tools": self.tools,
            "trace": self.trace,
            **({"llm_calls": llm_calls} if llm_calls else {}),
            **({"change_note": self.payload.change_note} if self.payload and self.payload.change_note else {}),
        }
