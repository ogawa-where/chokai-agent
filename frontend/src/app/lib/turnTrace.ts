// 1 ターンのツール実行トレース（ToolTraceEntry の並び）を作り替える純粋な関数。
// 「読み取り」「まとめています」の足場の行（_read・_compose）と、tool_start / tool_end / plan の反映を担う。
import type { ToolEndPayload, ToolStartPayload } from "./chat-stream";
import type { ToolTraceEntry } from "./toolTrace";

type Trace = ToolTraceEntry[];

/** plan イベントが tool_start より先に届いたとき、plan_day の行に載せるまで預かる分。 */
export interface PendingPlanTrace {
  decisions: ToolTraceEntry["decisions"];
  planStatus: ToolTraceEntry["planStatus"];
}

const COMPOSE_ID = "compose";

const isScaffold = (entry: ToolTraceEntry) => entry.tool === "_compose" || entry.tool === "_read";
const hasCompose = (trace: Trace) => trace.some((entry) => entry.tool === "_compose");
const readDone = (entry: ToolTraceEntry): ToolTraceEntry =>
  entry.tool === "_read" ? { ...entry, status: "done" } : entry;

/** 読み取りも同じログに積み、最初のツールか本文で完了にする。 */
export function initialTrace(clientTurnId: string): Trace {
  return [{ id: `${clientTurnId}-read`, tool: "_read", label: "", status: "running" }];
}

/** 本文の最初の token：読み取りを完了にし、「まとめています」の行を足す（足したときだけ added）。 */
export function traceOnToken(trace: Trace): { trace: Trace; added: boolean } {
  const marked = trace.map(readDone);
  if (marked.length > 0 && !hasCompose(marked)) {
    return { trace: [...marked, { id: COMPOSE_ID, tool: "_compose", label: "", status: "running" }], added: true };
  }
  return { trace: marked, added: false };
}

/**
 * tool_start：行は積む（消さない）。前置きの本文のあとにまたツールを呼んだら「まとめています」の行は
 * いったん外し、次の本文で末尾に足し直す（行を時間の順に保つ）。
 */
export function traceOnToolStart(trace: Trace, payload: ToolStartPayload, pending: PendingPlanTrace): Trace {
  return [
    ...trace.filter((entry) => entry.tool !== "_compose").map(readDone),
    {
      ...payload,
      status: "running",
      ...(payload.tool === "plan_day" ? { decisions: pending.decisions, planStatus: pending.planStatus } : {}),
    },
  ];
}

/** tool_end：行を完了にして結果を載せる。plan が先に届いていて行が無い plan_day は、預かった分で行を作る。 */
export function traceOnToolEnd(
  trace: Trace,
  payload: ToolEndPayload,
  pending: PendingPlanTrace,
): { trace: Trace; usedPending: boolean } {
  const usedPending =
    payload.tool === "plan_day" &&
    Boolean(pending.decisions || pending.planStatus) &&
    !trace.some((entry) => entry.id === payload.id);
  const base: Trace = usedPending
    ? [
        ...trace,
        {
          id: payload.id,
          tool: payload.tool,
          label: "",
          status: "running",
          decisions: pending.decisions,
          planStatus: pending.planStatus,
        },
      ]
    : trace;
  return {
    trace: base.map((entry) => (entry.id === payload.id ? { ...entry, status: "done", result: payload } : entry)),
    usedPending,
  };
}

/** plan イベント：直近の plan_day の行に判断と状態を載せる。行がまだ無ければ null。 */
export function traceOnPlan(
  trace: Trace,
  decisions: ToolTraceEntry["decisions"],
  planStatus: ToolTraceEntry["planStatus"],
): Trace | null {
  const planEntry = [...trace].reverse().find((entry) => entry.tool === "plan_day");
  if (!planEntry) return null;
  return trace.map((entry) => (entry.id === planEntry.id ? { ...entry, decisions, planStatus } : entry));
}

/** 足場の行（_read・_compose）をすべて完了にする（途中で切れた・失敗したターンで進行中の行を残さない）。 */
export function settleScaffold(trace: Trace): Trace {
  return trace.map((entry) => (isScaffold(entry) ? { ...entry, status: "done" } : entry));
}

/**
 * 確定時の行：足場を完了にし、ツールを使ったターンなら「まとめました」を必ず置き、
 * 本文を直していれば言い直しの行をその後ろに足す。
 */
export function traceOnFinish(trace: Trace, { replaced }: { replaced: boolean }): Trace {
  const usedTools = trace.some((entry) => !entry.tool.startsWith("_"));
  let next = settleScaffold(trace);
  if (usedTools && !hasCompose(next)) next = [...next, { id: COMPOSE_ID, tool: "_compose", label: "", status: "done" }];
  if (replaced) next = [...next, { id: "revise", tool: "_revise", label: "", status: "done" }];
  return next;
}
