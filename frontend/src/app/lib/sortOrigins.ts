// 出発地の並び：現在地（先頭の釦）→ 登山口 → 道の駅 → その他の主要な場所（研究者 2026-11-01）。
// 中島台・獅子ヶ鼻湿原は登山口ではなく湿原の起点なので「その他」に回す
const ORIGIN_KIND_ORDER = ["trailhead", "michinoeki", "facility", "office", "station"];
export const NOT_TRAILHEAD = new Set(["ORG-0017"]);
export function sortOrigins<T extends { id: string; kind: string }>(list: T[]): T[] {
  const rank = (o: T) => {
    const kind = NOT_TRAILHEAD.has(o.id) ? "facility" : o.kind;
    const i = ORIGIN_KIND_ORDER.indexOf(kind);
    return i < 0 ? ORIGIN_KIND_ORDER.length : i;
  };
  return list.map((o, i) => [o, i] as const).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(([o]) => o);
}
