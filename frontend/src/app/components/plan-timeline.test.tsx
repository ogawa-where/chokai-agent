import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import fixture from "../../../test/fixtures/plan_ok.json";
import { PlanItinerary } from "./PlanItinerary";
import type { PlanPayload } from "../lib/plan";
import { setCurrentLang } from "../lib/i18n";

afterEach(() => vi.unstubAllGlobals());
it("出発から帰着までの時間軸と押せる区間を出し、体験をその場で開閉する", () => {
  setCurrentLang("ja");
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  plan.departure = {
    time: "9:00",
    label: "道の駅おおうち",
    travel_minutes: 42,
    travel_estimated: true,
  };
  plan.return_leg = {
    time: "16:40",
    label: "道の駅おおうち",
    travel_minutes: 25,
    travel_estimated: true,
  };
  const fetcher = vi.fn().mockResolvedValue({ ok: true });
  vi.stubGlobal("fetch", fetcher);
  const focus = vi.fn(),
    leg = vi.fn();
  render(
    <PlanItinerary
      plan={plan}
      onAction={vi.fn()}
      onFocusCard={focus}
      onFocusLeg={leg}
      conversationId={9}
    />,
  );
  const timeline = screen.getByTestId("plan-timeline");
  expect(within(timeline).getAllByTestId("timeline-row")[0]).toHaveAttribute(
    "data-kind",
    "departure",
  );
  expect(within(timeline).getAllByTestId("timeline-row").at(-1)).toHaveAttribute(
    "data-kind",
    "return",
  );
  expect(timeline).not.toHaveTextContent(/[①-⑳]|→/);
  const band = screen.getAllByTestId("timeline-leg")[0];
  expect(band.tagName).toBe("BUTTON");
  expect(band).toHaveStyle({ minHeight: "44px" });
  expect(band).toHaveTextContent("車で約42分");
  expect(band.getAttribute("aria-label")).toContain("道の駅おおうちから");
  fireEvent.click(band);
  expect(leg).toHaveBeenCalledWith(
    expect.objectContaining({ from_no: 0, to_no: plan.slots[0].no }),
  );
  const card = within(screen.getAllByTestId("plan-slot-card")[0]).getByRole("button");
  fireEvent.click(card);
  expect(focus).toHaveBeenLastCalledWith(plan.slots[0].no);
  expect(card).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("button", { name: "詳しく見る" })).toBeInTheDocument();
  fireEvent.click(card);
  expect(card).toHaveAttribute("aria-expanded", "false");
  expect(focus).toHaveBeenLastCalledWith(null);
  expect(fetcher).toHaveBeenCalledWith(
    expect.stringContaining("/events"),
    expect.objectContaining({
      credentials: "include",
      body: JSON.stringify({
        conversation_id: 9,
        kind: "timeline_tap",
        data: { kind: "activity", no: plan.slots[0].no },
      }),
    }),
  );
});

vi.mock("./PlanMap", () => ({
  default: (props: {
    onSelect: (no: number) => void;
    activeNo: number | null;
    selectedLeg?: { from_no: number; to_no: number } | null;
    onClear: () => void;
  }) => (
    <div
      data-testid="map-props"
      data-active={props.activeNo}
      data-leg={
        props.selectedLeg ? `${props.selectedLeg.from_no}-${props.selectedLeg.to_no}` : ""
      }
    >
      <button onClick={() => props.onSelect(1)}>ピン1</button>
      <button onClick={props.onClear}>地図の空白</button>
    </div>
  ),
}));
vi.mock("../lib/useRouteSearch", () => ({
  clearAutomaticRouteCache: vi.fn(),
  useRouteSearch: () => ({ enabled: false, legs: [] }),
}));
import { PlanPanel } from "./PlanPanel";
it("区間を地図に渡し、ピンでカードを開いて動きを付けずにスクロールし、空白で解除する", async () => {
  setCurrentLang("ja");
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  plan.departure = {
    time: "9:00",
    label: "道の駅おおうち",
    travel_minutes: 42,
    travel_estimated: true,
  };
  const scroll = vi.fn();
  const previous = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = scroll;
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: true })),
  );
  const fetcher = vi.fn().mockResolvedValue({ ok: true });
  vi.stubGlobal("fetch", fetcher);
  render(
    <PlanPanel
      controls={{
        plan,
        busy: false,
        error: null,
        canUndo: false,
        onAction: vi.fn(),
        onUndo: vi.fn(),
      }}
      onClose={vi.fn()}
      conversationId={9}
    />,
  );
  await screen.findByTestId("map-props");
  fireEvent.click(screen.getAllByTestId("timeline-leg")[0]);
  expect(screen.getByTestId("map-props")).toHaveAttribute("data-leg", "0-1");
  fireEvent.click(screen.getByRole("button", { name: "ピン1" }));
  expect(screen.getByTestId("map-props")).toHaveAttribute("data-active", "1");
  expect(screen.getByTestId("map-props")).toHaveAttribute("data-leg", "");
  expect(screen.getAllByTestId("plan-slot-card")[0]).toHaveClass("is-active");
  expect(scroll).toHaveBeenCalledWith({ block: "nearest", behavior: "auto" });
  expect(screen.getByRole("button", { name: "詳しく見る" })).toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledWith(
    expect.stringContaining("/events"),
    expect.objectContaining({
      body: JSON.stringify({
        conversation_id: 9,
        kind: "timeline_tap",
        data: { kind: "pin", no: 1 },
      }),
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "地図の空白" }));
  expect(screen.getByTestId("map-props")).not.toHaveAttribute("data-active", "1");
  expect(screen.queryByRole("button", { name: "詳しく見る" })).toBeNull();
  Element.prototype.scrollIntoView = previous;
});
