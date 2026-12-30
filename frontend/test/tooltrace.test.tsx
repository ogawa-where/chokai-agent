import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ToolTrace, type ToolTraceEntry } from "../src/app/components/ToolTrace";
import { setCurrentLang } from "../src/app/lib/i18n";

afterEach(() => {
  setCurrentLang("ja");
  vi.useRealTimers();
});
const entry = (tool: string, extra: Partial<ToolTraceEntry> = {}): ToolTraceEntry => ({
  id: tool,
  tool,
  label: "",
  status: "running",
  ...extra,
});
it("段が無いときは表示しない", () => {
  expect(render(<ToolTrace entries={[]} />).container).toBeEmptyDOMElement();
});
it.each([
  "_read",
  "search_knowledge",
  "grep_knowledge",
  "plan_day",
  "edit_plan",
  "weather_forecast",
  "scope_note",
  "_compose",
  "_revise",
])("%s の進行と完了を一行・散文で表示する", (tool) => {
  vi.useFakeTimers();
  const entries = [entry(tool, { queries: ["丸池様"], pattern: "丸池様", out_of_scope: true })];
  const { rerender } = render(<ToolTrace entries={entries} />);
  expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
  expect(screen.getByTestId("chat-thinking-line").textContent).not.toBe("");
  rerender(<ToolTrace entries={entries} collapsed />);
  void act(() => vi.advanceTimersByTime(1500));
  expect(screen.getByTestId("chat-thought")).not.toHaveAttribute("open");
  expect(screen.getByTestId("chat-thought-summary")).toHaveTextContent("考えた内容");
  expect(screen.getByTestId("chat-thought-text").textContent).not.toBe("");
  expect(screen.queryByTestId("tool-trace-entry")).toBeNull();
});
it.each(["search_knowledge", "grep_knowledge"])("%s の検索結果や別称は段を増やさず散文に任せる", (tool) => {
  render(
    <ToolTrace
      entries={[
        entry(tool, {
          status: "done",
          result: {
            id: tool,
            tool,
            hit_count: 0,
            no_hit: true,
            docs: [],
            elapsed_ms: 1,
            expanded_from: { 入力: "滝ノ小屋", 展開: "滝の小屋" },
          },
        }),
        entry("_compose"),
      ]}
    />,
  );
  expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
  expect(screen.getByTestId("chat-thinking-line").textContent).not.toBe("");
  expect(screen.queryByTestId("tool-trace-result")).toBeNull();
});
it("先回りの検索理由は古い会話の散文にも残る", () => {
  render(<ToolTrace collapsed entries={[entry("search_knowledge", { presearch: true, queries: ["祓川のトイレ"] })]} />);
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent(
    "場所が書かれていないので、候補の場所ごとに探しました：祓川のトイレ",
  );
});
it("決定の子行と完了印を出さず backend の散文を読む", () => {
  render(
    <ToolTrace
      collapsed
      thought="天気を確かめ、森を中心に組みました。"
      entries={[entry("plan_day", { decisions: [{ key: "weather", text: "古い決定" }] })]}
    />,
  );
  expect(screen.queryByTestId("tool-trace-decision")).toBeNull();
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent("天気を確かめ、森を中心に組みました。");
  expect(screen.getByTestId("chat-thought")).not.toHaveTextContent("古い決定");
});
it.each(["need_date", "need_time", "day_over"] as const)("%s の古い返答で聞き返しの理由を残す", (planStatus) => {
  render(<ToolTrace collapsed entries={[entry("plan_day", { planStatus })]} />);
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent(
    planStatus === "day_over" ? "別の日を伺うことにしました" : "次に伺うことを決めました",
  );
  expect(screen.getByTestId("chat-thought-text")).not.toHaveTextContent("組めませんでした");
});
it.each(["調査中…", "Investigating..."])("未知の段の文を保つ：%s", (label) => {
  render(<ToolTrace entries={[entry("future", { label })]} />);
  expect(screen.getByTestId("chat-thinking-line").textContent).toBe(label);
});
for (const tool of ["search_knowledge", "grep_knowledge"])
  for (const presearch of [true, false])
    for (const collapsed of [true, false]) {
      it(`${tool}/${presearch}/${collapsed}：英語に日本語の検索語を混ぜない`, () => {
        const { rerender } = render(<ToolTrace entries={[]} />);
        for (const lang of ["en", "ja"] as const)
          for (const query of ["丸池様", "マルイケ", "まるいけ", "Maruike-sama"]) {
            setCurrentLang(lang);
            rerender(
              <ToolTrace
                collapsed={collapsed}
                entries={[entry(tool, { presearch, queries: [query], pattern: query })]}
              />,
            );
            const text = screen.getByTestId(collapsed ? "chat-thought-text" : "chat-thinking-line").textContent!;
            if (lang === "en" && query !== "Maruike-sama") expect(text).not.toContain(query);
            else expect(text).toContain(query);
          }
      });
    }
