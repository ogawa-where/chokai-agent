// 行程の文字はゴシックで揃え、時刻の桁を揃える。
import { keepHyphenated } from "../lib/nowrap";
import { activityImage, lunchImage, useImageManifest } from "../lib/images";
import { Fragment, useState } from "react";
import { useLang } from "../lib/i18n";
import {
  forecastLabel,
  hasLunchDetail,
  dateLabel,
  sheetDayChecks,
  freeDuration,
  freeSlotTitle,
  type Slot,
  groupSlots,
  levelLabel,
  type PlanAction,
  type PlanPayload,
  showLunchHours,
} from "../lib/plan";
import { logEvent } from "../lib/events";
import { timelineLegs, type TimelineLeg } from "../lib/timeline";
import { ChevronRight, Umbrella } from "lucide-react";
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
                {g.items.map((s) => {
                  const levels = [...s.notices, ...s.access_notes].map((n) => n.level);
                  const level = levels.includes("stop")
                    ? "stop"
                    : levels.includes("caution")
                      ? "caution"
                      : // 判定だけの「確認」（当日の確認が必要です、の一般論）は印にしない。全カードに付いて印にならないため。詳細には「要確認」の1行を残す。
                        levels.length || s.tozan?.required
                        ? "check"
                        : null;
                  const image =
                    s.kind === "activity"
                      ? activityImage(s.activity_id, s.title)
                      : hasLunchDetail(s)
                        ? lunchImage(s.lunch?.spot_id, s.lunch?.name ?? s.title)
                        : null;
                  const activity = s.kind === "activity" && !!s.activity_id;
                  return (
                    <Fragment key={`${s.start}-${s.kind}-${s.no}`}>
                      {legButton(legs.find((l) => l.to_no === s.no))}
                      <div
                        className="timeline-row"
                        data-testid="timeline-row"
                        data-kind={s.kind === "activity" ? "activity" : s.kind === "lunch" ? "lunch" : "free"}
                        data-no={s.no}
                      >
                        <time>{s.start}</time>
                        <div className="timeline-card-wrap">
                          {(activity || s.kind === "lunch") && (
                            <span className="timeline-dot" aria-hidden>
                              {s.no}
                            </span>
                          )}
                          <article
                            ref={(el) => registerCard?.(s.no, el)}
                            className={`itinerary-row ${activity || s.kind === "lunch" ? "slot-card" : "text-muted-foreground text-sm"} ${openNo === s.no ? "is-active" : ""}`}
                            data-testid="plan-slot-card"
                            data-no={s.no}
                            data-slot={s.slot}
                          >
                            {activity ? (
                              <button
                                type="button"
                                className="slot-layout w-full text-left"
                                aria-expanded={openNo === s.no}
                                onClick={() => {
                                  const next = openNo === s.no ? null : s.no;
                                  setLocalNo(next);
                                  onFocusCard?.(next);
                                  logEvent(conversationId, {
                                    kind: "activity",
                                    no: s.no,
                                  });
                                }}
                              >
                                <span className="slot-content">
                                  {/* サムネイルは右端（番号と本文の位置を画像の無いカードと揃える） */}
                                  {image && (
                                    <img
                                      src={image.url}
                                      alt={image.alt}
                                      width={64}
                                      height={48}
                                      loading="lazy"
                                      className="float-right ml-2 rounded-[12px] object-cover"
                                    />
                                  )}
                                  <span className="block overflow-hidden">
                                    <span className="slot-title-row flex items-start gap-2">
                                      <span className="slot-title flex-1">{keepHyphenated(s.title)}</span>
                                      {level && (
                                        <span className={`level-tag level-${level}`} data-testid="plan-verdict">
                                          {levelLabel(level)}
                                        </span>
                                      )}
                                    </span>
                                    {s.experience && (
                                      <span
                                        className="slot-experience block text-sm text-muted-foreground"
                                        data-testid="slot-experience"
                                      >
                                        {s.experience}
                                      </span>
                                    )}
                                    <span className="itinerary-range block text-sm text-muted-foreground">
                                      {t("plan.range", { a: s.start, b: s.end })}
                                    </span>
                                    {s.reason && (
                                      <span
                                        className={`itinerary-reason block text-sm text-body ${openNo === s.no ? "" : "line-clamp-2"}`}
                                      >
                                        {/* 開いたときは理由の全文（下の詳しい欄で同じ文を繰り返さない） */}
                                        {openNo === s.no ? s.reason.text : (s.reason.clauses?.[0] ?? s.reason.text)}
                                      </span>
                                    )}
                                    {s.free_note && (
                                      <span className="block free-note" data-testid="plan-free-note">
                                        {s.free_note}
                                      </span>
                                    )}
                                  </span>
                                </span>
                              </button>
                            ) : (
                              <div className="slot-layout">
                                <div className="slot-content">
                                  {image && s.kind !== "lunch" && (
                                    <img
                                      src={image.url}
                                      alt={image.alt}
                                      width={64}
                                      height={48}
                                      loading="lazy"
                                      className="float-right ml-2 rounded-[12px] object-cover"
                                    />
                                  )}
                                  {s.kind === "lunch" ? (
                                    // お昼の札の名前を押しても、体験と同じく地図のピンへ寄る（まとまったピンの2番目）
                                    <button
                                      type="button"
                                      className="w-full text-left"
                                      aria-expanded={openNo === s.no}
                                      onClick={() => {
                                        const next = openNo === s.no ? null : s.no;
                                        setLocalNo(next);
                                        onFocusCard?.(next);
                                        logEvent(conversationId, { kind: "activity", no: s.no });
                                      }}
                                    >
                                      {image && (
                                        <img
                                          src={image.url}
                                          alt={image.alt}
                                          width={64}
                                          height={48}
                                          loading="lazy"
                                          className="float-right ml-2 rounded-[12px] object-cover"
                                        />
                                      )}
                                      <span className="slot-title block">{keepHyphenated(s.title)}</span>
                                      <span className="block text-sm text-muted-foreground">{t("plan.lunch_tag")}</span>
                                      {s.lunch && !s.lunch.packed && (
                                        <span className="block text-sm text-body">
                                          {s.lunch.experience && <span className="block">{s.lunch.experience}</span>}
                                          {s.lunch.food && (
                                            <span className="block">
                                              {t("plan.lunch_food", { food: s.lunch.food })}
                                            </span>
                                          )}
                                          {showLunchHours(s.lunch) && (
                                            <span className="block">
                                              {t("plan.lunch_hours", { hours: s.lunch.hours! })}
                                            </span>
                                          )}
                                        </span>
                                      )}
                                    </button>
                                  ) : (
                                    <p className={s.kind === "free" ? "free-note" : "slot-title"}>
                                      {s.kind === "free" && s.free_minutes
                                        ? t("plan.free_duration", {
                                            title: freeSlotTitle(s.title),
                                            duration: freeDuration(s.free_minutes),
                                          })
                                        : keepHyphenated(s.title)}
                                    </p>
                                  )}
                                  <LunchDetails
                                    slot={s}
                                    busy={busy || readOnly}
                                    readOnly={readOnly}
                                    onAction={onAction}
                                    withoutSummary={s.kind === "lunch"}
                                  />
                                  {/* 詳しく見るは本文と選択肢の後に1行で（「お昼」の札の横に並ぶと読みにくい） */}
                                  {hasLunchDetail(s) && (
                                    <div className="timeline-details">
                                      <button type="button" className="plan-action" onClick={() => setSelected(s.no)}>
                                        {t("timeline.details")}
                                      </button>
                                    </div>
                                  )}
                                </div>
                              </div>
                            )}
                            {activity && openNo === s.no && (
                              <div className="timeline-details">
                                {s.duration_label && <p>{t("timeline.duration", { d: s.duration_label })}</p>}
                                {[...s.notices, ...s.access_notes].map((n, i) => (
                                  <p key={i}>
                                    {n.what} {n.do}
                                  </p>
                                ))}
                                <button type="button" className="plan-action" onClick={() => setSelected(s.no)}>
                                  {t("timeline.details")}
                                </button>
                              </div>
                            )}
                          </article>
                        </div>
                      </div>
                    </Fragment>
                  );
                })}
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
function LunchDetails({
  slot,
  busy,
  readOnly,
  onAction,
  withoutSummary = false,
}: {
  slot: Slot;
  busy: boolean;
  readOnly: boolean;
  onAction: (action: PlanAction) => void;
  withoutSummary?: boolean;
}) {
  const { t } = useLang();
  const lunch = slot.lunch;
  if (!lunch) return null;
  const choose = (index: number) => {
    if (!busy && !lunch.options[index]!.selected)
      onAction({
        kind: "set_condition",
        key: "lunch_position",
        value: lunch.options[index]!.position,
      });
  };
  return (
    <div className="flex flex-col gap-2 text-sm text-body">
      {slot.kind === "lunch" && !lunch.packed && !withoutSummary && (
        <>
          {lunch.experience && <p>{lunch.experience}</p>}
          {lunch.food && <p>{t("plan.lunch_food", { food: lunch.food })}</p>}
          {showLunchHours(lunch) && <p>{t("plan.lunch_hours", { hours: lunch.hours! })}</p>}
        </>
      )}
      {lunch.checks.map((check, i) => (
        <p key={i}>{check}</p>
      ))}
      {readOnly && !lunch.packed && <p>{t("plan.lunch_current")}</p>}
      {!readOnly && !lunch.packed && lunch.options.length >= 2 && (
        <div role="radiogroup" aria-label={t("plan.lunch_position")} className="flex flex-col gap-2">
          <p>{t("plan.lunch_position")}</p>
          {lunch.options.map((option, index) => (
            <button
              key={option.position}
              type="button"
              role="radio"
              aria-checked={option.selected}
              disabled={busy}
              tabIndex={option.selected || (!lunch.options.some((o) => o.selected) && index === 0) ? 0 : -1}
              className={`plan-action lunch-option w-full text-left min-h-[44px] ${option.selected ? "is-on" : ""}`}
              onClick={() => choose(index)}
              onKeyDown={(event) => {
                const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
                  ? 1
                  : ["ArrowLeft", "ArrowUp"].includes(event.key)
                    ? -1
                    : 0;
                if (!direction && event.key !== "Home" && event.key !== "End") return;
                event.preventDefault();
                const next =
                  event.key === "Home"
                    ? 0
                    : event.key === "End"
                      ? lunch.options.length - 1
                      : (index + direction + lunch.options.length) % lunch.options.length;
                event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[next]?.focus();
                choose(next);
              }}
            >
              <span>
                <span className="block">{option.label}</span>
                <span className="block text-sm text-muted-foreground">
                  {option.spot_name ?? t("plan.lunch_no_spot")}
                </span>
              </span>
              <span className="lunch-option-status">
                {t(option.selected ? "plan.lunch_current" : "plan.lunch_switch")}
                {!option.selected && <ChevronRight size={16} aria-hidden />}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
