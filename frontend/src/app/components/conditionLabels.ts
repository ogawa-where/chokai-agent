import { useEffect, useState } from "react";
import { getOrigins } from "../lib/route";
import { AREA_IDS } from "../lib/areas";
import { INTEREST_TAGS, dateLabel, interestLabel, type PlanPayload } from "../lib/plan";
import type { Lang, TKey } from "../lib/i18n";
import type { Item } from "./ConditionList";

type Translate = (key: TKey, params?: Record<string, string | number>) => string;

// 出発・到着の候補の名前を読む。下書きの候補 ID と、英語で地点の名前を出すときだけ取りに行く。
export function useOriginLabels(plan: PlanPayload, draft: Item[], lang: Lang): Record<string, string> {
  const [originLabels, setOriginLabels] = useState<Record<string, string>>({});
  const draftOrigin = draft.find((item) => item.key === "origin" || item.key === "destination")?.value;
  // 候補の名前（英語は name_en）。下書きの候補 ID と、英語で地点の名前を出すときだけ読む
  const needNames =
    (typeof draftOrigin === "string" && draftOrigin.startsWith("ORG-")) ||
    (lang === "en" && !!(plan.plan_state.origin?.ref || plan.plan_state.destination?.ref));
  useEffect(() => {
    if (!needNames) return;
    let active = true;
    void getOrigins().then(
      (origins) => {
        if (active)
          setOriginLabels(
            Object.fromEntries(
              origins.map((origin) => [
                origin.id,
                (lang === "en" && origin.name_en) || origin.label.replace(/「.*?」|『.*?』/g, "").trim(),
              ]),
            ),
          );
      },
      () => {},
    );
    return () => {
      active = false;
    };
  }, [needNames, lang]);
  return originLabels;
}

// 地点の表示名（現在地は「ここ」、英語は候補の英語名）。
export function placeLabel(
  point: NonNullable<PlanPayload["plan_state"]["origin"]>,
  { t, lang, originLabels }: { t: Translate; lang: Lang; originLabels: Record<string, string> },
): string {
  return point.kind === "here"
    ? t("conditions.here")
    : lang === "en" && point.ref
      ? (originLabels[point.ref] ?? point.label)
      : point.label;
}

// 下書きの 1 項目を、行に出す短い文にする。
export function draftItemLabel(
  item: Item,
  { t, plan, originLabels }: { t: Translate; plan: PlanPayload; originLabels: Record<string, string> },
): string {
  const v = item.value;
  if (item.key === "origin" || item.key === "destination") {
    if (String(v).startsWith("here:")) return t("conditions.here");
    return (
      originLabels[String(v)] ??
      (plan.plan_state.origin?.ref === v ? plan.plan_state.origin.label : t("conditions.origin"))
    );
  }
  if (item.key === "visit_date") {
    const [y, m, d] = String(v).split("-").map(Number);
    const wd = Number.isFinite(y) ? "日月火水木金土"[new Date(Date.UTC(y!, m! - 1, d)).getUTCDay()] : undefined;
    return dateLabel({ date: String(v), weekday_ja: wd }) ?? String(v);
  }
  if (item.key === "start_time" || item.key === "end_time")
    return typeof v === "number" ? `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}` : t("conditions.sunset");
  if (item.key === "party_size") return t("conditions.people", { n: Number(v) });
  if (item.key === "youngest") return t(`conditions.${v === "none" ? "adults" : v}` as Parameters<typeof t>[0]);
  if (item.key === "has_car") return t(v ? "conditions.available" : "conditions.no_car");
  if (item.key === "effort") return t(`conditions.${v}` as Parameters<typeof t>[0]);
  return String(v);
}

// 行の中では短く（「16:49（日の入り）まで」→「16:49」、「ふつう（山道を3〜5時間）」→「ふつう」）。
export function shortValue(key: string, label: string): string {
  if (key === "end_time")
    return label
      .replace(/^until\s+/i, "")
      .replace(/\s*\(sunset\)|（日の入り）/i, "")
      .replace(/まで$/, "");
  if (key === "effort") return label.replace(/\s*\([^)]*\)|（[^）]*）/g, "");
  return label;
}

// 「エリア」の行の値（下書きがあればそれ、なければ今のプランの指定。無ければおまかせ）。
export function areasValue(plan: PlanPayload, pending: Item[], t: Translate, sep: string): string {
  const ids = (pending[0]?.value ?? plan.plan_state.conditions.areas?.value ?? []) as string[];
  return ids.length
    ? ids
        .flatMap((id) => {
          const area = AREA_IDS.find((area) => area === id);
          return area ? [t(`area.${area}`)] : [];
        })
        .join(sep)
    : t("conditions.areas_auto");
}

// 「関心」の行の値（下書きで「なし」にしたものは外す）。
export function interestValue(plan: PlanPayload, pending: Item[], lang: Lang, sep: string): string {
  const selected = INTEREST_TAGS.filter((tag) => {
    const item = pending.find((i) => String(i.value).split(":")[0] === tag.id);
    const original = plan.plan_state.interests[tag.id];
    return item ? !String(item.value).endsWith(":neutral") : original && original.mean > 0 && !original.avoid;
  });
  return selected.map((tag) => interestLabel(tag, lang)).join(sep);
}
