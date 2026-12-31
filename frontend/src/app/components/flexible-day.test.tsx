import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { LangProvider } from "../lib/i18n";
import { freeDuration, groupSlots, type LunchInfo, type PlanPayload, type Slot } from "../lib/plan";
import { PlanItinerary } from "./PlanItinerary";
import { PlanChips, PlanSummaryCard } from "./PlanPanel";
import { ChatScreen } from "./ChatScreen";

import { ToolTrace } from "./ToolTrace";
import fixture from "../../../test/fixtures/plan_ok.json";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
function day(en = false): PlanPayload {
  const base = structuredClone(fixture) as PlanPayload;
  const activity = base.slots.find((s) => s.kind === "activity")!;
  const row = (title: string, start: string, slot: Slot["slot"], no: number): Slot => ({
    ...activity,
    title,
    start,
    slot,
    no,
    end: start,
    span: 1,
    activity_id: `ACT-${no}`,
    notices: [],
    access_notes: [],
    reason: null,
    free_note: null,
    experience: null,
  });
  const lunch: LunchInfo = {
    spot_id: "LUNCH-0001",
    name: "Farm",
    food: en ? "Local food" : "郷土食",
    hours: "11:00–14:00",
    checks: [],
    experience: en ? "Watch the pasture." : "牧場を眺めます。",
    position: "between",
    near_label: null,
    packed: false,
    options: [
      {
        position: "morning",
        label: en ? "Near morning" : "午前の体験の近くで食べる",
        spot_name: null,
        selected: false,
      },
      { position: "between", label: en ? "Between" : "行程の途中で食べる", spot_name: "Farm", selected: true },
      {
        position: "afternoon",
        label: en ? "Near afternoon" : "午後の体験の近くで食べる",
        spot_name: "Ranch",
        selected: false,
      },
    ],
  };
  return {
    ...base,
    date: null,
    area: null,
    notes: [],
    excluded: [],
    day_checks: [],
    weather: { ...base.weather, available: false },
    slots: [
      row("Third", "11:00", "morning", 3),
      row("First", "9:00", "morning", 1),
      row("Second", "10:00", "morning", 2),
      { ...row("Farm", "12:00", "lunch", 5), kind: "lunch", lunch, travel_minutes: 20 },
      { ...row("Fourth", "14:00", "afternoon", 4), travel_minutes: 15, travel_estimated: true },
      { ...row(en ? "Free time" : "自由時間", "15:00", "afternoon", 0), kind: "free", free_minutes: 90 },
    ],
  };
}
function show(plan = day(), onAction = vi.fn(), en = false, busy = false) {
  return {
    ...render(
      <LangProvider initial={en ? "en" : "ja"}>
        <PlanItinerary plan={plan} onAction={onAction} busy={busy} />
      </LangProvider>,
    ),
    onAction,
  };
}
it("orders a flexible day by numeric time, preserving period headings and travel", () => {
  const plan = day();
  show(plan);
  expect(screen.getAllByTestId("plan-slot-card").map((el) => el.textContent)).toEqual([
    expect.stringContaining("First"),
    expect.stringContaining("Second"),
    expect.stringContaining("Third"),
    expect.stringContaining("Farm"),
    expect.stringContaining("Fourth"),
    expect.stringContaining("自由時間（約1時間半）"),
  ]);
  for (const name of ["午前", "昼", "午後"]) expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  expect(screen.getByText("車で約20分")).toBeInTheDocument();
  expect(screen.getByText("車で約15分")).toBeInTheDocument();
  expect(screen.getByText("食事: 郷土食")).toBeInTheDocument();
  expect(screen.getByText("営業: 11:00–14:00")).toBeInTheDocument();
  expect(
    groupSlots(plan.slots)
      .flatMap((g) => g.items)
      .map((s) => s.start),
  ).toEqual(["9:00", "10:00", "11:00", "12:00", "14:00", "15:00"]);
});
it("sends lunch actions by click and keyboard, skipping the selected option", () => {
  const { onAction } = show();
  expect(screen.getByText("お昼の場所を替える")).toBeInTheDocument();
  expect(screen.getByText("今のお昼")).toBeInTheDocument();
  expect(screen.getAllByText("ここに替える")).toHaveLength(2);
  const radios = screen.getAllByRole("radio");
  expect(radios[1]).toHaveAttribute("aria-checked", "true");
  fireEvent.click(radios[1]!);
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(radios[0]!);
  expect(onAction).toHaveBeenLastCalledWith({ kind: "set_condition", key: "lunch_position", value: "morning" });
  fireEvent.keyDown(radios[1]!, { key: "ArrowRight" });
  expect(radios[2]).toHaveFocus();
  expect(onAction).toHaveBeenLastCalledWith({ kind: "set_condition", key: "lunch_position", value: "afternoon" });
  fireEvent.keyDown(radios[0]!, { key: "ArrowLeft" });
  expect(radios[2]).toHaveFocus();
  expect(screen.getByText("場所なし")).toBeInTheDocument();
});
it("hides single-option controls and disables all radios while busy", () => {
  const plan = day();
  plan.slots[3]!.lunch!.options = plan.slots[3]!.lunch!.options.slice(0, 1);
  show(plan);
  expect(screen.queryByRole("radiogroup")).toBeNull();
  cleanup();
  const { onAction } = show(day(), vi.fn(), false, true);
  screen.getAllByRole("radio").forEach((r) => {
    expect(r).toBeDisabled();
    fireEvent.click(r);
    fireEvent.keyDown(r, { key: "ArrowRight" });
  });
  expect(onAction).not.toHaveBeenCalled();
});
it("shows honest placeholder checks and packed lunch without venue details", () => {
  const plan = day();
  const lunch = plan.slots[3]!;
  lunch.kind = "lunch_placeholder";
  lunch.title = "昼食・休憩（地域内で）";
  lunch.lunch!.checks = ["この近くに、体験と結びついたお昼の場所は見つかりませんでした"];
  show(plan);
  expect(screen.getByText(lunch.lunch!.checks[0]!)).toBeInTheDocument();
  expect(screen.getByRole("radiogroup")).toBeInTheDocument();
  cleanup();
  lunch.lunch!.packed = true;
  lunch.title = "行程の途中でお昼";
  show(plan);
  expect(screen.getByText(lunch.title)).toBeInTheDocument();
  expect(screen.queryByRole("radiogroup")).toBeNull();
  expect(screen.queryByText(/食事:/)).toBeNull();
});
it("renders no_plan notes, exclusions and correction chips without an itinerary or open button", () => {
  const plan = {
    ...day(),
    status: "no_plan" as const,
    notes: ["組めませんでした"],
    excluded: (fixture as PlanPayload).excluded,
    chips: [{ id: "other_area", label: "ほかの地域" }],
    date_chips: [{ id: "date:tomorrow", label: "明日", date: "2026-10-27" }],
  };
  show(plan);
  expect(screen.getByText(plan.notes[0]!)).toBeInTheDocument();
  expect(screen.queryByTestId("plan-slots")).toBeNull();
  cleanup();
  render(
    <LangProvider initial="ja">
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
      <PlanChips plan={plan} disabled={false} onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.queryByTestId("plan-summary-open")).toBeNull();
  expect(screen.getByRole("button", { name: "ほかの地域" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "明日" })).toBeInTheDocument();
});
it("restores no_plan in chat with corrections and no plan-open action", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const plan = {
    ...day(),
    status: "no_plan" as const,
    slots: [],
    notes: ["この条件では組めませんでした"],
    excluded: [
      {
        activity_id: "excluded",
        title: "登山",
        reason: { rule_id: "rain", level: "stop" as const, text: "雨のため" },
        alternatives: [],
      },
    ],
  };
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => ({
          conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
          plan,
          snapshot_id: 1,
          messages: [{ id: 1, role: "assistant", content: plan.notes[0]!, meta: { plan: true }, created_at: "" }],
        })}
      />
    </LangProvider>,
  );
  expect(await screen.findByText("登山")).toBeInTheDocument();
  expect(screen.getByText("雨のため")).toBeInTheDocument();
  expect(screen.getByTestId("condition-summary")).toBeInTheDocument();
  expect(screen.queryByText("プランを見る")).toBeNull();
});
it("keeps all new English UI strings free of Japanese", () => {
  const { container } = show(day(true), vi.fn(), true);
  expect(container.textContent).not.toMatch(/[ぁ-ヺ一-龯]/);
  expect(screen.getByText("About 20 min by car")).toBeInTheDocument();
  expect(screen.getByText("Free time (about 1.5 hr)")).toBeInTheDocument();
  expect(freeDuration(60)).toBe("about 1 hr");
  expect(freeDuration(30)).toBe("about 30 min");
});
it("keeps old payloads with order_in_slot 2 and free_note readable", () => {
  const plan = structuredClone(fixture) as PlanPayload;
  const row = plan.slots.find((s) => s.kind === "activity")!;
  row.order_in_slot = 2;
  row.free_note = "自由時間の注記";
  show(plan);
  expect(screen.getByText(row.title)).toBeInTheDocument();
  expect(screen.getByText(row.free_note)).toBeInTheDocument();
});

