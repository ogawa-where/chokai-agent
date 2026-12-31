// 行程の文字はゴシックで揃え、時刻の桁を揃える。
import { useImageManifest } from "../lib/images";
import { Fragment, useState } from "react";
import { useLang } from "../lib/i18n";
import { hasLunchDetail, dateLabel, sheetDayChecks, groupSlots, type PlanAction, type PlanPayload } from "../lib/plan";
import { logEvent } from "../lib/events";
import { timelineLegs, type TimelineLeg } from "../lib/timeline";
import { TimelineSlotRow } from "./TimelineSlotRow";
import { AddonOffer, LegButton, TerminalRow, WeatherLine } from "./PlanTimelineParts";
import { LunchSheet } from "./LunchSheet";
import { ActivitySheet } from "./ActivitySheet";
import { PlanTheme, PlanPreferences } from "./PlanTheme";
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
  // 区間の札を押したら地図へ寄せ、操作を記録する。
  const focusLeg = (leg: TimelineLeg) => {
    onFocusLeg?.(leg);
    logEvent(conversationId, {
      kind: "leg",
      from_no: leg.from_no,
      to_no: leg.to_no,
    });
  };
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
        <WeatherLine weather={plan.weather} />
        <div data-testid="plan-timeline">
          {plan.departure && <TerminalRow kind="departure" no={0} point={plan.departure} />}
          {periods.map((g) => (
            <div key={`${g.slot}-${g.items[0]!.start}`}>
              <h3 className="slot-heading timeline-heading">{g.heading}</h3>
              <div className="flex flex-col">
                {g.items.map((s) => (
                  <Fragment key={`${s.start}-${s.kind}-${s.no}`}>
                    <LegButton leg={legs.find((l) => l.to_no === s.no)} selectedLeg={selectedLeg} onFocus={focusLeg} />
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
          <LegButton leg={legs.find((l) => l.to_no === 100)} selectedLeg={selectedLeg} onFocus={focusLeg} />
          {plan.return_leg && <TerminalRow kind="return" no={100} point={plan.return_leg} />}
        </div>
        {plan.addon_offer && (
          <AddonOffer offer={plan.addon_offer} busy={busy} readOnly={readOnly} onAction={onAction} />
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