it("プランだけを組んだ段は説明を書いていると伝え、聞き返しでは内容をまとめる", () => {
  vi.useFakeTimers();
  const { rerender } = render(<ToolTrace entries={[entry("plan_day", { status: "done" }), entry("_compose")]} />);
  void act(() => vi.advanceTimersByTime(1200));
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent("プランの説明を書いています");
  rerender(<ToolTrace entries={[entry("plan_day", { status: "done", planStatus: "need_date" }), entry("_compose")]} />);
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent("返事を書いています");
});
it("何も調べていないターンの最後の段は「返事を書いています」、調べたターンは「調べた内容をまとめています」", () => {
  vi.useFakeTimers();
  const { rerender } = render(<ToolTrace entries={[entry("_read", { status: "done" }), entry("_compose")]} />);
  void act(() => vi.advanceTimersByTime(1200));
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent("返事を書いています");
  setCurrentLang("en");
  rerender(<ToolTrace entries={[entry("_read", { status: "done" }), entry("_compose")]} />);
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent("Writing the reply");
  setCurrentLang("ja");
  rerender(
    <ToolTrace
      entries={[
        entry("_read", { status: "done" }),
        entry("search_knowledge", { queries: ["元滝"] }),
        entry("_compose"),
      ]}
    />,
  );
  void act(() => vi.advanceTimersByTime(2500));
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent("調べた内容をまとめています");
});
it("同じ段は続けて出さない（ご要望を読んでいます が2回続かない）", () => {
  vi.useFakeTimers();
  const entries = [
    entry("_read", { status: "done" }),
    { id: "plan-0", tool: "_plan_action", label: "", planKey: "read", status: "done" } as ToolTraceEntry,
    entry("_compose"),
  ];
  render(<ToolTrace entries={entries} collapsed thought="" />);
  void act(() => vi.advanceTimersByTime(2500));
  const text = screen.getByTestId("chat-thought-text").textContent!;
  expect(text.match(/ご要望を読みました/g)?.length ?? 0).toBeLessThanOrEqual(1);
});
it("scope_note の段は範囲外の判定をしたときだけ出す", () => {
  vi.useFakeTimers();
  const { rerender } = render(<ToolTrace entries={[entry("_read", { status: "done" }), entry("scope_note")]} />);
  void act(() => vi.advanceTimersByTime(3000));
  expect(screen.queryByText("ご案内できる範囲かを確かめています")).toBeNull();
  rerender(<ToolTrace entries={[entry("_read", { status: "done" }), entry("scope_note", { out_of_scope: true })]} />);
  void act(() => vi.advanceTimersByTime(3000));
  expect(screen.getByText("ご案内できる範囲かを確かめています")).toBeInTheDocument();
});
it("畳んだあとの一覧も進行中と同じ語（公園の資料を調べました）", () => {
  render(<ToolTrace collapsed entries={[entry("search_knowledge", { status: "done", queries: ["元滝 トイレ"] })]} />);
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent("公園の資料を調べました：元滝 トイレ");
  expect(screen.getByTestId("chat-thought-text")).not.toHaveTextContent("鳥海の情報を探しました");
});

it("順番待ちは本文位置の薄い一行だけで、調査の表示と混ざらない", () => {
  const { container, rerender } = render(
    <ToolTrace entries={[entry("_read")]} queuePosition={2} thought="確認しています。" />,
  );
  expect(screen.getByRole("status")).toHaveTextContent(/^順番待ち：あと 2 人$/);
  expect(screen.getByTestId("chat-queue")).toHaveClass("chat-progress");
  expect(container.querySelector("canvas")).toBeNull();
  expect(screen.queryByTestId("chat-thinking")).toBeNull();
  rerender(<ToolTrace entries={[entry("_read")]} queuePosition={null} />);
  expect(screen.queryByTestId("chat-queue")).toBeNull();
  expect(screen.getByTestId("chat-thinking-line")).toBeInTheDocument();
});
