import { expect, it } from "vitest";
import { diffProposals } from "../src/app/lib/proposals";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";
const a = fixture as PlanPayload;
it("同じ行程は差分なし、元の配列も変更しない", () => {
  const original = JSON.stringify(a);
  expect(diffProposals(a, structuredClone(a)).summary).toEqual([]);
  expect(JSON.stringify(a)).toBe(original);
});
it("入れ替え・削除・追加・出発帰着を比べる", () => {
  const b = structuredClone(a);
  const activity = b.slots.find((s) => s.activity_id)!;
  activity.activity_id = "other";
  activity.title = "別の体験";
  b.departure = { label: "駅", time: "13:00", travel_minutes: 0, travel_estimated: false };
  expect(diffProposals(a, b).summary.join(" ")).toContain("別の体験");
  expect(diffProposals(a, b).summary.join(" ")).toContain("13:00");
  b.slots = [];
  expect(diffProposals(a, b).summary.join(" ")).toContain("なし");
  expect(diffProposals(b, a).summary.length).toBeGreaterThan(0);
});
it("昼食と帰着、共通する体験を区別する", () => {
  const left = structuredClone(a);
  left.slots.push({ ...left.slots[0]!, no: 99, slot: "lunch", kind: "lunch", activity_id: null, title: "道の駅" });
  const b = structuredClone(left);
  b.slots = left.slots.filter((s) => !s.kind.startsWith("lunch"));
  b.return_leg = { label: "駅", time: "18:00", travel_minutes: 10, travel_estimated: false };
  const diff = diffProposals(left, b);
  expect(diff.rows.find((r) => r.key === "lunch")?.changed).toBe(true);
  expect(diff.rows.find((r) => r.key === "return")?.changed).toBe(true);
  expect(diff.rows.filter((r) => r.key === "morning" || r.key === "afternoon").every((r) => !r.changed)).toBe(true);
});
