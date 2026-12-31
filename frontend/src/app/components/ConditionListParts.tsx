import { ChevronRight } from "lucide-react";
import { useLang } from "../lib/i18n";
import type { PlanPayload } from "../lib/plan";
import type { RouteSearch } from "../lib/useRouteSearch";
import type { ConditionKind } from "./ConditionForm";
import type { Item } from "./ConditionList";

// 条件の一覧の 1 行（項目名・いまの値・押すと選び方へ）。
export function ConditionRow({
  kind,
  pending,
  value,
  disabled,
  onPress,
}: {
  kind: ConditionKind;
  pending: Item[];
  value: string;
  disabled: boolean;
  onPress: () => void;
}): JSX.Element {
  const { t } = useLang();
  const label = t(`conditions.row_${kind}`);
  // 値の頭が項目名と同じなら省く（「車」の行に「車あり」→「あり」）。読み上げは元の値。ただし出発・到着の英語は「Start & finish: …」が二重になるので省く
  const rest = value.startsWith(label) ? value.slice(label.length).replace(/^[\s:：]+/, "") : "";
  const shown = rest || value || (kind === "origin" ? t("conditions.not_selected") : "—");
  return (
    <li>
      <button
        type="button"
        className="condition-row"
        data-kind={kind}
        disabled={disabled}
        aria-label={`${label}：${(kind === "origin" && rest) || value || shown}${pending.length ? t("conditions.pending_suffix") : ""}`}
        onClick={onPress}
      >
        <span className="condition-row-label">{label}</span>
        <span className={`condition-row-value${pending.length ? " condition-row-pending" : ""}`}>{shown}</span>
        <ChevronRight size={18} aria-hidden="true" className="condition-row-icon" />
      </button>
    </li>
  );
}

// 条件の一覧の「好み」の行（見るだけ）。
export function ConditionPreferencesRow({
  preferences,
}: {
  preferences: NonNullable<PlanPayload["plan_state"]["preferences"]>;
}): JSX.Element {
  const { t } = useLang();
  return (
    <li className="condition-row condition-row-static" data-testid="condition-preferences">
      <span className="condition-row-label">{t("preferences.heading")}</span>
      <span className="flex flex-wrap gap-2">
        {preferences.map((key) => (
          <span key={key} className="rounded-full bg-secondary px-3 py-1 text-sm text-secondary-foreground">
            {t(`preferences.${key}`)}
          </span>
        ))}
      </span>
    </li>
  );
}

// 条件の一覧の移動手段（車・徒歩）の行。
export function ConditionModeRow({ route }: { route: RouteSearch }): JSX.Element {
  const { t } = useLang();
  return (
    <li className="condition-row condition-row-static">
      <span className="condition-row-label" id="condition-mode-label">
        {t("conditions.row_mode")}
      </span>
      <span className="route-segments" role="radiogroup" aria-labelledby="condition-mode-label">
        {(["driving", "foot"] as const).map((mode) => (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={route.profile === mode}
            tabIndex={route.profile === mode ? 0 : -1}
            onClick={() => route.setProfile(mode)}
            onKeyDown={(event) => {
              if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
              event.preventDefault();
              const next =
                event.key === "Home"
                  ? "driving"
                  : event.key === "End"
                    ? "foot"
                    : mode === "driving"
                      ? "foot"
                      : "driving";
              route.setProfile(next);
              const radios = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]');
              radios?.[next === "driving" ? 0 : 1]?.focus();
            }}
          >
            {t(mode === "foot" ? "route.mode_walk" : "route.mode_car")}
          </button>
        ))}
      </span>
    </li>
  );
}
