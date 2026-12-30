import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { deviceHere, originHereAction } from "../src/app/lib/geo";
import { PlanItinerary } from "../src/app/components/PlanItinerary";
import { PlanSummaryCard } from "../src/app/components/PlanPanel";
import { ConditionForm } from "../src/app/components/ConditionForm";
import { ConditionSummary } from "../src/app/components/ConditionList";
import { conditionRow, openConditionList } from "./helpers/conditions";
import { LangProvider } from "../src/app/lib/i18n";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";
const origin = {
  kind: "here" as const,
  ref: null,
  label: "現在地",
  lat: 39.12,
  lon: 140.12,
  status: "confirmed" as const,
  return_trip: true,
};
const plan: PlanPayload = {
  ...(fixture as unknown as PlanPayload),
  departure: { label: "Start", time: "09:00", travel_minutes: 25, travel_estimated: false },
  return_leg: { label: "Start", time: "16:40", travel_minutes: 35, travel_estimated: true },
  travel_note: "Travel caveat",
  plan_state: { ...(fixture.plan_state as unknown as PlanPayload["plan_state"]), origin },
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});
it("rounds an explicit location and sends the condition", async () => {
  const getCurrentPosition = vi.fn(
    (success: PositionCallback, _error: PositionErrorCallback, _options: PositionOptions) =>
      success({ coords: { latitude: 39.126, longitude: 140.124 } } as GeolocationPosition),
  );
  vi.stubGlobal("navigator", { geolocation: { getCurrentPosition } });
  expect(await originHereAction()).toEqual({ kind: "set_condition", key: "origin", value: "here:39.13,140.12" });
  expect(getCurrentPosition.mock.calls[0]![2]).toEqual({
    timeout: 10000,
    maximumAge: 300000,
    enableHighAccuracy: false,
  });
});
it("falls back on errors and unsupported devices", async () => {
  vi.stubGlobal("navigator", { geolocation: { getCurrentPosition: (_: unknown, error: () => void) => error() } });
  expect(await originHereAction()).toEqual({ kind: "chip", chip_id: "origin:here_unavailable" });
  vi.stubGlobal("navigator", {});
  expect(await originHereAction()).toEqual({ kind: "chip", chip_id: "origin:here_unavailable" });
});
it("does not look up location without existing permission", async () => {
  const getCurrentPosition = vi.fn();
  vi.stubGlobal("navigator", {
    permissions: { query: vi.fn().mockResolvedValue({ state: "prompt" }) },
    geolocation: { getCurrentPosition },
  });
  expect(await deviceHere()).toEqual({});
  expect(getCurrentPosition).not.toHaveBeenCalled();
});
it("bounds even a stalled permissions query to three seconds", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("navigator", { permissions: { query: () => new Promise(() => {}) } });
  const result = deviceHere();
  await vi.advanceTimersByTimeAsync(3000);
  expect(await result).toEqual({});
});
it.each(["ja", "en"] as const)("%s departure, return and one detail-only caveat", (lang) => {
  const { container } = render(
    <LangProvider initial={lang}>
      <PlanItinerary plan={plan} onAction={vi.fn()} />
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.getByTestId("plan-summary")).toHaveTextContent(
    lang === "ja" ? "09:00 Start発 → 16:40 帰着" : "09:00 Depart Start → 16:40 Return",
  );
  const rows = screen.getAllByTestId("timeline-row");
  expect(rows[0]).toHaveTextContent("09:00");
  expect(rows.at(-1)).toHaveTextContent("16:40");
  expect(screen.queryByText("Travel caveat")).toBeNull();
  expect(screen.getByTestId("plan-summary")).not.toHaveTextContent("Travel caveat");
  expect(container.textContent).not.toMatch(/含めていません|含んでいません|渋滞・規制は含みません/);
  expect(screen.queryByTestId("plan-map-caption")).toBeNull();
});
it("shows the origin row and batches the return toggle with station selection", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response(
          JSON.stringify([
            { id: "ORG-test", label: "道の駅おおうち「はーとぽーと」", lat: 39, lon: 140, kind: "michinoeki" },
          ]),
        ),
      ),
  );
  const action = vi.fn();
  render(
    <LangProvider initial="ja">
      <ConditionSummary plan={plan} disabled={false} onAction={action} />
    </LangProvider>,
  );
  expect(screen.getByTestId("condition-summary")).toHaveTextContent(/^現在地発・/);
  openConditionList();
  expect(conditionRow("origin")).toHaveAttribute("aria-label", "出発・到着：現在地発着");
  cleanup();
  render(
    <LangProvider initial="ja">
      <ConditionForm kind="origin" plan={plan} disabled={false} onAction={action} />
    </LangProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "道の駅おおうち" }));
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  await waitFor(() =>
    expect(action).toHaveBeenCalledWith({
      kind: "set_conditions",
      items: [
        { key: "origin", value: "ORG-test" },
        { key: "return_trip", value: false },
      ],
    }),
  );
});

