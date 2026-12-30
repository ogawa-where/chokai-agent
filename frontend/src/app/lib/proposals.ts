// 2つの案の違いを、枠ごとの行にまとめる
import { groupSlots, slotLabel, type PlanPayload, type Slot } from "./plan";
import { t } from "./i18n";

export interface ProposalDiffRow {
  key: string;
  label: string;
  a: string;
  b: string;
  changed: boolean;
}
export interface ProposalDiff {
  rows: ProposalDiffRow[];
  summary: string[];
}
export function proposalItems(plan: PlanPayload, key: string): Slot[] {
  return groupSlots(plan.slots)
    .flatMap((g) => g.items)
    .filter((s) => s.kind !== "free" && (s.kind.startsWith("lunch") ? "lunch" : s.slot) === key);
}
const identity = (s: Slot) => s.activity_id ?? s.lunch?.spot_id ?? s.title;
export function diffProposals(a: PlanPayload, b: PlanPayload): ProposalDiff {
  const keys = [
    ...new Set(
      [...groupSlots(a.slots), ...groupSlots(b.slots)]
        .flatMap((g) => g.items)
        .filter((s) => s.kind !== "free")
        .map((s) => (s.kind.startsWith("lunch") ? "lunch" : s.slot)),
    ),
  ];
  const rows: ProposalDiffRow[] = keys.map((key) => {
    const left = proposalItems(a, key),
      right = proposalItems(b, key);
    return {
      key,
      label: key === "lunch" ? slotLabel("lunch") : slotLabel(key),
      a: left.map((s) => s.title).join(" / "),
      b: right.map((s) => s.title).join(" / "),
      changed: JSON.stringify(left.map(identity)) !== JSON.stringify(right.map(identity)),
    };
  });
  for (const [key, left, right] of [
    ["departure", a.departure?.time, b.departure?.time],
    ["return", a.return_leg?.time, b.return_leg?.time],
  ] as const) {
    rows.push({
      key,
      label: t(key === "departure" ? "compare.departure" : "compare.return"),
      a: left ?? "",
      b: right ?? "",
      changed: left !== right,
    });
  }
  return {
    rows,
    summary: rows
      .filter((r) => r.changed)
      .map((r) => `${r.label}：${r.a || t("compare.none")} → ${r.b || t("compare.none")}`),
  };
}
