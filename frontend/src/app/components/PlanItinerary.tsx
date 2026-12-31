// 行程の文字はゴシックで揃え、時刻の桁を揃える。
import { keepHyphenated } from "../lib/nowrap";
import { useImageManifest } from "../lib/images";
import { Fragment, useState } from "react";
import { useLang } from "../lib/i18n";
import {
  forecastLabel,
  hasLunchDetail,
  dateLabel,
  sheetDayChecks,
  groupSlots,
  type PlanAction,
  type PlanPayload,
} from "../lib/plan";
import { logEvent } from "../lib/events";
import { timelineLegs, type TimelineLeg } from "../lib/timeline";
import { Umbrella } from "lucide-react";
import { TimelineSlotRow } from "./TimelineSlotRow";
import { LunchSheet } from "./LunchSheet";
import { ActivitySheet } from "./ActivitySheet";
import { PlanTheme, PlanPreferences } from "./PlanTheme";
import { WeatherIcon } from "./WeatherIcon";
import { NoticesSheet } from "./NoticesSheet";

// 行程には短い理由と注意の印だけ残し、全文はシートで読む。
export function PlanItinerary({
  plan,
  onAction,
  busy = false,
  readOnly = false,
  activeNo,
  detailNo,
  onDetailChange,
  registerCard,
  onFocusCard,
  showHeading = true,
  onFocusLeg,
  selectedLeg,
  conversationId,
}: {
  plan: PlanPayload;
  onAction: (action: PlanAction) => void;
  busy?: boolean;
  readOnly?: boolean;
  showHeading?: boolean;
  activeNo?: number | null;
  detailNo?: number | null;
  onDetailChange?: (no: number | null) => void;
  registerCard?: (no: number, el: HTMLElement | null) => void;
  onFocusCard?: (no: number | null) => void;
  selectedLeg?: TimelineLeg | null;
  onFocusLeg?: (leg: TimelineLeg) => void;
  conversationId?: number | null;
}) {
  const { t, lang } = useLang();
  useImageManifest();
  const [localDetailNo, setLocalDetailNo] = useState<number | null>(null);
  const selected = detailNo === undefined ? localDetailNo : detailNo;
  const setSelected = (no: number | null) => {
    setLocalDetailNo(no);
    onDetailChange?.(no);
  };
  const [localNo, setLocalNo] = useState<number | null>(null);
  const openNo = activeNo === undefined ? localNo : activeNo;
  // 札を開閉し、地図のピンを寄せ、操作を記録する。
  const toggleCard = (no: number) => {
    const next = openNo === no ? null : no;
    setLocalNo(next);
    onFocusCard?.(next);
    logEvent(conversationId, { kind: "activity", no });
  };
  const legs = timelineLegs(plan);
  const periods = groupSlots(plan.slots).flatMap((group) => {
    const daytime = group.items.filter((slot) => Number(slot.start.split(":")[0]) < 16);
    const evening = group.items.filter((slot) => Number(slot.start.split(":")[0]) >= 16);
    return [
      ...(daytime.length ? [{ ...group, items: daytime }] : []),
      ...(evening.length ? [{ ...group, heading: t("timeline.evening"), items: evening }] : []),
    ];
  });
  const legButton = (leg: TimelineLeg | undefined) =>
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
        onClick={() => {
          onFocusLeg?.(leg);
          logEvent(conversationId, {
            kind: "leg",
            from_no: leg.from_no,
            to_no: leg.to_no,
          });
        }}
      >
        {leg.label}
      </button>
    );
  const [noticesOpen, setNoticesOpen] = useState(false);
  const slot =
    selected === null
      ? undefined
      : plan.slots.find((s) => s.no === selected && ((s.kind === "activity" && s.activity_id) || hasLunchDetail(s)));
  // 赤にするのは当日の注意の中止だけ。
  // 入れなかった体験は画面に出さない（利用者は候補の全体を知らないので一覧は要らない）。
  // データ（plan.excluded）は残し、「レンタサイクルも入れたい」と聞かれたときに理由を答えるのに使う。
  const stop = plan.day_checks.some((n) => n.level === "stop");
  const dayChecks = sheetDayChecks(plan);
  const count = dayChecks.length;
  if (plan.status === "no_plan") return <NoPlanDetails plan={plan} />;
  return (
    <>
      <div className="flex flex-col gap-2">
        <PlanTheme theme={plan.theme} />
        <PlanPreferences preferences={plan.plan_state.preferences} />
        {showHeading && (
          <h3 className="itinerary-title font-bold font-sans">
            {dateLabel(plan) ?? t("plan.title")} {plan.area?.name}
          </h3>
        )}
      </div>
      <section aria-label={t("plan.itinerary")} data-testid="plan-slots" className="itinerary-timeline flex flex-col">
        <p
          className="text-muted-foreground text-sm flex items-center gap-1"
          data-testid="plan-weather"
          role="img"
          aria-label={
            plan.weather.available
              ? [
                  forecastLabel(plan.weather, lang),
                  plan.weather.pop != null ? t("plan.weather_pop", { pop: plan.weather.pop }) : null,
                ]
                  .filter(Boolean)
                  .join(lang === "ja" ? "・" : " · ")
              : t("plan.weather_none")
          }
        >
          {plan.weather.available ? (
            <>
              <WeatherIcon code={plan.weather.weather_code} text={plan.weather.text} size={18} />
              {plan.weather.pop != null && (
                <>
                  <Umbrella size={14} aria-hidden />
                  <span aria-hidden>{plan.weather.pop}%</span>
                </>
              )}
            </>
          ) : (
            t("plan.weather_none")
          )}
        </p>
        <div data-testid="plan-timeline">
          {plan.departure && (
            <div
              className="timeline-row timeline-terminal"
              data-testid="timeline-row"
              data-kind="departure"
              data-no={0}
            >
              <time>{plan.departure.time}</time>
              <span>{t("timeline.departure")}</span>
              <span>{keepHyphenated(plan.departure.label)}</span>
            </div>
          )}
          {periods.map((g) => (
            <div key={`${g.slot}-${g.items[0]!.start}`}>
              <h3 className="slot-heading timeline-heading">{g.heading}</h3>
              <div className="flex flex-col">
                {g.items.map((s) => (
                  <Fragment key={`${s.start}-${s.kind}-${s.no}`}>
                    {legButton(legs.find((l) => l.to_no === s.no))}
                    <TimelineSlotRow
                      s={s}
                      openNo={openNo}
                      busy={busy}
                      readOnly={readOnly}
                      onAction={onAction}
                      registerCard={registerCard}
                      onToggle={toggleCard}
                      onOpenDetails={setSelected}
                    />
                  </Fragment>
                ))}
              </div>
            </div>
          ))}
          {plan.slots.length === 0 && <p className="text-muted-foreground text-sm">{t("plan.nothing")}</p>}
          {legButton(legs.find((l) => l.to_no === 100))}
          {plan.return_leg && (
            <div className="timeline-row timeline-terminal" data-testid="timeline-row" data-kind="return" data-no={100}>
              <time>{plan.return_leg.time}</time>
              <span>{t("timeline.return")}</span>
              <span>{keepHyphenated(plan.return_leg.label)}</span>
            </div>
          )}
        </div>
        {plan.addon_offer && (
          <div className="py-2 text-sm" data-testid="addon-offer">
            <p>{plan.addon_offer.sentence}</p>
            {!readOnly && (
              <button
                type="button"
                className="min-h-[44px] rounded-full border px-4 mt-2"
                disabled={busy}
                onClick={() => onAction(plan.addon_offer!.action)}
              >
                {lang === "ja" ? "寄る" : "Add it"}
              </button>
            )}
          </div>
        )}
      </section>
      <PlanNotes notes={plan.notes} />
      {count > 0 && (
        <button
          type="button"
          className={`min-h-[44px] text-left text-sm rounded-[16px] p-2 ${stop ? "notice notice-stop" : "text-body bg-surface-soft"}`}
          data-testid="plan-notices-line"
          data-level={stop ? "stop" : undefined}
          onClick={() => setNoticesOpen(true)}
        >
          {lang === "ja" ? `当日の注意 ${dayChecks.length} 件` : `Day notices: ${dayChecks.length}`}
        </button>
      )}

      {slot && hasLunchDetail(slot) && <LunchSheet slot={slot} onClose={() => setSelected(null)} />}
      {slot && slot.kind === "activity" && (
        <ActivitySheet
          key={slot.activity_id}
          slot={slot}
          busy={busy}
          readOnly={readOnly}
          onAction={onAction}
          onClose={() => setSelected(null)}
        />
      )}
      {noticesOpen && <NoticesSheet plan={plan} onClose={() => setNoticesOpen(false)} />}
    </>
  );
}

// 冬の通行止めなど、プラン固有の安全情報は詳しい行程にも残す。
function PlanNotes({ notes }: { notes: string[] }) {
  const rest = notes;
  if (rest.length === 0) return null;
  return (
    <ul className="flex flex-col gap-0.5 text-sm text-muted-foreground" data-testid="plan-notes">
      {rest.map((n) => (
        <li key={n}>※ {n}</li>
      ))}
    </ul>
  );
}

export function NoPlanDetails({ plan }: { plan: PlanPayload }) {
  const { t } = useLang();
  return (
    <div data-testid="no-plan-details">
      {plan.notes.map((note, i) => (
        <p key={i} className="text-body">
          {note}
        </p>
      ))}
      {plan.excluded.length > 0 && (
        <section aria-label={t("plan.excluded_heading")}>
          <h3 className="slot-heading">{t("plan.excluded_heading")}</h3>
          <ul>
            {plan.excluded.map((item) => (
              <li key={item.activity_id}>
                <p>{item.title}</p>
                <p className="text-sm text-muted-foreground">{item.reason.text}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
