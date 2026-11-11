import { useEffect, useRef, useState } from "react";
import { statusFromTool, type BeechStatus } from "../lib/beech";
import { BeechThinking } from "./BeechThinking";
import type { ToolEndPayload, ToolStartPayload } from "../lib/chat-stream";
import type { Decision } from "../lib/plan";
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
  queuePosition?: number | null;
  status?: BeechStatus;
  thought?: string | null;
  elapsed_ms?: number | null;
  entries: ToolTraceEntry[];
  /** ターン確定後は畳む（会話ログが検索ログで埋まらないように）。 */
  collapsed?: boolean;
  replay?: boolean;
  /** 最初の本文が届いたら、残りの段を400msずつ見せて畳む。 */
  answerStarted?: boolean;
  onSettled?: () => void;
  immediate?: boolean;
}

function queryLabel(key: TKey, query: string): string {
  const hide = getLang() === "en" && /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u.test(query);
  return t(hide ? `${key}.no_query` as TKey : key, { q: query });
}

/** ツールごとの見出し（何を調べているか）。未知のツールは事実だけ出す。 */
function describeEntry(entry: ToolTraceEntry, planOnly = false, researched = true): string {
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
  if (entry.tool === "edit_plan") return t(done ? "trace.edit.done" : "trace.edit.running");
  if (entry.tool.includes("weather")) return t(done ? "trace.weather.done" : "trace.weather.running");
  if (entry.tool === "scope_note") return t(done ? "trace.scope.done" : "trace.scope.running");
  if (entry.tool === "_compose" && planOnly)
    return t(done ? "trace.compose_plan.done" : "trace.compose_plan.running");
  if (entry.tool === "grep_knowledge") {
    const pattern = entry.pattern || stripLabel(entry.label);
    return queryLabel(done ? "trace.grep.done" : "trace.grep.running", pattern);
  }
  if (entry.tool === "_compose") return t(!researched ? (done ? "trace.reply.done" : "trace.reply.running") : done ? "trace.compose.done" : "trace.compose.running");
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

/** 検索（資料・原文）をしたターンか。何も調べていないターンの最後の段は「返事を書いています」にする。 */
function isResearched(entries: ToolTraceEntry[]): boolean {
  return entries.some(entry => entry.tool === "search_knowledge" || entry.tool === "grep_knowledge");
}

/** 見せる段：範囲外の判定をしたときだけ scope_note を出し、同じ文の段は続けて出さない。 */
export function visibleEntries(entries: ToolTraceEntry[], planOnly = false): ToolTraceEntry[] {
  const out: ToolTraceEntry[] = [];
  let last = "";
  for (const entry of entries) {
    if (entry.tool === "scope_note" && !entry.out_of_scope) continue;
    const text = describeEntry({ ...entry, status: "done" }, planOnly, isResearched(entries)).replace(/[。.…]+$/u, "");
    if (text === last) continue;
    last = text;
    out.push(entry);
  }
  return out;
}

/** Events remain visible for a reading beat, independent of answer rendering. */
export function ThinkingLine({ entries, status }: { entries: ToolTraceEntry[]; status?: BeechStatus }) {
  return <ToolTrace entries={entries} status={status} />;
}

/** 保存済みの段と要約を開いて読み返せる。 */
export function ThoughtSummary({ entries = [], thought, elapsed_ms }: Omit<ToolTraceProps, "collapsed">) {
  useLang();
  if (!thought && entries.length === 0) return null;
  const researched = isResearched(entries);
  const listed = visibleEntries(entries, isPlanOnly(entries));
  const fallback = listed.map(entry => describeEntry({ ...entry, status: "done" }, isPlanOnly(entries), researched))
    .map(text => text.replace(/[。.…]+$/u, ""));
  const text = thought || fallback.join(getLang() === "ja" ? "、" : ", ") + (getLang() === "ja" ? "。" : ".");
  return <details className="chat-thought" data-testid="chat-thought">
    <summary data-testid="chat-thought-summary">{t(elapsed_ms != null ? "thought.elapsed" : "thought.title", { n: Math.max(1, Math.round((elapsed_ms ?? 0) / 1000)) })}</summary>
    {listed.length > 0 && <ul>{listed.map(entry => <li key={entry.id}>{describeEntry({ ...entry, status: "done" }, isPlanOnly(entries), researched)}</li>)}</ul>}
    <p data-testid="chat-thought-text">{text}</p>
  </details>;
}

/** 段の見せ方の間（ミリ秒）。急がせず、しかし待たせすぎない。 */
const STEP_MS_LIVE = 1200;     // 処理中：次の段が来ていても 1 段を 1.2 秒は見せる
const STEP_MS_SETTLE = 800;    // 処理が終わった後：残りの段を 0.8 秒ずつ
const SUMMARY_MS = 900;        // 考えの要約の 1 文ずつ
const MIN_TOTAL_MS = 1500;     // 全体の最短
const STEPS_AFTER_DONE = 3;    // 終わった後に見せる段は最後の 3 つまで

/** Historical messages open immediately; only the current turn plays its queue. */
export function ToolTrace({ collapsed = false, replay = false, ...props }: ToolTraceProps) {
  useLang();
  const entries = visibleEntries(props.entries, isPlanOnly(props.entries));
  const historical = useRef(collapsed && !replay);
  const played = useRef(!collapsed && props.entries.length > 0);
  if (!collapsed && props.entries.length) played.current = true;
  if (collapsed && !replay && !played.current) historical.current = true;
  const [visible, setVisible] = useState(1);
  const [summaryCount, setSummaryCount] = useState(0);
  const [finished, setFinished] = useState(historical.current);
  const started = useRef(Date.now());
  // 本文を出したあとで done の経過時間が届いても、畳んだ見出しは動かさない。
  const settledElapsed = useRef<number | undefined>(undefined);
  const beat = useRef(Date.now());
  const lines = (props.thought?.match(/[^。.!?]+[。.!?]*/gu) ?? []).map(s => s.trim()).filter(Boolean).slice(0, 2);
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const complete = props.answerStarted || collapsed || props.status === "generating" || props.status === "done";
  const playback = useRef({ visible: 1, summaryCount: 0, from: 0 });
  const [from, setFrom] = useState(0);
  useEffect(() => {
    if (finished || historical.current) props.onSettled?.();
  }, [finished, props.onSettled]);
  useEffect(() => {
    if (props.immediate || (reduced && complete)) { setFinished(true); return; }
    if (historical.current || finished) return;
    const timer = setInterval(() => {
      const now = Date.now();
      const current = playback.current;
      if (current.visible < entries.length) {
        // 研究者 2026-11-05：段が 400ms ごとに切り替わると急かされて見える。
        // 1段ずつゆっくり見せ（処理中 1.2 秒・終わった後 0.8 秒）、終わった後に段が多く残っていれば
        // 最後の3段だけを見せて全体が長引かないようにする。
        if (now - beat.current >= (complete ? STEP_MS_SETTLE : STEP_MS_LIVE)) {
          if (complete && entries.length - current.visible > STEPS_AFTER_DONE) {
            // 途中の段は飛ばし、最後の3段を1段ずつ（飛んだ先は1行から積み上げる）
            current.visible = entries.length - STEPS_AFTER_DONE + 1;
            current.from = current.visible - 1;
            setFrom(current.from);
          } else current.visible++;
          setVisible(current.visible);
          beat.current = now;
        }
      } else if (complete && now - beat.current >= SUMMARY_MS) {
        if (current.summaryCount < lines.length) {
          current.summaryCount++;
          setSummaryCount(current.summaryCount);
          beat.current = now;
        } else if (now - started.current >= MIN_TOTAL_MS) setFinished(true);
      }
    }, 50);
    return () => clearInterval(timer);
  }, [entries.length, complete, collapsed, lines.length, finished, reduced, props.immediate]);
  if (finished && props.answerStarted && settledElapsed.current === undefined)
    settledElapsed.current = props.elapsed_ms ?? Date.now() - started.current;
  if (props.queuePosition != null) return <p role="status" aria-live="polite" className="chat-progress" data-testid="chat-queue">{t("trace.queue", { n: props.queuePosition })}</p>;
  if (finished || historical.current) return <ThoughtSummary {...props} elapsed_ms={settledElapsed.current ?? props.elapsed_ms} />;
  const shown = summaryCount >= 3 ? [] : entries.slice(from, visible).slice(-(3 - summaryCount));
  if (!shown.length && !lines.length) return null;
  return <div className="chat-thinking" data-testid="chat-thinking">
    <BeechThinking size="xs" status={props.status ?? statusFromTool(shown.at(-1)?.tool ?? "_read")} />
    <div role="status" aria-live="polite" className="chat-thinking-status">
      {shown.map((entry, i) => <span key={entry.id} className={`chat-thinking-text${i < shown.length - 1 ? " chat-thinking-previous" : ""}`} data-testid="chat-thinking-line">{describeEntry({ ...entry, status: "running" }, isPlanOnly(props.entries), isResearched(props.entries))}</span>)}
      {lines.slice(0, summaryCount).map((line, i) => <span className="chat-thinking-text chat-thinking-summary" key={`thought-${i}`}>{line}</span>)}
    </div>
  </div>;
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
