// 行程の文字はゴシックで揃え、時刻の桁を揃える。
import { activityImage, useImageManifest } from "../lib/images";
import { useState } from "react";
import { useLang } from "../lib/i18n";
import {
  dateLabel,
  groupSlots,
  levelLabel,
  mapCaption,
  type PlanAction,
  type PlanPayload,
} from "../lib/plan";
import { ActivitySheet } from "./ActivitySheet";
import { PlanTheme } from "./PlanTheme";
import { NoticesSheet } from "./NoticesSheet";

// 設計書 2026-10-20 計画11：行程には短い理由と注意の印だけ残し、全文はシートで読む。
export function PlanItinerary({
  plan,
  onAction,
  busy = false,
  readOnly = false,
  activeNo,
  registerCard,
  onFocusCard,
  showHeading = true,
}: {
  plan: PlanPayload;
  onAction: (action: PlanAction) => void;
  busy?: boolean;
  readOnly?: boolean;
  showHeading?: boolean;
  activeNo?: number | null;
  registerCard?: (no: number, el: HTMLElement | null) => void;
  onFocusCard?: (no: number) => void;
}) {
  const { t, lang } = useLang();
  useImageManifest();
  const [selected, setSelected] = useState<string | null>(null);
  const [noticesOpen, setNoticesOpen] = useState(false);
  const slot =
    selected === null ? undefined : plan.slots.find((s) => s.activity_id === selected);
  // 赤にするのは当日の注意の中止だけ。入れなかった体験は中止の規則で外れるのが普通なので、
  // そちらを含めるとほぼ毎回赤くなり、印にならない（実機の確認 2026-10-20）。
  const stop = plan.day_checks.some((n) => n.level === "stop");
  const count = plan.day_checks.length + plan.excluded.length;
  return (
    <>
      <div className="flex flex-col gap-2">
        <PlanTheme theme={plan.theme} />
        {showHeading && (
          <h3 className="itinerary-title font-bold font-sans">
            {dateLabel(plan) ?? t("plan.title")} {plan.area?.name}
          </h3>
        )}
        <p className="text-muted-foreground text-sm" data-testid="plan-weather">
          {t(plan.mode === "rain" ? "plan.forecast_rain" : "plan.forecast_fair")}
          {plan.weather.available &&
            plan.weather.pop != null &&
            `${lang === "ja" ? "・" : " · "}${t("plan.weather_pop", { pop: plan.weather.pop })}`}
          {!plan.weather.available && ` · ${t("plan.weather_none")}`}
        </p>
        {count > 0 && (
          <button
            type="button"
            className={`min-h-[44px] text-left text-sm rounded-[16px] p-2 ${stop ? "notice notice-stop" : "text-body bg-surface-soft"}`}
            data-testid="plan-notices-line"
            data-level={stop ? "stop" : undefined}
            onClick={() => setNoticesOpen(true)}
          >
            {lang === "ja"
              ? `当日の注意 ${plan.day_checks.length} 件・入れなかった体験 ${plan.excluded.length} 件`
              : `Day notices: ${plan.day_checks.length} · Excluded activities: ${plan.excluded.length}`}
          </button>
        )}
        <PlanNotes notes={plan.notes} />
      </div>
      <section
        aria-label={t("plan.itinerary")}
        data-testid="plan-slots"
        className="itinerary-timeline flex flex-col"
      >
        {groupSlots(plan.slots).map((g) => (
          <div key={`${g.slot}-${g.items[0].no}`}>
            <h3 className="slot-heading">{g.heading}</h3>
            <div className="flex flex-col">
              {g.items.map((s) => {
                const levels = [...s.notices, ...s.access_notes].map((n) => n.level);
                const level = levels.includes("stop")
                  ? "stop"
                  : levels.includes("caution")
                    ? "caution"
                    : // 判定だけの「確認」（当日の確認が必要です、の一般論）は印にしない。全カードに付いて印にならないため
                      // （研究者の判断 2026-10-20）。詳細には「要確認」の1行を残す。
                      levels.length || s.tozan?.required
                      ? "check"
                      : null;
                const image = s.kind === "activity" ? activityImage(s.activity_id) : null;
                const activity = s.kind === "activity" && !!s.activity_id;
                return (
                  <article
                    key={`${s.no}-${s.activity_id ?? s.kind}`}
                    ref={(el) => registerCard?.(s.no, el)}
                    className={`itinerary-row ${activity ? "slot-card" : "text-muted-foreground text-sm"} ${activeNo === s.no ? "is-active" : ""}`}
                    data-testid="plan-slot-card"
                    data-no={s.no}
                    data-slot={s.slot}
                  >
                    {activity ? (
                      <button
                        type="button"
                        className="slot-layout w-full text-left"
                        aria-haspopup="dialog"
                        onClick={() => {
                          setSelected(s.activity_id!);
                          onFocusCard?.(s.no);
                        }}
                      >
                        <span className="slot-clock">
                          <span className="slot-time">{s.start}</span>
                          <span className="slot-no" aria-hidden>{s.no}</span>
                        </span>
                        <span className="slot-content">
                          {/* サムネイルは右端（番号と本文の位置を画像の無いカードと揃える。実機 2026-10-21） */}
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
                            <span className="flex items-start gap-2">
                              <span className="slot-title flex-1">{s.title}</span>
                              {level && (
                                <span
                                  className={`level-tag level-${level}`}
                                  data-testid="plan-verdict"
                                >
                                  {levelLabel(level)}
                                </span>
                              )}
                            </span>
                            {s.experience && <span className="slot-experience block text-sm text-muted-foreground" data-testid="slot-experience">{s.experience}</span>}
                            <span className="itinerary-range block text-sm text-muted-foreground">
                              {t("plan.range", { a: s.start, b: s.end })}
                            </span>
                            {s.reason && (
                              <span className="itinerary-reason block text-sm text-body line-clamp-2">
                                {s.reason.clauses?.[0] ?? s.reason.text}
                              </span>
                            )}
                            {s.free_note && (
                              <span
                                className="block free-note"
                                data-testid="plan-free-note"
                              >
                                {s.free_note}
                              </span>
                            )}
                          </span>
                        </span>
                      </button>
                    ) : (
                      <p className="slot-layout">
                        <span className="slot-time">{s.start}</span>{" "}
                        <span>{s.title}</span>
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          </div>
        ))}
        {plan.slots.length === 0 && (
          <p className="text-muted-foreground text-sm">{t("plan.nothing")}</p>
        )}
      </section>
      {slot && (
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

// 冬の通行止めなど、地図の注記以外の短い注意は行程にそのまま残す（安全の情報は消さない）。
function PlanNotes({ notes }: { notes: string[] }) {
  const captions = [mapCaption("ja"), mapCaption("en")];
  const rest = notes.filter((n) => !captions.some((c) => c.includes(n)));
  if (rest.length === 0) return null;
  return (
    <ul
      className="flex flex-col gap-0.5 text-sm text-muted-foreground"
      data-testid="plan-notes"
    >
      {rest.map((n) => (
        <li key={n}>※ {n}</li>
      ))}
    </ul>
  );
}
