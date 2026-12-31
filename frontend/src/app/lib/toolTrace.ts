// 1ターンのツール実行トレースの型と、表示用の補助
import type { ToolEndPayload, ToolStartPayload } from "./chat-stream";
import type { Decision, PlanAction } from "./plan";

export interface ToolTraceEntry extends ToolStartPayload {
  status: "running" | "done";
  /** tool_end の要約。running のあいだは未定義。 */
  result?: ToolEndPayload;
  decisions?: Decision[];
  planKey?: string;
  /** plan_day の結果の状態（聞き返しなら、組めなかったのではなく聞いたと出す）。 */
  planStatus?: "no_plan" | "ok" | "need_date" | "need_time" | "day_over" | "need_experience" | "need_question";
}

/** 昼を選び直す操作か。自由文の直し（edit）は中身が分からないので、昼かもしれないものとして扱う。 */
function mayChangeLunch(action: PlanAction): boolean {
  switch (action.kind) {
    case "edit":
      return true;
    case "chip":
      return (action.chip_id ?? "").includes("lunch");
    case "set_condition":
      return action.key.startsWith("lunch");
    case "set_conditions":
      return action.items.some((item) => item.key.startsWith("lunch"));
    default:
      return false;
  }
}

/**
 * API のキーはここで利用者の言語にする。再読み込み時の保存済みの meta.trace も同じ
 * action を渡すと（ボタンの直後）、その操作と関係ない「お昼の場所を選んでいます」は、中立の「プランを直しています」にする。
 * サーバの行は組み直しの全工程（お昼を含む）を記録するため、外す・日付・ピン止めのたびに昼の文が出てしまう。
 */
export function planTraceEntries(rows: unknown, action?: PlanAction): ToolTraceEntry[] {
  if (!Array.isArray(rows)) return [];
  const neutral = action !== undefined && !mayChangeLunch(action);
  const keys = new Set([
    "read",
    "experience",
    "weather",
    "availability",
    "travel",
    "lunch",
    "next_question",
    "plan",
    "compose",
  ]);
  return rows.flatMap((row, index): ToolTraceEntry[] => {
    if (!row || typeof row !== "object") return [];
    if (neutral && row.key === "lunch") return [{ id: `plan-${index}`, tool: "edit_plan", label: "", status: "done" }];
    if (typeof row.key === "string" && keys.has(row.key))
      return [{ id: `plan-${index}`, tool: "_plan_action", label: "", planKey: row.key, status: "done" }];
    if (typeof row.tool === "string") return [{ ...row, id: `saved-${index}`, label: row.label ?? "", status: "done" }];
    return [];
  });
}
