import * as React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fixture from "./fixtures/plan_ok.json";
import type { PlanPayload } from "../src/app/lib/plan";

const plan = fixture as unknown as PlanPayload;
const id = plan.slots[2]!.activity_id!;
const manifest = {
  [id]: {
    alt: "景色",
    generated_at: "2026-10-21",
    model: "gpt-image-2 (Codex image_gen)",
    prompt: "Landscape",
  },
};

beforeEach(() => {
  vi.resetModules();
  vi.doMock("react", () => React);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.doUnmock("react");
});

async function setup(lang: "ja" | "en" = "ja", readOnly = false) {
  const { PlanItinerary } = await import("../src/app/components/PlanItinerary");
  const { PlanSummaryCard } = await import("../src/app/components/PlanPanel");
  const { LangProvider } = await import("../src/app/lib/i18n");
  render(
    <LangProvider initial={lang}>
      <PlanItinerary plan={plan} onAction={vi.fn()} readOnly={readOnly} />
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  return import("../src/app/lib/images");
}

it.each(["ja", "en"] as const)(
  "%s: arrival updates cards and summary; read-only sheet has image and caption",
  async (lang) => {
    let deliver!: (value: unknown) => void;
    const fetcher = vi.fn((url: string) =>
      url.includes("/lunch/")
        ? Promise.resolve({ ok: false })
        : new Promise((resolve) => {
            deliver = resolve;
          }),
    );
    vi.stubGlobal("fetch", fetcher);
    const images = await setup(lang, true);
    expect(screen.queryByRole("img", { name: /イメージ|Illustrative/ })).toBeNull();
    await act(async () => {
      deliver({ ok: true, json: async () => manifest });
      await images.loadImageManifest();
    });
    const alt = plan.slots[2]!.title;
    expect(screen.getAllByRole("img", { name: alt })).toHaveLength(2);
    expect(within(screen.getByTestId("plan-summary")).getByRole("img")).toHaveAttribute(
      "src",
      `/images/activities/${id}.jpg`,
    );
    const cards = screen.getAllByTestId("plan-slot-card");
    expect(within(cards[0]!).queryByRole("img")).toBeNull();
    const thumbnail = within(cards[2]!).getByRole("img");
    expect(thumbnail).toHaveAttribute("width", "64");
    expect(thumbnail).toHaveAttribute("height", "48");
    fireEvent.click(within(cards[2]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
    const sheet = screen.getByRole("dialog", { name: plan.slots[2]!.title });
    expect(within(sheet).getByRole("img", { name: alt })).toHaveAttribute("loading", "lazy");
    expect(sheet.querySelector("figcaption")).toBeNull();
    await images.loadImageManifest();
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(fetcher).toHaveBeenCalledWith("/images/activities/manifest.json");
    expect(images.activityImage(null)).toBeNull();
    expect(images.activityImage(undefined)).toBeNull();
  },
);

it.each(["empty", "network", "http", "invalid"])(
  "%s manifest leaves itinerary, summary and sheet usable",
  async (mode) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        if (mode === "network") throw new Error("offline");
        return {
          ok: mode !== "http",
          json: async () => (mode === "invalid" ? null : {}),
        };
      }),
    );
    const images = await setup();
    await act(() => images.loadImageManifest());
    fireEvent.click(within(screen.getAllByTestId("plan-slot-card")[2]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
    expect(screen.getByRole("dialog", { name: plan.slots[2]!.title })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /イメージ|Illustrative/ })).toBeNull();
    expect(screen.queryByText("イメージ（AI 生成）")).toBeNull();
  },
);

it.each(["ja", "en"] as const)("%s: lunch illustrations load on card and sheet", async (lang) => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => ({
      ok: true,
      json: async () =>
        url.includes("/lunch/")
          ? {
              "LUNCH-0001": { alt: "牧場" },
              "LUNCH-bad": { alt: "invalid" },
              "LUNCH-0002": { alt: "failed", ok: false },
            }
          : {},
    })),
  );
  const { PlanItinerary } = await import("../src/app/components/PlanItinerary");
  const { LangProvider } = await import("../src/app/lib/i18n");
  const lunchPlan = structuredClone(plan);
  lunchPlan.slots = [
    {
      ...plan.slots[2]!,
      kind: "lunch",
      title: "Farm",
      lunch: {
        spot_id: "LUNCH-0001",
        name: "Farm",
        food: null,
        hours: null,
        checks: [],
        experience: null,
        position: "between",
        near_label: null,
        packed: false,
        options: [],
      },
    },
  ];
  render(
    <LangProvider initial={lang}>
      <PlanItinerary plan={lunchPlan} onAction={vi.fn()} />
    </LangProvider>,
  );
  const images = await import("../src/app/lib/images");
  await act(() => images.loadLunchImageManifest());
  expect(screen.getByRole("img", { name: "Farm" })).toHaveAttribute("src", "/images/lunch/LUNCH-0001.jpg");
  expect(screen.getByRole("img", { name: "Farm" })).toHaveAttribute("width", "64");
  expect(images.lunchImage("LUNCH-bad")).toBeNull();
  expect(images.lunchImage("LUNCH-0002")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
  const sheet = screen.getByRole("dialog", { name: "Farm" });
  expect(within(sheet).getByRole("img")).toHaveAttribute("src", "/images/lunch/LUNCH-0001.jpg");
  expect(sheet.querySelector("figcaption")).toBeNull();
});
