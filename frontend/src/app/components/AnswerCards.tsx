// 質問の答えの下に置く、落ち着いたカード（天気予報・場所）。
// 値はサーバが気象庁の予報とナレッジから写したもの。ここでは並べるだけで、文は足さない。
import { keepHyphenated } from "../lib/nowrap";
import { useState } from "react";
import { WeatherIcon } from "./WeatherIcon";
import type { ActivityCard, AnswerCard, WeatherCard } from "../lib/chat-stream";
import { activityImage, useImageManifest } from "../lib/images";
import { t, useLang } from "../lib/i18n";
import { dateLabel, type PlanAction, type Slot } from "../lib/plan";
import { ActivitySheet } from "./ActivitySheet";

const JA_WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"];

function issuedLabel(iso?: string | null): string | null {
  if (!iso) return null;
  // 発表時刻は JST の壁時計のまま（"2026-11-02T05:00:00+09:00"）
  const m = iso.match(/^\d{4}-(\d{2})-(\d{2})T(\d{2})/);
  return m ? t("card.issued", { m: Number(m[1]), d: Number(m[2]), h: Number(m[3]) }) : null;
}

export function WeatherCardView({ card }: { card: WeatherCard }) {
  useLang();
  const [y, mo, d] = card.date.split("-").map(Number);
  const weekday = JA_WEEKDAYS[new Date(Date.UTC(y!, mo! - 1, d)).getUTCDay()];
  const temps = [
    card.temp_max != null ? t("card.temp_max", { n: Math.round(card.temp_max) }) : null,
    card.temp_min != null ? t("card.temp_min", { n: Math.round(card.temp_min) }) : null,
  ].filter(Boolean);
  const pops = card.pops ?? [];
  const issued = issuedLabel(card.issued_at);
  return (
    <section className="summary-card answer-card" aria-label={t("card.weather")} data-testid="answer-weather-card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">
            {dateLabel({ date: card.date, weekday_ja: weekday })}
            {` ${t("sep")} `}
            {card.area}
          </p>
          <p className="text-foreground font-bold" style={{ fontSize: "1.125rem" }}>
            {card.weather}
          </p>
          {temps.length > 0 && <p className="text-body">{temps.join(" / ")}</p>}
        </div>
        <WeatherIcon code={card.weather_code} />
      </div>
      {pops.length > 0 ? (
        <div className="mt-2">
          <p className="text-sm text-muted-foreground">{t("card.pop")}</p>
          <dl className="answer-pops mt-1" style={{ gridTemplateColumns: `repeat(${pops.length}, minmax(0, 1fr))` }}>
            {pops.map((p) => (
              <div key={`${p.from}-${p.to}`} className="text-center">
                <dt className="text-sm text-muted-foreground">{t("card.pop_band", { a: p.from, b: p.to })}</dt>
                <dd className="text-foreground font-bold">{p.pop}%</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : (
        card.pop != null && (
          <p className="mt-2 text-body">
            {t("card.pop")} {card.pop}%
          </p>
        )
      )}
      {!!card.warnings?.length && (
        <p className="mt-2 text-body" data-testid="answer-weather-warnings">
          {card.warnings.join(t("sep"))}
        </p>
      )}
      <p className="mt-2 text-sm text-muted-foreground">
        {t("card.source")}
        {issued && ` ${issued}`}
      </p>
    </section>
  );
}

/** カードから詳細シートに渡す枠（時刻・注意は無い。読むだけ）。 */
function cardSlot(card: ActivityCard): Slot {
  return {
    slot: "morning",
    no: 0,
    span: 1,
    start: "",
    end: "",
    kind: "activity",
    activity_id: card.activity_id,
    title: card.title,
    duration_label: card.duration_label ?? null,
    interest_label: card.interest_label ?? null,
    experience: card.line ?? null,
    pinned: false,
    notices: [],
    access_notes: [],
    point: card.point ? { lat: card.point.lat, lon: card.point.lon, label: card.point.label ?? "" } : null,
    maps_url: card.maps_url ?? null,
    links: card.links ?? [],
  };
}

export function ActivityCardView({
  card,
  canAdd,
  busy,
  onAdd,
}: {
  card: ActivityCard;
  canAdd: boolean;
  busy: boolean;
  onAdd: (action: PlanAction) => void;
}) {
  useLang();
  useImageManifest();
  const [open, setOpen] = useState(false);
  const image = activityImage(card.activity_id, card.title);
  const place = [card.area, card.season ? t("card.season", { x: card.season }) : null]
    .filter(Boolean)
    .join(` ${t("sep")} `);
  const add = canAdd && card.action ? card.action : null;
  return (
    <section
      className="summary-card answer-card"
      aria-label={t("card.place")}
      data-testid="answer-activity-card"
      data-activity={card.activity_id}
    >
      <div className="flex items-start gap-3">
        {image && (
          <img
            src={image.url}
            alt={image.alt}
            width={64}
            height={48}
            loading="lazy"
            className="shrink-0 rounded-[12px] object-cover"
          />
        )}
        <div className="min-w-0 flex-1">
          <p className="text-foreground font-bold">{keepHyphenated(card.title)}</p>
          {card.line && <p className="text-body">{card.line}</p>}
          {place && <p className="text-sm text-muted-foreground">{place}</p>}
        </div>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="plan-action"
          aria-label={t("card.details_aria", { title: card.title })}
          onClick={() => setOpen(true)}
        >
          {t("timeline.details")}
        </button>
        {add && (
          <button
            type="button"
            className="plan-action"
            aria-label={t("card.add_aria", { title: card.title })}
            disabled={busy}
            onClick={() => onAdd(add)}
          >
            {t("card.add")}
          </button>
        )}
      </div>
      {open && (
        <ActivitySheet
          slot={cardSlot(card)}
          readOnly
          lead={
            card.line || place ? (
              <div className="mb-2">
                {card.line && <p className="text-body">{card.line}</p>}
                {place && <p className="text-sm text-muted-foreground">{place}</p>}
              </div>
            ) : undefined
          }
          onAction={() => {}}
          onClose={() => setOpen(false)}
        />
      )}
    </section>
  );
}

/** 返答の下のカード。天気が先、場所は後。カードが無ければ何も描かない。 */
export function AnswerCards({
  cards,
  canAdd,
  busy,
  onAdd,
}: {
  cards: AnswerCard[];
  canAdd: (activityId: string) => boolean;
  busy: boolean;
  onAdd: (action: PlanAction) => void;
}) {
  if (cards.length === 0) return null;
  return (
    <div className="answer-cards flex flex-col gap-2" data-testid="answer-cards">
      {cards.map((card) =>
        card.kind === "weather" ? (
          <WeatherCardView key={`w-${card.date}-${card.area}`} card={card} />
        ) : (
          <ActivityCardView
            key={`a-${card.activity_id}`}
            card={card}
            canAdd={canAdd(card.activity_id)}
            busy={busy}
            onAdd={onAdd}
          />
        ),
      )}
    </div>
  );
}
