// 地図の onSelect と行程の詳細は、スマホ・パソコンで同じ選択を使う。
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { PlanOverlay, PlanPanel } from "./PlanPanel";
import fixture from "../../../test/fixtures/plan_ok.json";
import type { PlanPayload } from "../lib/plan";
import { setCurrentLang } from "../lib/i18n";
import { logEvent } from "../lib/events";

vi.mock("../lib/events", () => ({ logEvent: vi.fn() }));
vi.mock("../lib/useRouteSearch", () => ({ useRouteSearch: () => undefined, clearAutomaticRouteCache: vi.fn() }));
vi.mock("./PlanMap", () => ({
  default: ({ onSelect, activeNo }: { onSelect: (no: number) => void; activeNo: number | null }) => (
    <div data-testid="map" data-active={activeNo}>
      {[0, 1, 2, 100].map((no) => (
        <button key={no} onClick={() => onSelect(no)}>
          pin {no}
        </button>
      ))}
    </div>
  ),
}));

beforeEach(() => {
  vi.clearAllMocks();
  setCurrentLang("ja");
});

it.each([
  ["PC", PlanPanel],
  ["スマホ", PlanOverlay],
] as const)("%s: ピンから詳細を開き、閉じても選択とフォーカスをカードに残す", async (_name, Component) => {
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  const activity = plan.slots.find((s) => s.kind === "activity")!;
  plan.slots = [
    { ...activity, no: 1, title: "ピンの体験" },
    { ...activity, no: 2, kind: "lunch", title: "お昼", lunch: null },
  ];
  render(
    <Component controls={{ plan, busy: false, error: null, onAction: vi.fn() }} onClose={vi.fn()} conversationId={5} />,
  );
  const pin = await screen.findByRole("button", { name: "pin 1" });
  const card = screen.getAllByTestId("plan-slot-card").find((el) => el.dataset.no === "1")!;
  const scroll = vi.fn();
  card.scrollIntoView = scroll;
  fireEvent.click(pin);
  expect(screen.getByRole("dialog", { name: "ピンの体験" })).toBeInTheDocument();
  expect(card).toHaveClass("is-active");
  expect(scroll).toHaveBeenCalled();
  expect(logEvent).toHaveBeenLastCalledWith(5, { kind: "pin", no: 1 });
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "ピンの体験" })).toBeNull();
  expect(screen.getByTestId("map")).toHaveAttribute("data-active", "1");
  expect(card).toHaveClass("is-active");
  expect(within(card).getByRole("button", { expanded: true })).toHaveFocus();

  // 閉じた直後の同じピンでも、カードの「詳しく見る」でも再び開ける。
  fireEvent.click(pin);
  expect(screen.getByRole("dialog", { name: "ピンの体験" })).toBeInTheDocument();
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  fireEvent.click(within(card).getByRole("button", { name: "詳しく見る" }));
  expect(screen.getByRole("dialog", { name: "ピンの体験" })).toBeInTheDocument();
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });

  fireEvent.click(screen.getByRole("button", { name: "pin 2" }));
  expect(screen.queryByRole("dialog", { name: "ピンの体験" })).toBeNull();
  expect(screen.getByTestId("map")).toHaveAttribute("data-active", "2");
  expect(screen.getAllByTestId("plan-slot-card").find((el) => el.dataset.no === "2")).toHaveClass("is-active");
  for (const no of [0, 100]) {
    fireEvent.click(screen.getByRole("button", { name: `pin ${no}` }));
    expect(screen.queryByRole("dialog", { name: "ピンの体験" })).toBeNull();
  }
});

it.each([
  ["PC", PlanPanel],
  ["スマホ", PlanOverlay],
] as const)("%s: お昼のピンから詳細を開く", async (_name, Component) => {
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  const activity = plan.slots.find((s) => s.kind === "activity")!;
  plan.slots = [
    {
      ...activity,
      no: 2,
      kind: "lunch",
      title: "牧場のお昼",
      lunch: {
        spot_id: "LUNCH-0001",
        name: "牧場のお昼",
        food: "郷土食",
        hours: null,
        checks: [],
        experience: "牧場を眺める",
        position: "between",
        near_label: null,
        packed: false,
        options: [],
      },
    },
  ];
  render(<Component controls={{ plan, busy: false, error: null, onAction: vi.fn() }} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "pin 2" }));
  expect(screen.getByRole("dialog", { name: "牧場のお昼" })).toHaveTextContent("郷土食");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "牧場のお昼" })).toBeNull();
  const card = screen.getByTestId("plan-slot-card");
  // 閉じたあとは札の名前の釦（体験と同じ。お昼も名前を押すと地図のピンへ寄る）へ戻る
  expect(within(card).getByRole("button", { expanded: true })).toHaveFocus();
});