it("uses order_in_slot for tied times and hides zero or missing travel", () => {
  const plan = day();
  plan.slots = plan.slots
    .slice(0, 3)
    .map((s, i) => ({ ...s, start: "9:00", order_in_slot: 3 - i, travel_minutes: i === 0 ? 0 : null }));
  expect(groupSlots(plan.slots)[0]!.items.map((s) => s.order_in_slot)).toEqual([1, 2, 3]);
  show(plan);
  expect(screen.queryByText(/車で約0分/)).toBeNull();
  expect(freeDuration(60)).toBe("約1時間");
  expect(freeDuration(30)).toBe("約30分");
});
it("shows English placeholder checks and no_plan trace without Japanese", () => {
  const plan = day(true);
  const row = plan.slots[3]!;
  row.kind = "lunch_placeholder";
  row.title = "Lunch break";
  row.lunch!.hours = null;
  row.lunch!.checks = ["No experience-related lunch spot was found nearby.", "Please check opening hours."];
  const { container } = show(plan, vi.fn(), true);
  expect(screen.getByText(row.lunch!.checks[0]!)).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/[ぁ-ヺ一-龯]/);
  cleanup();
  const trace = render(
    <LangProvider initial="en">
      <ToolTrace
        collapsed
        entries={[{ id: "plan", tool: "plan_day", label: "", status: "done", planStatus: "no_plan" }]}
      />
    </LangProvider>,
  );
  expect(trace.container.textContent).toContain("Couldn't build a plan under these conditions");
  expect(trace.container.textContent).not.toMatch(/[ぁ-ヺ一-龯]/);
});
it("replaces numbered route lists with timeline bands", () => {
  show(day(true));
  expect(screen.getAllByTestId("timeline-leg").length).toBeGreaterThan(0);
  expect(screen.queryByTestId("route-notes")).toBeNull();
});

