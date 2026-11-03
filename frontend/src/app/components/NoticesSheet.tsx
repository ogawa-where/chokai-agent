import { t, useLang } from "../lib/i18n";
import { levelLabel, sheetDayChecks, type Notice, type PlanPayload } from "../lib/plan";
import { NoticeItem } from "./ActivitySheet";
import { BottomSheet } from "./BottomSheet";
const circled = (n: number) => (n <= 0 ? "" : ("①②③④⑤⑥⑦⑧⑨"[n - 1] ?? String(n)));
const LevelTag = ({ level }: { level: Notice["level"] }) => (
  <span className={`level-tag level-${level}`}>{levelLabel(level)}</span>
);
function DayChecks({ items }: { items: Notice[] }) {
  if (items.length === 0) return null;
  return (
    <details className="plan-fold-section" data-testid="plan-day-checks" open>
      <summary>{t("plan.day_checks", { n: items.length })}</summary>
      <ul className="flex flex-col gap-1.5 mt-2">
        {items.map((n) => (
          <NoticeItem
            key={n.rule_id}
            notice={n}
            extra={
              n.applies_to && n.applies_to.length > 0 ? (
                <p className="text-muted-foreground mt-0.5" style={{ fontSize: "14px" }}>
                  {t("plan.applies_to")}
                  {n.applies_to.map(circled).join("")}
                </p>
              ) : null
            }
          />
        ))}
      </ul>
    </details>
  );
}

export function NoticesSheet({
  plan,
  onClose,
}: {
  plan: PlanPayload;
  onClose: () => void;
}) {
  const { lang } = useLang();
  return (
    <BottomSheet
      open
      title={
        lang === "ja" ? "当日の注意" : "Day notices"
      }
      onClose={onClose}
    >
      <DayChecks items={sheetDayChecks(plan)} />
    </BottomSheet>
  );
}
