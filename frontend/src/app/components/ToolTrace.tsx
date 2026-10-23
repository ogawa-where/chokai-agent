// ツール実行トレース（FR-1.4「何を調べているか」の可視化。06編 §4.3 / F5）。
//
// oc2026 は「1行のステータス文字列を上書き」だったが、本システムは同一ターンで
// 最大6回ツールを呼ぶ（R9 適応的停止＋戦略ラダー）。1行では「3回検索して2回外れ、
// grep に切り替えた」という試行錯誤そのものが見えないので、**行を消さずに積む**
// 累積型にする。進行中は開いたまま、ターン確定後は <details> で畳んで残す。
//
// ツール名→日本語ラベルの変換はここ（フロント）で行う。バックエンドが送るのは
// name と引数という事実だけ、表示文言は UI の関心事（06編 F6）。
// 英語（計画6 Task 5）: 見出し・結果は lib/i18n の辞書。描き直しは ToolTrace の useLang で受ける。
import type { ToolEndPayload, ToolStartPayload } from "../lib/chat-stream";
import type { Decision } from "../lib/plan";
import { t, useLang } from "../lib/i18n";

export interface ToolTraceEntry extends ToolStartPayload {
  status: "running" | "done";
  /** tool_end の要約（04編 §4.5-3）。running のあいだは未定義。 */
  result?: ToolEndPayload;
  decisions?: Decision[];
  /** plan_day の結果の状態（聞き返しなら、組めなかったのではなく聞いたと出す）。 */
  planStatus?: "ok" | "need_date" | "need_time" | "day_over";
}

interface ToolTraceProps {
  entries: ToolTraceEntry[];
  /** ターン確定後は畳む（会話ログが検索ログで埋まらないように）。 */
  collapsed?: boolean;
}

/** ツールごとの見出し（アイコン＋何を調べているか）。未知のツールは事実だけ出す。 */
function describeEntry(entry: ToolTraceEntry, planOnly = false): { icon: string; text: string } {
  const done = entry.status === "done";
  if (entry.tool === "_read") return { icon: "📝", text: t(done ? "trace.read.done" : "trace.read.running") };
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
    return { icon: "🔍", text: t(key, { q: label }) };
  }
  if (entry.tool === "plan_day") {
    const ask = entry.planStatus && entry.planStatus !== "ok" ? entry.planStatus : null;
    return {
      icon: "🗓",
      text: t(!done ? "trace.plan.running" : ask ? `trace.plan.${ask}` : "trace.plan.done"),
    };
  }
  if (entry.tool === "scope_note") return { icon: "📚", text: t(done ? "trace.scope.done" : "trace.scope.running") };
  if (entry.tool === "_compose" && planOnly)
    return { icon: "✍", text: t(done ? "trace.compose_plan.done" : "trace.compose_plan.running") };
  if (entry.tool === "grep_knowledge") {
    const pattern = entry.pattern || stripLabel(entry.label);
    return { icon: "📖", text: t(entry.status === "done" ? "trace.grep.done" : "trace.grep.running", { q: pattern }) };
  }
  if (entry.tool === "_compose") return { icon: "✍", text: t(entry.status === "done" ? "trace.compose.done" : "trace.compose.running") };
  if (entry.tool === "_revise") return { icon: "✎", text: t("trace.revise") };
  return { icon: "🛠", text: entry.label || t("trace.other") };
}

/** バックエンドの label は「鳥海の情報を探しています: …」の完成形。前置きだけ剥がして再利用する。 */
function stripLabel(label: string): string {
  const i = label.indexOf(": ");
  return i >= 0 ? label.slice(i + 2) : label;
}

/** Outcome text deliberately excludes hit counts. */
function summarizeResult(entry: ToolTraceEntry, hasNextTool: boolean): string | null {
  const r = entry.result;
  if (!r) return null;
  // プランは「見つかりました」ではない。組めなかったときだけ一言
  if (entry.tool === "plan_day")
    return r.no_hit && (!entry.planStatus || entry.planStatus === "ok") ? t("trace.plan.none") : null;
  if (entry.tool === "scope_note") return null;
  return r.no_hit ? t(hasNextTool ? "trace.retry" : "trace.no_hit") : t("trace.found");
}