it.each([false, true])("shows one real add-on and sends its action (English %s)", (en) => {
  const plan = day(en);
  const action = { kind: "set_condition" as const, key: "addon", value: "ACT-0106" };
  plan.addon_offer = {
    activity_id: "ACT-0106",
    sentence: en ? "Would you like to stop at the waterfall?" : "帰り道の滝に寄りますか？",
    action,
    spare_minutes: 120,
  };
  const { onAction } = show(plan, vi.fn(), en);
  const button = screen.getByRole("button", { name: en ? "Add it" : "寄る" });
  expect(button.className).toContain("min-h-[44px]");
  expect(screen.getAllByText(plan.addon_offer.sentence)).toHaveLength(1);
  fireEvent.click(button);
  expect(onAction).toHaveBeenCalledExactlyOnceWith(action);
});

it("shows the add-on in the chat summary and disables the tap while busy", () => {
  const plan = day();
  const action = { kind: "set_condition" as const, key: "addon", value: "ACT-0106" };
  plan.addon_offer = { activity_id: "ACT-0106", sentence: "帰り道の滝に寄りますか？", action, spare_minutes: 120 };
  const onAction = vi.fn();
  render(
    <LangProvider initial="ja">
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} onAction={onAction} busy />
    </LangProvider>,
  );
  expect(screen.queryByText(plan.addon_offer.sentence)).toBeNull();
  expect(screen.queryByRole("button", { name: "寄る" })).toBeNull();
});

it("renders the stock free-time title in the screen language even when the plan was built in the other language", () => {
  const plan = day(false);
  show(plan, vi.fn(), true);
  expect(screen.getByText("Free time (about 1.5 hr)")).toBeInTheDocument();
});

