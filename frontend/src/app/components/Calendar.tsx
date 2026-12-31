import { useEffect, useState } from "react";
import { useLang } from "../lib/i18n";

// 日付をローカル暦で扱い、範囲外は選べない。
function calendarDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
export function Calendar({
  value,
  min,
  max,
  initial,
  onSelect,
}: {
  value: string;
  min: string;
  max: string;
  /** 値が無いときに開く月の日（期間の候補の最初の日。無ければ min）。 */
  initial?: string;
  onSelect: (date: string) => void;
}) {
  const { lang, t } = useLang();
  const start = (v: string) => (v >= min && v <= max ? v : initial && initial >= min && initial <= max ? initial : min);
  const [month, setMonth] = useState(() => new Date(`${start(value)}T00:00:00`));
  // 近道で日を変えたら、その月へ戻す。
  useEffect(() => {
    setMonth(new Date(`${start(value)}T00:00:00`));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- start は min・max・initial だけから決まる（その 3 つは依存にある）。入れ替わる関数そのものは依存にしない
  }, [value, min, max, initial]);
  const year = month.getFullYear(),
    m = month.getMonth();
  const count = new Date(year, m + 1, 0).getDate();
  return (
    <div>
      <div className="my-3 flex items-center justify-between">
        <button
          type="button"
          className="plan-chip h-11 w-11 p-0"
          aria-label={t("conditions.previous")}
          disabled={calendarDate(new Date(year, m, 1)).slice(0, 7) <= min.slice(0, 7)}
          onClick={() => setMonth(new Date(year, m - 1, 1))}
        >
          ‹
        </button>
        <b>
          {month.toLocaleDateString(lang === "ja" ? "ja-JP" : "en-US", {
            year: "numeric",
            month: "long",
          })}
        </b>
        <button
          type="button"
          className="plan-chip h-11 w-11 p-0"
          aria-label={t("conditions.next")}
          disabled={calendarDate(new Date(year, m + 1, 1)) > max}
          onClick={() => setMonth(new Date(year, m + 1, 1))}
        >
          ›
        </button>
      </div>
      {calendarDate(new Date(year, m, 1)).slice(0, 7) === max.slice(0, 7) && (
        <p className="mb-2 text-sm text-muted-foreground">
          {t("conditions.last_date", {
            date: new Date(`${max}T00:00:00`).toLocaleDateString(lang === "ja" ? "ja-JP" : "en-US", {
              month: "long",
              day: "numeric",
            }),
          })}
        </p>
      )}
      <CalendarGrid year={year} m={m} count={count} min={min} max={max} value={value} onSelect={onSelect} />
    </div>
  );
}

// 曜日の見出しと、月の日付の札の並び。
function CalendarGrid({
  year,
  m,
  count,
  min,
  max,
  value,
  onSelect,
}: {
  year: number;
  m: number;
  count: number;
  min: string;
  max: string;
  value: string;
  onSelect: (date: string) => void;
}): JSX.Element {
  const { lang } = useLang();
  return (
    <div
      data-testid="calendar-grid"
      className="grid grid-cols-[repeat(7,minmax(44px,1fr))] gap-0.5 text-center text-sm"
    >
      {(lang === "ja"
        ? ["日", "月", "火", "水", "木", "金", "土"]
        : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
      ).map((d) => (
        <span key={d} className="text-muted-foreground">
          {d}
        </span>
      ))}
      {Array.from({ length: new Date(year, m, 1).getDay() }, (_, i) => (
        <span key={`empty${i}`} />
      ))}
      {Array.from({ length: count }, (_, i) => {
        const date = calendarDate(new Date(year, m, i + 1));
        const disabled = date < min || date > max;
        return (
          <button
            type="button"
            key={date}
            aria-label={new Date(`${date}T00:00:00`).toLocaleDateString(lang === "ja" ? "ja-JP" : "en-US", {
              month: "long",
              day: "numeric",
            })}
            aria-disabled={disabled}
            disabled={disabled}
            aria-pressed={date === value}
            onClick={() => onSelect(date)}
            className="plan-chip min-h-11 min-w-11 p-0 disabled:opacity-30"
          >
            {i + 1}
          </button>
        );
      })}
    </div>
  );
}
