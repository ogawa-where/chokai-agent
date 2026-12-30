import { act, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as timing from "../src/app/lib/revealTiming";
import { useReveal, useTraceBeat } from "../src/app/lib/useReveal";
import { ToolTrace } from "../src/app/components/ToolTrace";
import { planTraceEntries } from "../src/app/lib/toolTrace";
import { LangProvider } from "../src/app/lib/i18n";
import { PlanSummaryCard } from "../src/app/components/PlanPanel";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
it("定数と行数ごとの正直な時間", () => {
  expect([
    timing.INTAKE_BEAT_MS,
    timing.TEXT_REVEAL_MS,
    timing.PLAN_BEAT_MS,
    timing.PLAN_TEXT_MS,
    timing.PLAN_ROW_MIN_MS,
    timing.PLAN_ROW_MAX_MS,
    timing.PLAN_ROW_STAGGER_MS,
    timing.PLAN_ROW_FADE_MS,
    timing.PLAN_ROWS_MAX_MS,
  ]).toEqual([800, 1200, 2400, 1200, 350, 700, 90, 280, 900]);
  expect([2, 5, 8].map(timing.planRowMs)).toEqual([700, 480, 350]);
  expect([2, 5, 8].map((count) => timing.beatMs("plan", count))).toEqual([1400, 2400, 2800]);
  expect(timing.beatMs("plan", 0)).toBe(0);
});
it.each([
  [null, "ok", "plan"],
  ["need_question", "ok", "plan"],
  ["ok", "ok", "intake"],
  ["need_question", "need_question", "intake"],
] as const)("最初のプランの判定 %s → %s", (previous, status, expected) => {
  expect(timing.revealKind(previous ? { status: previous } : null, { status })).toBe(expected);
});
it("進みの行を1行ずつ終え、文の後に要約カードを表示する", () => {
  vi.useFakeTimers();
  const request = { text: "プランの説明".repeat(100), kind: "plan" as const, rowCount: 5 };
  function Response() {
    const reveal = useReveal(request);
    const step = useTraceBeat(request, 5, reveal.phase === "beat", request.kind);
    return (
      <>
        <span data-testid="phase">{reveal.phase}</span>
        {reveal.phase === "beat" && (
          <div data-testid="tree">
            {Array.from({ length: Math.min(5, Math.floor(step / 2) + 1) }, (_, i) => (
              <span key={i} data-testid="row">
                {step > i * 2 ? "done" : "running"}
              </span>
            ))}
          </div>
        )}
        <p>{reveal.text}</p>
        {reveal.done && <PlanSummaryCard plan={fixture as PlanPayload} onOpen={() => {}} animateRows />}
      </>
    );
  }
  const { container } = render(<Response />);
  expect(screen.getByTestId("tree")).toBeInTheDocument();
  expect(screen.getAllByTestId("row").map((x) => x.textContent)).toEqual(["running"]);
  void act(() => vi.advanceTimersByTime(480));
  expect(screen.getAllByTestId("row").map((x) => x.textContent)).toEqual(["done", "running"]);
  void act(() => vi.advanceTimersByTime(1920));
  expect(screen.getByTestId("phase")).toHaveTextContent("text");
  expect(screen.queryByTestId("plan-summary")).toBeNull();
  void act(() => vi.advanceTimersByTime(1160));
  expect(screen.queryByText(request.text)).toBeNull();
  void act(() => vi.advanceTimersByTime(40));
  expect(screen.getByText(request.text)).toBeInTheDocument();
  const rows = container.querySelectorAll(".plan-row-in");
  expect(rows.length).toBeGreaterThan(1);
  rows.forEach((row, i) => expect((row as HTMLElement).style.getPropertyValue("--i")).toBe(String(i)));
});
it.each([false, true])("復元・reduced-motion はカードを動かさない（reduce=%s）", (reduced) => {
  vi.stubGlobal("matchMedia", () => ({ matches: reduced }));
  const { result } = renderHook(() => useReveal(reduced ? { text: "全文", kind: "plan", rowCount: 5 } : null));
  expect(result.current.done).toBe(true);
  const { container } = render(
    <PlanSummaryCard plan={fixture as PlanPayload} onOpen={() => {}} animateRows={reduced} />,
  );
  expect(screen.getByTestId("plan-summary")).toBeInTheDocument();
  expect(container.querySelector(".plan-row-in")).toBeNull();
});

it.each(["ja", "en"] as const)("移動とお昼の進みを %s で表示する", (lang) => {
  vi.useFakeTimers();
  const entries = planTraceEntries([{ key: "travel" }, { key: "lunch" }]);
  const { rerender } = render(
    <LangProvider initial={lang}>
      <ToolTrace entries={[{ ...entries[0]!, status: "running" }]} />
    </LangProvider>,
  );
  expect(screen.getByTestId("chat-thinking-line")).toHaveTextContent(
    lang === "ja" ? "移動の時間を計算しています…" : "Calculating travel times…",
  );
  rerender(
    <LangProvider initial={lang}>
      <ToolTrace entries={[entries[0]!, { ...entries[1]!, status: "running" }]} />
    </LangProvider>,
  );
  void act(() => vi.advanceTimersByTime(1200));
  expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(2);
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent(
    lang === "ja" ? "お昼の場所を選んでいます…" : "Choosing a lunch spot…",
  );
  rerender(
    <LangProvider initial={lang}>
      <ToolTrace entries={entries} collapsed />
    </LangProvider>,
  );
  void act(() => vi.advanceTimersByTime(900));
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent(
    lang === "ja"
      ? "移動の時間を計算しました、お昼の場所を選びました。"
      : "Calculated travel times, Chose a lunch spot.",
  );
});
