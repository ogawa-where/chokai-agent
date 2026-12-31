// 日付・時刻の選択を、会話に出す答えの文にする
import type { Lang } from "./i18n";

export function dateAnswer(value: string, lang: Lang): string {
  const date = new Date(`${value}T12:00:00`);
  return lang === "en"
    ? `On ${date.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}`
    : `${date.getMonth() + 1}月${date.getDate()}日（${["日", "月", "火", "水", "木", "金", "土"][date.getDay()]}）に行きます`;
}
export function timeAnswer(
  start: string | number | boolean,
  end: string | number | boolean,
  sunset: string | null | undefined,
  lang: Lang,
): string {
  const clock = (value: typeof start) => {
    const h = Math.floor(Number(value) / 60),
      m = Number(value) % 60;
    return lang === "en" ? `${h}:${String(m).padStart(2, "0")}` : `${h}時${m === 30 ? "半" : m ? `${m}分` : ""}`;
  };
  const now = start === "now";
  if (typeof end === "number")
    return lang === "en"
      ? `From ${now ? "now" : clock(start)} to ${clock(end)}`
      : `${now ? "今" : clock(start)}から${clock(end)}まで`;
  return lang === "en"
    ? `Leave ${now ? "now" : `at ${clock(start)}`} and stay until sunset${sunset ? ` (${sunset})` : ""}`
    : `${now ? "今から" : `${clock(start)}に`}出発して、日の入り${sunset ? `（${sunset}）` : ""}ごろまで`;
}
