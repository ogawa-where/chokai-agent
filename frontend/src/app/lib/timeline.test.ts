import { expect, it } from "vitest";
import { setCurrentLang } from "./i18n";
import { timelineLegs } from "./timeline";
import type { PlanPayload } from "./plan";

const base = (returnMinutes: number, lastPoint: { lat: number; lon: number }) =>
  ({
    departure: { label: "Start", time: "9:00", travel_minutes: 5, travel_estimated: false },
    return_leg: { label: "Start", time: "16:00", travel_minutes: returnMinutes, travel_estimated: false },
    slots: [
      {
        slot: "morning",
        no: 1,
        span: 1,
        start: "9:05",
        end: "11:00",
        kind: "activity",
        title: "Spa",
        travel_minutes: 5,
        point: { ...lastPoint, label: "Spa" },
        pinned: false,
        notices: [],
        access_notes: [],
        links: [],
      },
    ],
    plan_state: {
      conditions: { has_car: { value: true } },
      origin: { lat: 39.2, lon: 139.9, label: "Start" },
      destination: null,
    },
  }) as unknown as PlanPayload;

it.each([
  ["en", "Same place as the previous stop"],
  ["ja", "前の場所と同じ建物・敷地です"],
] as const)("return leg that rounds to 0 min at the same place says so (%s)", (lang, text) => {
  setCurrentLang(lang);
  const legs = timelineLegs(base(0, { lat: 39.2001, lon: 139.9001 }));
  expect(legs.at(-1)?.label).toBe(text);
});

it("return leg under 1 min at another place is at least 1 min", () => {
  setCurrentLang("en");
  expect(timelineLegs(base(0, { lat: 39.25, lon: 139.95 })).at(-1)?.label).toBe("About 1 min by car");
});

it("normal return leg is unchanged", () => {
  setCurrentLang("en");
  expect(timelineLegs(base(25, { lat: 39.25, lon: 139.95 })).at(-1)?.label).toBe("About 25 min by car");
});