it.each([false, true])("summarizes experiences in order, caps at five and omits generic lunch (%s)", (en) => {
  const plan = day(en);
  const first = plan.slots.find((s) => s.title === "First")!;
  first.experience = en ? "Walk by the spring. Notice the water." : "湧き水のほとりを歩く。水の色に気づく。";
  render(
    <LangProvider initial={en ? "en" : "ja"}>
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  const summary = screen.getByTestId("plan-summary");
  expect([...summary.querySelectorAll("li")].map((li) => li.textContent?.split(" — ")[0])).toEqual([
    "First",
    "Second",
    "Third",
    "Farm",
    "Fourth",
  ]);
  expect(summary).not.toHaveTextContent(en ? "Notice the water." : "水の色に気づく。");
  expect(summary).not.toHaveTextContent(en ? "Free time" : "自由時間");
  cleanup();
  plan.slots.find((s) => s.kind === "lunch")!.lunch!.packed = true;
  plan.slots.push(
    ...Array.from({ length: 5 }, (_, i) => ({
      ...first,
      title: `Extra ${i}`,
      no: 10 + i,
      start: "16:00",
      slot: "afternoon" as const,
    })),
  );
  render(
    <LangProvider initial={en ? "en" : "ja"}>
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.getByTestId("plan-summary").querySelectorAll("li")).toHaveLength(5);
  expect(screen.getByTestId("plan-summary")).not.toHaveTextContent("Farm");
});

it("opens a lunch sheet with venue details and official links", () => {
  const plan = day();
  plan.slots[3]!.lunch = {
    ...plan.slots[3]!.lunch!,
    kind_label: "牧場",
    closed: "水曜休み",
    links: [{ label: "公式サイト", url: "https://example.com/lunch" }],
  };
  show(plan);
  fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
  const dialog = screen.getByRole("dialog", { name: "Farm" });
  expect(dialog).toHaveTextContent("牧場");
  expect(dialog).toHaveTextContent("水曜休み");
  expect(dialog).toHaveTextContent("楽しめること");
  expect(screen.getByRole("link", { name: /公式サイト/ })).toHaveAttribute("href", "https://example.com/lunch");
});
it("hides lunch controls in read-only plans while retaining details", () => {
  render(
    <LangProvider initial="ja">
      <PlanItinerary plan={day()} onAction={vi.fn()} readOnly />
    </LangProvider>,
  );
  expect(screen.queryByRole("radiogroup")).toBeNull();
  expect(screen.getByText("今のお昼")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "詳しく見る" })).toBeInTheDocument();
});

it.each([false, true])("shows cloudy forecast independently of fair itinerary mode (English=%s)", (en) => {
  const plan = day(en);
  plan.mode = "fair";
  plan.weather = { ...plan.weather, available: true, text: "くもり", pop: 30 };
  show(plan, vi.fn(), en);
  expect(screen.getByTestId("plan-weather")).toHaveAttribute(
    "aria-label",
    en ? "Cloudy skies · 30%" : "くもり・降水確率30%",
  );
  expect(screen.getByTestId("plan-weather")).toHaveTextContent("30%");
  expect(screen.getByTestId("plan-weather").querySelector(".lucide-cloud")).not.toBeNull();
  expect(screen.getByTestId("plan-weather")).not.toHaveTextContent(en ? "Fair" : "晴れ");
});
it.each([false, true])("shows one honest no-forecast assumption (English=%s)", (en) => {
  show(day(en), vi.fn(), en);
  expect(screen.getByTestId("plan-weather")).toHaveTextContent(
    en ? "No forecast yet (planned assuming fair weather)" : "予報はまだ出ていません（晴れの前提で組んでいます）",
  );
  expect(screen.getByTestId("plan-weather")).not.toHaveTextContent(en ? "Fair forecast" : "晴れの予報");
});

it.each([false, true])("shows no_plan reasons and recovery chips (%s)", async (en) => {
  const plan = day(en);
  plan.status = "no_plan";
  plan.slots = [];
  plan.notes = [en ? "Closed for winter." : "冬期閉鎖です。"];
  plan.reply_message = en ? "No experiences fit. Try another area." : "組めませんでした。ほかの地域なら組めます。";
  plan.chips = [{ id: "recover", label: en ? "Change area" : "地域を変える" }] as PlanPayload["chips"];
  render(
    <LangProvider initial={en ? "en" : "ja"}>
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => ({
          conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
          plan,
          snapshot_id: 1,
          messages: [{ id: 1, role: "assistant", content: plan.reply_message!, meta: { plan: true }, created_at: "" }],
        })}
      />
    </LangProvider>,
  );
  expect(await screen.findByText(plan.reply_message)).toBeInTheDocument();
  expect(screen.getByTestId("no-plan-details")).toHaveTextContent(plan.notes[0]!);
  expect(screen.getByRole("button", { name: en ? "Change area" : "地域を変える" })).toBeInTheDocument();
});
