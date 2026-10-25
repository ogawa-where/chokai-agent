import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ToolTrace, type ToolTraceEntry } from "../src/app/components/ToolTrace";
import { setCurrentLang } from "../src/app/lib/i18n";

import okFixture from "./fixtures/plan_ok.json";
import type { Decision } from "../src/app/lib/plan";

const running: ToolTraceEntry = { id: "search", tool: "search_knowledge", label: "検索中: 丸池様", queries: ["丸池様"], status: "running" };
const done: ToolTraceEntry = { ...running, status: "done", result: { id: "search", tool: "search_knowledge", hit_count: 5, no_hit: false, docs: [], elapsed_ms: 1 } };
const miss: ToolTraceEntry = { ...done, result: { ...done.result!, no_hit: true, hit_count: 0 } };

describe("ToolTrace", () => {
  it("renders nothing without entries", () => {
    expect(render(<ToolTrace entries={[]} />).container).toBeEmptyDOMElement();
  });
  it.each(["ja", "en"] as const)("renders search running/done and presearch in %s", (lang) => {
    setCurrentLang(lang);
    const { rerender } = render(<ToolTrace entries={[running]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent(lang === "ja" ? "鳥海の情報を探しています：丸池様" : "Looking through Chōkai's information");
    expect(screen.getByTestId("tool-trace-entry")).toHaveAttribute("data-status", "running");
    rerender(<ToolTrace entries={[{ ...running, presearch: true }]} />);
    expect(screen.getByTestId("chat-tool-trace")).toHaveTextContent(lang === "ja" ? "場所が書かれていないので、候補の場所ごとに探しています：丸池様" : "No place was named, so I'm searching each likely place");
    rerender(<ToolTrace entries={[done]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent(lang === "ja" ? "✓鳥海の情報を探しました：丸池様" : "✓Looked through Chōkai's information");
    expect(screen.getByTestId("tool-trace-result")).toHaveTextContent(lang === "ja" ? "見つかりました" : "Found");
    expect(screen.getByTestId("tool-trace-result").textContent).not.toMatch(/\d/);
  });
  it.each(["search_knowledge", "grep_knowledge"])("uses the next tool to explain a failed %s", (tool) => {
    const { rerender } = render(<ToolTrace entries={[{ ...miss, tool }, { ...running, id: "next" }]} />);
    expect(screen.getByTestId("tool-trace-result")).toHaveTextContent("見つからなかったので、別の言葉で探し直します");
    rerender(<ToolTrace entries={[{ ...miss, tool }, { id: "compose", tool: "_compose", label: "", status: "running" }]} />);
    expect(screen.getByTestId("tool-trace-result")).toHaveTextContent("見つかりませんでした");
  });
  it("checks source text and explains aliases without match counts", () => {
    const grep: ToolTraceEntry = { ...running, tool: "grep_knowledge", pattern: "滝ノ小屋" };
    const { rerender } = render(<ToolTrace entries={[grep]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent("原文で確かめています：滝ノ小屋");
    rerender(<ToolTrace entries={[{ ...grep, status: "done", result: { ...done.result!, total_matches: 7, expanded_from: { 入力: "滝ノ小屋", 展開: "滝の小屋" } } }]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent("✓原文で確かめました：滝ノ小屋");
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent("「滝ノ小屋」は別称なので「滝の小屋」で確かめました");
    expect(screen.getByTestId("tool-trace-result").textContent).toBe("見つかりました");
  });
  it("renders compose, revise, and a count-free collapsed heading", () => {
    const compose: ToolTraceEntry = { id: "compose", tool: "_compose", label: "", status: "running" };
    const { rerender } = render(<ToolTrace entries={[compose]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent("調べた内容をまとめています");
    rerender(<ToolTrace entries={[{ ...compose, status: "done" }, { id: "revise", tool: "_revise", label: "", status: "done" }]} collapsed />);
    const trace = screen.getByTestId("chat-tool-trace");
    expect(trace.tagName).toBe("DETAILS");
    expect(trace).not.toHaveAttribute("open");
    expect(trace.querySelector("summary")?.textContent).toBe("どう調べたか");
    // 言い直しは完了しても先頭の記号を付けない。
    const rows = screen.getAllByTestId("tool-trace-entry");
    expect(rows[1]).toHaveTextContent("資料と突き合わせて言い直しました");
    expect(rows[1]).not.toHaveTextContent("✓");
    expect(trace).toHaveTextContent("✓調べた内容をまとめました");
    expect(trace).toHaveTextContent("資料と突き合わせて言い直しました");
    expect(screen.getAllByTestId("tool-trace-entry")).toHaveLength(2);
  });
  it.each(["ja", "en"] as const)("renders the reading row in %s", (lang) => {
    setCurrentLang(lang);
    const read: ToolTraceEntry = { id: "turn-read", tool: "_read", label: "", status: "running" };
    const { rerender } = render(<ToolTrace entries={[read]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent(lang === "ja" ? "ご要望を読んでいます…" : "Reading your request…");
    rerender(<ToolTrace entries={[{ ...read, status: "done" }]} collapsed />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent(lang === "ja" ? "✓ご要望を読みました" : "✓Read your request");
    expect(screen.getByTestId("chat-tool-trace")).not.toHaveAttribute("open");
  });
  it("preserves unknown tool labels", () => {
    render(<ToolTrace entries={[{ ...running, tool: "future", label: "調査中" }]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent("調査中");
  });
});

describe("ToolTrace: プラン・先回り・順序（実機の確認 2026-10-20）", () => {
  const start = (id: string, tool: string, extra: Partial<ToolTraceEntry> = {}): ToolTraceEntry => ({
    id,
    tool,
    label: "",
    status: "running",
    ...extra,
  });
  const end = (e: ToolTraceEntry, no_hit = false): ToolTraceEntry => ({
    ...e,
    status: "done",
    result: { id: e.id, tool: e.tool, hit_count: no_hit ? 0 : 3, no_hit, docs: [], elapsed_ms: 1 },
  });
  it("plan_day は「プランを組み立てています…／組みました」で、「見つかりました」は付けない", () => {
    render(<ToolTrace entries={[end(start("p", "plan_day")), end(start("c", "_compose"))]} />);
    const rows = screen.getAllByTestId("tool-trace-entry");
    expect(rows[0]).toHaveTextContent("プランを組みました");
    expect(rows[0]).not.toHaveTextContent("見つかりました");
    expect(rows[1]).toHaveTextContent("プランの説明を書きました");
  });
  it("組めなかったプランは一言、検索を伴うプランの本文は「まとめています」", () => {
    render(
      <ToolTrace
        entries={[end(start("p", "plan_day"), true), end(start("s", "search_knowledge", { queries: ["昼食"] })), start("c", "_compose")]}
      />,
    );
    const rows = screen.getAllByTestId("tool-trace-entry");
    expect(rows[0]).toHaveTextContent("この条件では組めませんでした");
    expect(rows[2]).toHaveTextContent("調べた内容をまとめています");
  });
  it("先回りの検索は終わったあとも理由を残す", () => {
    render(<ToolTrace entries={[end(start("s", "search_knowledge", { queries: ["祓川のトイレ"], presearch: true }))]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent(
      "場所が書かれていないので、候補の場所ごとに探しました：祓川のトイレ",
    );
  });
});

describe("plan decisions", () => {
  it.each(["ja", "en"] as const)("keeps six child rows and the plan heading in %s", (lang) => {
    setCurrentLang(lang);
    const decisions: Decision[] = (okFixture.decisions as Decision[]).map((decision) => ({
      ...decision, text: lang === "en" ? `Backend explanation: ${decision.key}` : decision.text,
    }));
    const entry: ToolTraceEntry = { id: "p", tool: "plan_day", label: "", status: "done", decisions };
    const { rerender } = render(<ToolTrace entries={[entry]} />);
    const icons = Array(6).fill("・");
    screen.getAllByTestId("tool-trace-decision").forEach((row, i) => {
      expect(row).toHaveAttribute("data-key", decisions[i].key);
      expect(row.textContent).toBe(icons[i] + decisions[i].text);
      expect(row.querySelector("[aria-hidden]")).toHaveTextContent("・");
      expect(screen.getByTestId("tool-trace-entry")).toContainElement(row);
    });
    expect(screen.getAllByTestId("tool-trace-decision")).toHaveLength(6);
    rerender(<ToolTrace entries={[done, entry]} collapsed />);
    const trace = screen.getByTestId("chat-tool-trace");
    expect(trace).not.toHaveAttribute("open");
    expect(trace.querySelector("summary")).toHaveTextContent(lang === "ja" ? "どう組んだか" : "How I planned it");
    fireEvent.click(trace.querySelector("summary")!);
    expect(screen.getAllByTestId("tool-trace-decision")).toHaveLength(6);
    rerender(<ToolTrace entries={[{ ...entry, decisions: undefined }]} collapsed />);
    expect(screen.queryByTestId("tool-trace-decision")).not.toBeInTheDocument();
    rerender(<ToolTrace entries={[done]} collapsed />);
    expect(trace.querySelector("summary")).toHaveTextContent(lang === "ja" ? "どう調べたか" : "How I looked into it");
  });
});

describe("ToolTrace: 聞き返しのターン（実機の確認 2026-10-21）", () => {
  const ask = (status: "need_date" | "need_time" | "day_over"): ToolTraceEntry => ({
    id: "p",
    tool: "plan_day",
    label: "",
    status: "done",
    planStatus: status,
    result: { id: "p", tool: "plan_day", hit_count: 0, no_hit: true, docs: [], elapsed_ms: 1 },
  });
  it("次の問いを決めたら、見出しは「どう組んだか」", () => {
    render(<ToolTrace entries={[ask("need_time")]} collapsed />);
    const row = screen.getByTestId("tool-trace-entry");
    expect(row).toHaveTextContent("次に伺うことを決めました");
    expect(row).not.toHaveTextContent("組めませんでした");
    expect(screen.getByTestId("chat-tool-trace")).toHaveTextContent("どう組んだか");
  });
  it("聞き返しのターンの本文の行は「プランの説明」ではなく「まとめました」", () => {
    render(
      <ToolTrace
        entries={[ask("need_date"), { id: "c", tool: "_compose", label: "", status: "done" }]}
      />,
    );
    expect(screen.getAllByTestId("tool-trace-entry")[1]).toHaveTextContent("調べた内容をまとめました");
  });
  it("日の終わりは別の日を伺う理由を残す", () => {
    render(<ToolTrace entries={[ask("need_date"), { ...ask("day_over"), id: "q" }]} />);
    const rows = screen.getAllByTestId("tool-trace-entry");
    expect(rows[0]).toHaveTextContent("次に伺うことを決めました");
    expect(rows[1]).toHaveTextContent("その日はもう組めないので、別の日を伺うことにしました");
  });
  it("keeps the reason for asking another day in English", () => {
    setCurrentLang("en");
    render(<ToolTrace entries={[ask("day_over")]} />);
    expect(screen.getByTestId("tool-trace-entry")).toHaveTextContent("That day is nearly over, so I decided to ask for another day");
    setCurrentLang("ja");
  });
});

describe("ToolTrace の書面表示", () => {
  it.each([false, true])("開閉どちらも罫なしの14pxの記録にする (collapsed=%s)", (collapsed) => {
    render(<ToolTrace entries={[done]} collapsed={collapsed} />);
    const trace = screen.getByTestId("chat-tool-trace");
    expect(trace).toHaveClass("tool-trace", "text-muted-foreground");
    for (const name of ["bg-card", "rounded-lg", "border"]) expect(trace).not.toHaveClass(name);
    expect(trace).toHaveStyle({ fontSize: "14px" });
  });
  it.each(["ja", "en"] as const)("完了印と進行中の末尾だけを表示する (%s)", (lang) => {
    setCurrentLang(lang);
    const tools = ["_read", "search_knowledge", "plan_day", "scope_note", "_compose", "grep_knowledge", "_revise", "future"];
    const entries = tools.flatMap((tool) => (["running", "done"] as const).map((status) => ({ id: `${tool}-${status}`, tool, status, label: "調査中" })));
    render(<ToolTrace entries={entries} />);
    screen.getAllByTestId("tool-trace-entry").forEach((row, index) => {
      const entry = entries[index];
      const text = row.textContent!;
      expect(text.replace(/^✓/, "")).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
      if (entry.status === "running") {
        expect(text).toMatch(/…$/);
        expect(text).not.toMatch(/……|\.\.\.…/);
        expect(row.querySelector("[aria-hidden]")?.textContent ?? "").toBe("");
      } else if (entry.tool === "_revise") {
        expect(row.querySelector("[aria-hidden]")?.textContent ?? "").toBe("");
      } else expect(text).toMatch(/^✓/);
    });
  });
  it.each(["調査中…", "Investigating..."])("既存の末尾記号を重ねない (%s)", (label) => {
    render(<ToolTrace entries={[{ ...running, tool: "future", label }]} />);
    expect(screen.getByTestId("tool-trace-entry").textContent).toBe(label);
  });
});

// All six query-bearing row variants share the same language rule.
describe("trace query language", () => {
  const variants = [
    { tool: "search_knowledge", presearch: false },
    { tool: "search_knowledge", presearch: true },
    { tool: "grep_knowledge", presearch: false },
  ];
  it.each(variants.flatMap(v => (["running", "done"] as const).map(status => ({ ...v, status }))))(
    "filters queries for $tool/$presearch/$status", (variant) => {
      const { rerender } = render(<ToolTrace entries={[]} />);
      for (const lang of ["en", "ja"] as const) {
        setCurrentLang(lang);
        for (const query of ["丸池様はどんな湧水か", "マルイケ", "まるいけ", "Maruike-sama"]) {
          rerender(<ToolTrace entries={[{ ...running, ...variant, queries: [query], pattern: query }]} />);
          const row = screen.getByTestId("tool-trace-entry").textContent!;
          if (lang === "en" && query !== "Maruike-sama") {
            expect(row).not.toContain(query);
            expect(row).not.toContain(":");
          } else expect(row).toContain(query);
        }
      }
    },
  );
});
