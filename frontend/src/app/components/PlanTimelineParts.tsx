// 行程の時間軸の部品（区間の札・天気の行・出発と帰りの行・追加の提案）。
import { Umbrella } from "lucide-react";
import { keepHyphenated } from "../lib/nowrap";
import { forecastLabel, type PlanAction, type PlanPayload, type WeatherSummary } from "../lib/plan";
import { useLang } from "../lib/i18n";
import type { TimelineLeg } from "../lib/timeline";
import { WeatherIcon } from "./WeatherIcon";

// 体験の間の移動区間の札（押すと地図がその区間へ寄る）。
export function LegButton({
  leg,
  selectedLeg,
  onFocus,
}: {
  leg: TimelineLeg | undefined;
  selectedLeg?: TimelineLeg | null;
  onFocus: (leg: TimelineLeg) => void;
}) {
  const { t } = useLang();
  return (
    leg && (
      <button
        type="button"
        className="timeline-leg"
        style={{ minHeight: 44 }}
        aria-pressed={selectedLeg?.from_no === leg.from_no && selectedLeg?.to_no === leg.to_no}
        data-testid="timeline-leg"
        data-from={leg.from_no}
        data-to={leg.to_no}
        aria-label={t("timeline.leg_aria", {
          from: leg.from,
          to: leg.to,
          travel: leg.label,
        })}
        onClick={() => onFocus(leg)}
      >
        {leg.label}
      </button>
    )
  );
}

// 天気の行。
export function WeatherLine({ weather }: { weather: WeatherSummary }) {
  const { t, lang } = useLang();
  return (
    <p
      className="text-muted-foreground text-sm flex items-center gap-1"
      data-testid="plan-weather"
      role="img"
      aria-label={
        weather.available
          ? [forecastLabel(weather, lang), weather.pop != null ? t("plan.weather_pop", { pop: weather.pop }) : null]
              .filter(Boolean)
              .join(lang === "ja" ? "・" : " · ")
          : t("plan.weather_none")
      }
    >
      {weather.available ? (
        <>
          <WeatherIcon code={weather.weather_code} text={weather.text} size={18} />
          {weather.pop != null && (
            <>
              <Umbrella size={14} aria-hidden />
              <span aria-hidden>{weather.pop}%</span>
            </>
          )}
        </>
      ) : (
        t("plan.weather_none")
      )}
    </p>
  );
}

// 出発の行と帰りの行。
export function TerminalRow({
  kind,
  no,
  point,
}: {
  kind: "departure" | "return";
  no: number;
  point: { time: string; label: string };
}) {
  const { t } = useLang();
  return (
    <div className="timeline-row timeline-terminal" data-testid="timeline-row" data-kind={kind} data-no={no}>
      <time>{point.time}</time>
      <span>{t(kind === "departure" ? "timeline.departure" : "timeline.return")}</span>
      <span>{keepHyphenated(point.label)}</span>
    </div>
  );
}

// 時間の余りに入る体験の提案。
export function AddonOffer({
  offer,
  busy,
  readOnly,
  onAction,
}: {
  offer: NonNullable<PlanPayload["addon_offer"]>;
  busy: boolean;
  readOnly: boolean;
  onAction: (action: PlanAction) => void;
}) {
  const { lang } = useLang();
  return (
    <div className="py-2 text-sm" data-testid="addon-offer">
      <p>{offer.sentence}</p>
      {!readOnly && (
        <button
          type="button"
          className="min-h-[44px] rounded-full border px-4 mt-2"
          disabled={busy}
          onClick={() => onAction(offer.action)}
        >
          {lang === "ja" ? "寄る" : "Add it"}
        </button>
      )}
    </div>
  );
}