it("sends a cached, rounded device hint on both plan and chat requests", async () => {
  const { postPlan } = await import("../src/app/lib/plan");
  const { sendChatStream } = await import("../src/app/lib/chat-stream");
  const getCurrentPosition = vi.fn((success: PositionCallback) =>
    success({ coords: { latitude: 39.126, longitude: 140.124 } } as GeolocationPosition),
  );
  vi.stubGlobal("navigator", {
    permissions: { query: vi.fn().mockResolvedValue({ state: "granted" }) },
    geolocation: { getCurrentPosition },
  });
  await originHereAction();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ plan, conversation_id: 12, snapshot_id: 1 })))
    .mockResolvedValueOnce(
      new Response(
        'event: done\ndata: {"finish_reason":"stop","citations":[],"tool_calls":0,"context_chars_used":0}\n\n',
        { headers: { "content-type": "text/event-stream" } },
      ),
    );
  vi.stubGlobal("fetch", fetch);
  await postPlan(12, null);
  await sendChatStream("Hello", 12);
  for (const call of fetch.mock.calls) expect(JSON.parse(call[1].body).here).toEqual({ lat: 39.13, lon: 140.12 });
  expect(getCurrentPosition).toHaveBeenCalledTimes(1);
});

it("automatically routes from the saved origin", async () => {
  const { renderHook } = await import("@testing-library/react");
  const { useRouteSearch } = await import("../src/app/lib/useRouteSearch");
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ legs: [], origin, error: null })));
  vi.stubGlobal("fetch", fetch);
  const { result } = renderHook(() => useRouteSearch(12, 81, undefined, true, origin));
  await waitFor(() => expect(result.current.busy).toBe(false));
  expect(JSON.parse(fetch.mock.calls[0]![1].body)).toMatchObject({
    origin: null,
    origin_mode: "here",
    trigger: "auto",
  });
  expect(result.current.origin).toMatchObject({ lat: 39.12, lon: 140.12 });
});

it.each(["ja", "en"] as const)(
  "%s keeps five stay chips in a wrapping row and sends the chosen label",
  async (lang) => {
    const { QuestionCard } = await import("../src/app/components/QuestionCard");
    const labels =
      lang === "ja"
        ? [
            "一日（9時〜日の入り）",
            "10時から（日の入りまで）",
            "午前だけ（9時〜13時）",
            "午後だけ（13時〜日の入り）",
            "時間で決める",
          ]
        : [
            "All day (9 am to sunset)",
            "From 10 am (to sunset)",
            "Morning only (9 am to 1 pm)",
            "Afternoon only (1 pm to sunset)",
            "Choose times",
          ];
    const ids = ["full", "from600", "am", "pm", "custom"];
    const onAction = vi.fn();
    render(
      <LangProvider initial={lang}>
        <div style={{ width: 390 }}>
          <QuestionCard
            disabled={false}
            onAction={onAction}
            question={{
              key: "stay",
              text: "Stay?",
              free_text: true,
              options: labels.map((label, i) => ({
                label,
                answer: label,
                action: { kind: "chip", chip_id: `stay:${ids[i]}` },
              })),
            }}
          />
        </div>
      </LangProvider>,
    );
    expect(screen.getAllByRole("button")).toHaveLength(6);
    expect(screen.getByRole("button", { name: labels[1] }).parentElement).toHaveClass("flex", "flex-wrap");
    fireEvent.click(screen.getByRole("button", { name: labels[1] }));
    expect(onAction).toHaveBeenCalledWith({ kind: "chip", chip_id: "stay:from600" }, labels[1]);
  },
);
