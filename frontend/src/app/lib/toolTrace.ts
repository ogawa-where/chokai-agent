import type { ToolEndPayload, ToolStartPayload } from "./chat-stream";
import type { Decision } from "./plan";

export interface ToolTraceEntry extends ToolStartPayload {
  status: "running" | "done";
  /** tool_end の要約（04編 §4.5-3）。running のあいだは未定義。 */
  result?: ToolEndPayload;
  decisions?: Decision[];
  planKey?: string;
  /** plan_day の結果の状態（聞き返しなら、組めなかったのではなく聞いたと出す）。 */
  planStatus?: "no_plan" | "ok" | "need_date" | "need_time" | "day_over" | "need_experience" | "need_question";
}

/** API keys are localized here, including durable meta.trace on reload. */
export function planTraceEntries(rows: unknown): ToolTraceEntry[] {
  if (!Array.isArray(rows)) return [];
  const keys = new Set(["read", "experience", "weather", "availability", "travel", "lunch", "next_question", "plan", "compose"]);
  return rows.flatMap((row, index): ToolTraceEntry[] => {
    if (!row || typeof row !== "object") return [];
    if (typeof row.key === "string" && keys.has(row.key))
      return [{ id: `plan-${index}`, tool: "_plan_action", label: "", planKey: row.key, status: "done" }];
    if (typeof row.tool === "string")
      return [{ ...row, id: `saved-${index}`, label: row.label ?? "", status: "done" }];
    return [];
  });
}
