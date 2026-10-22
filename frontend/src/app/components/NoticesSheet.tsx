// シートの白地・ボタン・フォーカスはBottomSheetの共通規則を使う。
import { t, useLang } from "../lib/i18n";
import { levelLabel, type Notice, type Excluded, type PlanPayload } from "../lib/plan";
import { NoticeItem } from "./ActivitySheet";
import { BottomSheet } from "./BottomSheet";
const circled = (n: number) => (n <= 0 ? "" : ("①②③④⑤⑥⑦⑧⑨"[n - 1] ?? String(n)));
const LevelTag = ({ level }: { level: Notice["level"] }) => (
  <span className={`level-tag level-${level}`}>{levelLabel(level)}</span>
);
// 設計書 2026-10-20 計画11：その日全体の注意と除外理由は全文を保つ。
function ExcludedList({ items }: { items: Excluded[] }) {
  if (items.length === 0) return null;
  return (
    <details className="plan-fold-section" data-testid="plan-excluded">
      <summary>{t("plan.excluded", { n: items.length })}</summary>
      <ul className="flex flex-col gap-3 mt-2">
        {items.map((x) => (
          <li key={x.activity_id}>
            <p className="text-foreground" style={{ fontSize: "13px" }}>
              {x.title}
            </p>
            <p
              className="mt-0.5 flex items-start gap-1.5 text-body"
              style={{ fontSize: "12px", lineHeight: 1.6 }}
            >
              <LevelTag level={x.reason.level} />
              <span className="min-w-0 flex-1">{x.reason.text}</span>
            </p>
            {x.alternatives.length > 0 && (
              <ul
                className="mt-1 ml-1 flex flex-col gap-0.5"
                style={{ fontSize: "12px" }}
              >
                {x.alternatives.map((a) => (
                  <li key={a.activity_id} className="text-body">
                    <span className="text-muted-foreground">{t("plan.instead")}</span>
                    {a.title}
                    {a.note && (
                      <span className="text-muted-foreground">
                        {t("paren", { x: a.note })}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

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
                <p className="text-muted-foreground mt-0.5" style={{ fontSize: "11px" }}>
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
        lang === "ja"
          ? "当日の注意・入れなかった体験"
          : "Day notices & excluded activities"
      }
      onClose={onClose}
    >
      <DayChecks items={plan.day_checks} />
      <ExcludedList items={plan.excluded} />
    </BottomSheet>
  );
}
