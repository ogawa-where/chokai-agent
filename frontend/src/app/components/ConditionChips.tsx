// 森と湧水：条件チップは白地と6pxの角丸、優先条件も面色で示す。
import { useCallback, useState } from "react";
import { useLang } from "../lib/i18n";
import type { PlanAction, PlanPayload } from "../lib/plan";
import { ConditionSheet, type ConditionKind } from "./ConditionSheet";

// 設計書 2026-10-20 計画11：最新の返答だけに配置し、推定と聞き返しを示す。
export function ConditionChips({
  plan,
  disabled,
  onAction,
}: {
  plan: PlanPayload;
  disabled: boolean;
  onAction: (action: PlanAction) => void;
}) {
  const { t, lang } = useLang();
  const [open, setOpen] = useState<ConditionKind | null>(null);
  const close = useCallback(() => setOpen(null), []);
  const groups: { kind: ConditionKind; icon: string; keys: string[] }[] = [
    { kind: "date", icon: "📅", keys: ["visit_date"] },
    { kind: "time", icon: "🕙", keys: ["start_time", "end_time"] },
    {
      kind: "party",
      icon: "👪",
      keys: ["party_size", "youngest", "has_75plus", "wheelchair", "pets"],
    },
    { kind: "car", icon: "🚗", keys: ["has_car"] },
    { kind: "effort", icon: "💪", keys: ["effort"] },
    { kind: "interest", icon: "♨", keys: ["interest", "interests"] },
  ];
  const priority =
    plan.status === "need_time"
      ? "time"
      : plan.status === "need_date" || plan.status === "day_over"
        ? "date"
        : null;
  groups.sort((a, b) => Number(b.kind === priority) - Number(a.kind === priority));
  return (
    <div data-testid="condition-chips">
      <div
        role="group"
        aria-label={t("conditions.title")}
        className="flex flex-wrap gap-1.5"
      >
        {groups.map((group) => {
          const assumptions = plan.assumptions.filter((a) => group.keys.includes(a.key));
          const estimated = assumptions.some((a) => a.inferred);
          const flags = {
            has_75plus: "conditions.senior",
            wheelchair: "conditions.wheelchair",
            pets: "conditions.pets",
          } as const;
          const flagLabels =
            group.kind === "party"
              ? (Object.keys(flags) as (keyof typeof flags)[])
                  .filter((k) => plan.plan_state.conditions[k]?.value === true)
                  .map((k) => t(flags[k]))
              : [];
          const value = [
            ...assumptions
              .filter((a) => !(a.key in flags))
              .map((a) =>
                lang === "en" && a.key === "party_size" && /^\d+$/.test(a.value_label)
                  ? `${a.value_label} ${a.value_label === "1" ? "person" : "people"}`
                  : shortValue(a.key, a.value_label),
              ),
            ...flagLabels,
          ]
            .filter(Boolean)
            .join(
              group.kind === "time"
                ? lang === "en"
                  ? " – "
                  : "〜"
                : lang === "en"
                  ? ", "
                  : "・",
            );
          return (
            <button
              type="button"
              key={group.kind}
              disabled={disabled}
              data-estimated={estimated}
              aria-label={`${group.icon} ${t(`conditions.${group.kind}`)}${value ? `：${value}` : ""}`}
              onClick={() => setOpen(group.kind)}
              className={`plan-chip min-h-11 border px-3 py-2 text-xs disabled:opacity-50 ${estimated ? "border-dashed" : "border-solid"} ${priority === group.kind ? "border-primary bg-surface-cream-strong text-[var(--primary-active)]" : "border-border bg-card text-foreground"}`}
            >
              {group.icon} {value || t(`conditions.${group.kind}`)}
            </button>
          );
        })}
      </div>
      <p className="mt-2 text-xs text-muted-foreground">{t("conditions.hint")}</p>
      {open && (
        <ConditionSheet
          kind={open}
          plan={plan}
          disabled={disabled}
          onClose={close}
          onAction={onAction}
        />
      )}
    </div>
  );
}

// チップの中では短く（「16:49（日の入り）まで」→「16:49」、「ふつう（山道を3〜5時間）」→「ふつう」）。
// 6つのチップがスマホ幅で5段になり、返答の本文を押し出していた（実機 2026-10-20）。長い説明はシートの中に残す。
function shortValue(key: string, label: string): string {
  if (key === "end_time")
    return label
      .replace(/^until\s+/i, "")
      .replace(/\s*\(sunset\)|（日の入り）/i, "")
      .replace(/まで$/, "");
  if (key === "effort") return label.replace(/\s*\([^)]*\)|（[^）]*）/g, "");
  return label;
}
