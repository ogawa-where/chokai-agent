// 地図のピンのまとめ方（同じ場所・近い場所の札を 1 つに）。PlanMap が使う。
export interface MapPoint {
  lunch?: boolean;
  no: number;
  lat: number;
  lon: number;
  title: string;
  label: string;
}

/** 実質的に同じ座標の地点は1つのピンにまとめる（「1 | 3」）。重なって下の番号が隠れないように。 */
export const SAME_PLACE_METERS = 0.01;

export interface PinGroup {
  lunch?: boolean;
  nos: number[];
  lat: number;
  lon: number;
  titles: string[];
  label: string;
}

export function distanceMeters(
  a: { lat: number; lon: number },
  b: { lat: number; lon: number },
) {
  const rad = Math.PI / 180;
  const x = (b.lon - a.lon) * rad * Math.cos(((a.lat + b.lat) / 2) * rad);
  const y = (b.lat - a.lat) * rad;
  return Math.sqrt(x * x + y * y) * 6_371_000;
}

function groupPoints(points: MapPoint[]): PinGroup[] {
  const groups: PinGroup[] = [];
  for (const p of [...points].sort((a, b) => a.no - b.no)) {
    const g = groups.find(
      (x) => distanceMeters(x, p) < SAME_PLACE_METERS,
    );
    if (g) {
      g.nos.push(p.no);
      g.titles.push(p.title);
      g.lunch ||= p.lunch;
    } else {
      groups.push({
        lunch: p.lunch,
        nos: [p.no],
        lat: p.lat,
        lon: p.lon,
        titles: [p.title],
        label: p.label,
      });
    }
  }
  return groups;
}

/** 同じ場所の札を、表示中の縮尺でも重ならないよう推移的にまとめる。 */
export function groupPixelPoints(
  points: MapPoint[],
  project: (point: { lat: number; lon: number }) => { x: number; y: number },
): PinGroup[] {
  const groups = groupPoints(points);
  const pixels = groups.map(project);
  const parents = groups.map((_, i) => i);
  const root = (i: number): number => parents[i] === i ? i : (parents[i] = root(parents[i]!));
  for (let i = 0; i < groups.length; i++) {
    for (let j = i + 1; j < groups.length; j++) {
      // 重ねて並んだ札は、増えた幅の半分ずつも判定に含める。
      const extraWidth = (groups[i]!.nos.length + groups[j]!.nos.length - 2) * ((PIN_SIZE - PIN_OVERLAP) / 2);
      const dx = Math.max(0, Math.abs(pixels[i]!.x - pixels[j]!.x) - extraWidth);
      if (Math.hypot(dx, pixels[i]!.y - pixels[j]!.y) <= 32)
        parents[root(j)] = root(i);
    }
  }
  const merged = new Map<number, PinGroup>();
  groups.forEach((g, i) => {
    const id = root(i);
    const existing = merged.get(id);
    if (existing) {
      existing.nos.push(...g.nos);
      existing.titles.push(...g.titles);
      existing.lunch ||= g.lunch;
    } else merged.set(id, { ...g, nos: [...g.nos], titles: [...g.titles] });
  });
  return [...merged.values()].map((g) => {
    const entries = g.nos.map((no, i) => ({ no, title: g.titles[i]! })).sort((a, b) => a.no - b.no);
    return { ...g, nos: entries.map((p) => p.no), titles: entries.map((p) => p.title) };
  });
}

export function pinName(g: PinGroup) {
  return g.nos.map((no, i) => `${no} ${g.titles[i]}`).join("、");
}

export const PIN_SIZE = 30;
export const PIN_OVERLAP = 6;
