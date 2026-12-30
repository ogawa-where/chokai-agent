import { Cloud, CloudRain, CloudSnow, CloudSun, Sun } from "lucide-react";

export function WeatherIcon({ code, text, size = 32 }: { code?: string | null; text?: string | null; size?: number }) {
  // 気象庁コード。プランの旧データでは予報の文から補う。
  const c =
    code ??
    (/^晴/.test(text ?? "")
      ? "100"
      : /^(くもり|曇)/.test(text ?? "")
        ? "200"
        : /^雨/.test(text ?? "")
          ? "300"
          : /^雪/.test(text ?? "")
            ? "400"
            : "");
  const Icon = c.startsWith("1")
    ? c === "100"
      ? Sun
      : CloudSun
    : c.startsWith("2")
      ? Cloud
      : c.startsWith("3")
        ? CloudRain
        : c.startsWith("4")
          ? CloudSnow
          : Cloud;
  return <Icon size={size} strokeWidth={1.5} aria-hidden className="shrink-0 text-muted-foreground" />;
}
