import { useEffect, useState } from "react";
import { useLang } from "../lib/i18n";

// 設計書 2026-10-20 計画11：日付をローカル暦で扱い、範囲外は選べない。
function calendarDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
export function Calendar({
  value,
  min,
  max,
  onSelect,
}: {
  value: string;
  min: string;
  max: string;
  onSelect: (date: string) => void;
}) {
  const { lang, t } = useLang();
  const [month, setMonth] = useState(
    () => new Date(`${value >= min && value <= max ? value : min}T00:00:00`),
  );
  // 設計書 2026-10-20 計画11：近道で日を変えたら、その月へ戻す。
  useEffect(() => {
    setMonth(new Date(`${value >= min && value <= max ? value : min}T00:00:00`));
  }, [value, min, max]);
  const year = month.getFullYear(),
    m = month.getMonth();
  const count = new Date(year, m + 1, 0).getDate();
  return (
    <div>
      <div className="my-3 flex items-center justify-between">
        <button
          type="button"
          className="h-11 w-11"
          aria-label={t("conditions.previous")}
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
          className="h-11 w-11"
          aria-label={t("conditions.next")}
          onClick={() => setMonth(new Date(year, m + 1, 1))}
        >
          ›
        </button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center text-sm">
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
              aria-label={date}
              aria-disabled={disabled}
              disabled={disabled}
              aria-pressed={date === value}
              onClick={() => onSelect(date)}
              className={`min-h-11 rounded-lg disabled:opacity-30 ${date === value ? "bg-surface-dark text-on-dark" : "hover:bg-muted"}`}
            >
              {i + 1}
            </button>
          );
        })}
      </div>
    </div>
  );
}
