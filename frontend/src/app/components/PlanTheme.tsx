import { useLang } from "../lib/i18n";
import type { PlanPayload } from "../lib/plan";

export function PlanTheme({ theme }: { theme: PlanPayload["theme"] }) {
  const { t } = useLang();
  if (!theme) return null;
  return <div className="mb-2" data-testid="plan-theme">
    <p className="text-sm text-muted-foreground">{t("plan.theme")}</p>
    <p className="text-body">{theme.text}</p>
  </div>;
}
