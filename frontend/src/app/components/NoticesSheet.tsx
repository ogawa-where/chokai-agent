// 「当日の注意」の一覧シート
import { t, useLang } from "../lib/i18n";
import { sheetDayChecks, type Notice, type PlanPayload } from "../lib/plan";
import { NoticeItem } from "./ActivitySheet";
import { BottomSheet } from "./BottomSheet";
const circled = (n: number) => (n <= 0 ? "" : ("①②③④⑤⑥⑦⑧⑨"[n - 1] ?? String(n)));
function DayChecks({ items }: { items: Notice[] }) {
  if (items.length === 0) return null;
  return (
    // シートの見出しが「当日の注意」なので、中で畳む段は作らない
    <div data-testid="plan-day-checks">
      <ul className="flex flex-col gap-1.5">
        {items.map((n) => (
          <NoticeItem
            key={n.rule_id}
            notice={n}
            extra={
              n.applies_to && n.applies_to.length > 0 ? (
                <p className="text-muted-foreground mt-0.5" style={{ fontSize: "0.875rem" }}>
                  {t("plan.applies_to")}
                  {n.applies_to.map(circled).join("")}
                </p>
              ) : null
            }
          />
        ))}
      </ul>
    </div>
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
