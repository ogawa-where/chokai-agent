import { statusFromTool, type BeechStatus } from "../lib/beech";
import { BeechThinking } from "./BeechThinking";
import type { ToolEndPayload, ToolStartPayload } from "../lib/chat-stream";
import type { Decision, PlanTraceRow } from "../lib/plan";
import { getLang, t, useLang, type TKey } from "../lib/i18n";

export interface ToolTraceEntry extends ToolStartPayload {
  status: "running" | "done";
  /** tool_end の要約（04編 §4.5-3）。running のあいだは未定義。 */
  result?: ToolEndPayload;
  decisions?: Decision[];
  planKey?: string;
  /** plan_day の結果の状態（聞き返しなら、組めなかったのではなく聞いたと出す）。 */
  planStatus?: "no_plan" | "ok" | "need_date" | "need_time" | "day_over" | "need_experience" | "need_question";
}

interface ToolTraceProps {
  status?: BeechStatus;
  thought?: string | null;
  elapsed_ms?: number | null;
  entries: ToolTraceEntry[];
  /** ターン確定後は畳む（会話ログが検索ログで埋まらないように）。 */
  collapsed?: boolean;
}

function queryLabel(key: TKey, query: string): string {
  const hide = getLang() === "en" && /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u.test(query);
  return t(hide ? `${key}.no_query` as TKey : key, { q: query });
}

/** ツールごとの見出し（何を調べているか）。未知のツールは事実だけ出す。 */
function describeEntry(entry: ToolTraceEntry, planOnly = false): string {
  const done = entry.status === "done";
  if (entry.planKey) return t(`trace.action.${entry.planKey}.${done ? "done" : "running"}` as TKey);
  if (entry.tool === "_read") return t(done ? "trace.read.done" : "trace.read.running");
  if (entry.tool === "search_knowledge") {
    const queries = entry.queries?.filter(Boolean) ?? [];
    const label = queries.length > 0 ? queries.join(" / ") : stripLabel(entry.label);
    // 先回りの検索は、終わったあとも「場所が書かれていないので」の理由を残す
    const key = entry.presearch
      ? done
        ? "trace.search.presearch_done"
        : "trace.search.presearch"
      : done
        ? "trace.search.done"
        : "trace.search.running";
    return queryLabel(key, label);
  }
  if (entry.tool === "plan_day") {
    const ask = entry.planStatus && entry.planStatus !== "ok" ? entry.planStatus : null;
    return t(!done ? "trace.plan.running" : ask ? `trace.plan.${ask}` : "trace.plan.done");
  }
  if (entry.tool === "scope_note") return t(done ? "trace.scope.done" : "trace.scope.running");
  if (entry.tool === "_compose" && planOnly)
    return t(done ? "trace.compose_plan.done" : "trace.compose_plan.running");
  if (entry.tool === "grep_knowledge") {
    const pattern = entry.pattern || stripLabel(entry.label);
    return queryLabel(done ? "trace.grep.done" : "trace.grep.running", pattern);
  }
  if (entry.tool === "_compose") return t(entry.status === "done" ? "trace.compose.done" : "trace.compose.running");
  if (entry.tool === "_revise") return t("trace.revise");
  return entry.label || t("trace.other");
}

/** バックエンドの label は「鳥海の情報を探しています: …」の完成形。前置きだけ剥がして再利用する。 */
function stripLabel(label: string): string {
  const i = label.indexOf(": ");
  return i >= 0 ? label.slice(i + 2) : label;
}

/** プランだけを組んだターンは、その説明を書いていると伝える。 */
function isPlanOnly(entries: ToolTraceEntry[]): boolean {
  return entries.some(entry => entry.tool === "plan_day" && (entry.planStatus ?? "ok") === "ok")
    && !entries.some(entry => entry.tool === "search_knowledge" || entry.tool === "grep_knowledge");
}

/** 進行中は最新の段だけをその場で差し替える。 */
export function ThinkingLine({ entries, status }: { entries: ToolTraceEntry[]; status?: BeechStatus }) {
  useLang();
  const entry = [...entries].reverse().find(e => e.status === "running") ?? entries.at(-1);
  if (!entry) return null;
  const text = describeEntry({ ...entry, status: "running" }, isPlanOnly(entries));
  return <div className="chat-thinking" data-testid="chat-thinking">
    <BeechThinking size="xs" status={status ?? statusFromTool(entry.tool)} />
    <div role="status" aria-live="polite" className="chat-thinking-status">
      <span key={text} className="chat-thinking-text" data-testid="chat-thinking-line">{text}</span>
    </div>
  </div>;
}

/** 古い会話の段も一覧に戻さず、短い一文として読む。 */
export function ThoughtSummary({ entries = [], thought, elapsed_ms }: Omit<ToolTraceProps, "collapsed">) {
  useLang();
  if (!thought && entries.length === 0) return null;
  const fallback = entries.map(entry => describeEntry({ ...entry, status: "done" }, isPlanOnly(entries)))
    .map(text => text.replace(/[。.…]+$/u, ""));
  const text = thought || fallback.join(getLang() === "ja" ? "、" : ", ") + (getLang() === "ja" ? "。" : ".");
  return <details className="chat-thought" data-testid="chat-thought">
    <summary data-testid="chat-thought-summary">{t(thought && elapsed_ms != null ? "thought.elapsed" : "thought.title", { n: Math.max(1, Math.round((elapsed_ms ?? 0) / 1000)) })}</summary>
    <p data-testid="chat-thought-text">{text}</p>
  </details>;
}

/** 既存の呼び出し元の移行用。 */
export function ToolTrace({ collapsed, ...props }: ToolTraceProps) {
  return collapsed ? <ThoughtSummary {...props} /> : <ThinkingLine entries={props.entries} status={props.status} />;
}

/** API keys are localized here, including durable meta.trace on reload. */
export function planTraceEntries(rows: unknown): ToolTraceEntry[] {
  if (!Array.isArray(rows)) return [];
  const keys = new Set(["read", "experience", "weather", "availability", "travel", "lunch", "next_question", "plan", "compose"]);
  return rows.filter((row): row is PlanTraceRow => !!row && typeof row.key === "string" && keys.has(row.key))
    .map((row, index) => ({ id: `plan-${index}`, tool: "_plan_action", label: "", planKey: row.key, status: "done" }));
}
