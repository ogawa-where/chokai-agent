// 条件は項目名と値の丸いチップで示す。
import { useCallback, useState } from "react";
import { useLang } from "../lib/i18n";
import type { PlanAction, PlanPayload } from "../lib/plan";
import { ConditionSheet, type ConditionKind } from "./ConditionSheet";

// 最新の返答に条件と編集の入口を置く。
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
  const groups: { kind: ConditionKind; keys: string[] }[] = [
    { kind: "date", keys: ["visit_date"] },
    { kind: "time", keys: ["start_time", "end_time"] },
    {
      kind: "party",
      keys: ["party_size", "youngest", "has_75plus", "wheelchair", "pets"],
    },
    { kind: "car", keys: ["has_car"] },
    { kind: "effort", keys: ["effort"] },
    { kind: "interest", keys: ["interest", "interests"] },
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
      <p className="conditions-heading">{t("conditions.heading")}</p>
      <div role="group" aria-label={t("conditions.title")} className="condition-pills">
        {groups.map((group) => {
          const assumptions = plan.assumptions.filter((a) => group.keys.includes(a.key));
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
          const label = t(group.kind === "date" ? "conditions.label_date" : group.kind === "time" ? "conditions.label_time" : group.kind === "party" ? "conditions.size" : `conditions.${group.kind}`);
          const remainder = value.startsWith(label) ? value.slice(label.length).trimStart() : "";
          const displayValue = remainder || value;
          return (
            <button
              type="button"
              key={group.kind}
              disabled={disabled}
              data-kind={group.kind}
              aria-label={`${t(`conditions.${group.kind}`)}${value ? `：${value}` : ""}`}
              onClick={() => setOpen(group.kind)}
              className={`condition-pill disabled:opacity-50 ${priority === group.kind ? "font-bold" : ""}`}
            >
              <span className="condition-pill-label">{label}</span>
              {displayValue && <span className="condition-pill-value">{displayValue}</span>}
            </button>
          );
        })}
      </div>
      <p className="conditions-hint">{t("conditions.hint")}</p>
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