/** grep の別称展開の理由を説明する。 */
function expansionNote(entry: ToolTraceEntry): string | null {
  const expanded = entry.result?.expanded_from;
  if (!expanded) return null;
  const from = expanded["入力"] ?? Object.values(expanded)[0];
  const to = expanded["展開"] ?? Object.values(expanded)[1];
  if (!from || !to) return null;
  return t("trace.alias", { from, to });
}

const DECISION_ICONS: Record<Decision["key"], string> = {
  weather: "🗓", safety: "⚠", conditions: "👪", area: "♨", excluded: "🚫", placed: "✓",
};

function ToolTraceRow({
  entry,
  hasNextTool,
  planOnly,
}: {
  entry: ToolTraceEntry;
  hasNextTool: boolean;
  planOnly: boolean;
}) {
  const { icon, text } = describeEntry(entry, planOnly);
  const result = summarizeResult(entry, hasNextTool);
  const note = expansionNote(entry);
  return (
    <li
      data-testid="tool-trace-entry"
      data-tool={entry.tool}
      data-status={entry.status}
      className="py-0.5"
    >
      <div className="flex items-start gap-2">
        <span aria-hidden className="shrink-0 leading-6">
          {/* 言い直しの行は「✎」のまま（設計 §21.14。完了の ✓ にすると判断の種類が見えない） */}
          {entry.status === "done" && entry.tool !== "_revise" ? "✓" : icon}
        </span>
        <span className="min-w-0 flex-1 break-words">
          {text}
          {note && <span className="ml-1 text-muted-foreground">{t("paren", { x: note })}</span>}
          {/* 結果の文は長い（「見つからなかったので、別の言葉で探し直します」）ので、右端に詰めず次の行に出す。 */}
          {result && (
            <span data-testid="tool-trace-result" className="block text-muted-foreground">
              {result}
            </span>
          )}
        </span>
      </div>
      {entry.tool === "plan_day" && !!entry.decisions?.length && (
        <ul className="ml-6 text-muted-foreground">
          {entry.decisions.slice(0, 6).map((decision) => (
            <li key={decision.key} data-testid="tool-trace-decision" data-key={decision.key} className="flex items-start gap-2 py-0.5">
              <span aria-hidden className="shrink-0">{DECISION_ICONS[decision.key]}</span>
              <span className="min-w-0 break-words">{decision.text}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function ToolTrace({ entries, collapsed = false }: ToolTraceProps) {
  useLang(); // 言語が変わったら描き直す（行の文はモジュールの t で作る）
  if (entries.length === 0) return null;

  // 検索も照合も無く、プランを組んだだけのターンは「まとめています」より「プランの説明を書いています」
  const planOnly =
    entries.some((e) => e.tool === "plan_day" && (e.planStatus ?? "ok") === "ok") &&
    !entries.some((e) => e.tool === "search_knowledge" || e.tool === "grep_knowledge");
  const rows = (
    <ul className="flex flex-col">
      {entries.map((entry, index) => (
        <ToolTraceRow
          key={entry.id}
          entry={entry}
          planOnly={planOnly}
          hasNextTool={entries.slice(index + 1).some((next) => !next.tool.startsWith("_"))}
        />
      ))}
    </ul>
  );

  const className =
    "rounded-lg border border-border bg-card px-3 py-2 text-muted-foreground";
  const style = { fontSize: "13px", lineHeight: 1.6 } as const;

  if (!collapsed) {
    return (
      <div data-testid="chat-tool-trace" className={className} style={style}>
        {rows}
      </div>
    );
  }
  return (
    <details data-testid="chat-tool-trace" className={className} style={style}>
      <summary className="cursor-pointer select-none">
        {t(entries.some((entry) => entry.tool === "plan_day" && entry.decisions?.length) ? "trace.summary_plan" : "trace.summary")}
      </summary>
      <div className="mt-1">{rows}</div>
    </details>
  );
}
