import type { PlanPayload } from "../lib/plan";

export function PlanTheme({ theme }: { theme: PlanPayload["theme"] }) {
  if (!theme?.text?.trim()) return null;
  return <p className="text-sm text-muted-foreground truncate" data-testid="plan-theme">{theme.text}</p>;
}
