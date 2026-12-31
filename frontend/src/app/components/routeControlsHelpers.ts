import type { TKey } from "../lib/i18n";
import type { Origin, RouteOrigin } from "../lib/plan";
import type { Item } from "./ConditionList";

// 「出発地」「到着地」の見出し。
export function routeFieldName(key: "origin" | "destination", en: boolean): string {
  return key === "origin" ? (en ? "Start" : "出発地") : en ? "Destination" : "到着地";
}

// 経路シートに出す地点の名前（下書きがあれば下書きの選び、なければ今の地点）。
export function routePointName({
  key,
  point,
  draft,
  origins,
  en,
  t,
}: {
  key: "origin" | "destination";
  point?: Origin | null;
  draft: Item[];
  origins: RouteOrigin[];
  en: boolean;
  t: (key: TKey) => string;
}): string {
  const pending = draft.find((i) => i.key === key);
  if (pending) {
    const found = origins.find((o) => o.id === pending.value);
    return found
      ? en
        ? found.name_en || found.label
        : found.label
      : String(pending.value).startsWith("here:")
        ? t("conditions.here")
        : en
          ? "Map location"
          : "地図で選んだ地点";
  }
  if (!point) return en ? "Not selected" : "未選択";
  if (!en) return point.label;
  return (
    origins.find((o) => o.id === point.ref)?.name_en ||
    (point.kind === "here" ? "current location" : point.ref ? point.label : "Map location")
  );
}

// シートの中で Tab が外へ出ないよう、先頭と末尾で折り返す。
export function trapSheetTab(event: KeyboardEvent, dialog: HTMLElement | null) {
  const items = Array.from(dialog?.querySelectorAll<HTMLElement>("button:not(:disabled), input") ?? []);
  const first = items[0],
    last = items.at(-1);
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last?.focus();
  }
  if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first?.focus();
  }
}
