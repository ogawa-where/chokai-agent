import type { Geometry } from "geojson";

// Search every polygon, subtract holes, and refine the grid around the point
// furthest from any boundary. Longitude is scaled to local ground distance.
export function interiorPoint(geometry: Geometry): [number, number] {
  if (geometry.type !== "Polygon" && geometry.type !== "MultiPolygon")
    throw new Error("polygon required");
  const polygons =
    geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  let best = { x: 0, y: 0, distance: -Infinity };
  for (const rings of polygons) {
    const scale = Math.cos((rings[0]![0]![1]! * Math.PI) / 180);
    const projected = rings.map((ring) => ring.map<[number, number]>((p) => [p[0]! * scale, p[1]!]));
    const xs = projected[0]!.map((p) => p[0]),
      ys = projected[0]!.map((p) => p[1]);
    const distance = (x: number, y: number) => {
      let inside = false,
        nearest = Infinity;
      for (const ring of projected)
        for (let i = 0; i < ring.length; i++) {
          const a = ring[i]!,
            b = ring[(i + 1) % ring.length]!;
          if (
            a[1] > y !== b[1] > y &&
            x < a[0] + ((y - a[1]) * (b[0] - a[0])) / (b[1] - a[1])
          )
            inside = !inside;
          const dx = b[0] - a[0],
            dy = b[1] - a[1];
          const t = Math.max(
            0,
            Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1)),
          );
          nearest = Math.min(nearest, Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy));
        }
      return inside ? nearest : -nearest;
    };
    let left = Math.min(...xs),
      right = Math.max(...xs),
      bottom = Math.min(...ys),
      top = Math.max(...ys);
    let local = { x: left, y: bottom, distance: -Infinity };
    for (let pass = 0; pass < 4; pass++) {
      const dx = (right - left) / 24,
        dy = (top - bottom) / 24;
      for (let i = 0; i <= 24; i++)
        for (let j = 0; j <= 24; j++) {
          const x = left + i * dx,
            y = bottom + j * dy,
            d = distance(x, y);
          if (d > local.distance) local = { x, y, distance: d };
        }
      left = local.x - dx;
      right = local.x + dx;
      bottom = local.y - dy;
      top = local.y + dy;
    }
    if (local.distance > best.distance) best = { ...local, x: local.x / scale };
  }
  return [best.y, best.x];
}
