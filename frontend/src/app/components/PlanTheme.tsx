// プランの題の一文と、反映した好みの一行
import { useLang } from "../lib/i18n";
import type { PlanPayload } from "../lib/plan";

export function PlanTheme({ theme }: { theme: PlanPayload["theme"] }) {
  if (!theme?.text?.trim()) return null;
  return (
    <p className="text-sm text-muted-foreground line-clamp-2" data-testid="plan-theme">
      {theme.text}
    </p>
  );
}

export function PlanPreferences({ preferences }: { preferences: PlanPayload["plan_state"]["preferences"] }) {
  const { t, lang } = useLang();
  if (!preferences?.length) return null;
  return (
    <p className="text-sm text-muted-foreground" data-testid="plan-preferences">
      {t("preferences.reflecting")}
      {preferences
        .map((key) => {
          const label = t(`preferences.${key}`);
          return lang === "en" ? label.charAt(0).toLowerCase() + label.slice(1) : label;
        })
        .join(lang === "en" ? ", " : "・")}
    </p>
  );
}
