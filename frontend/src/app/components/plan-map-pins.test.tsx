import { fireEvent, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as L from "leaflet";
import PlanMap, { groupPixelPoints, pinName, type MapPoint } from "./PlanMap";

vi.mock("../lib/basemap", () => ({ webglAvailable: () => false }));
vi.mock("../lib/mapAttribution", () => ({ installMapAttribution: () => () => {} }));

const points: MapPoint[] = [1, 2, 3].map((no) => ({
  no, lat: 39, lon: 140 + no * 0.01, title: `地点${no}`, label: "体験", lunch: no === 2,
}));
const project = (xs: number[]) => (p: { lon: number }) => ({
  x: xs[points.findIndex((point) => point.lon === p.lon)], y: 0,
});

afterEach(() => vi.restoreAllMocks());

it("32px以内をまとめ、離れた札は残す", () => {
  expect(groupPixelPoints(points, project([0, 32, 90])).map((g) => g.nos)).toEqual([[1, 2], [3]]);
  expect(groupPixelPoints(points, project([0, 33, 90])).map((g) => g.nos)).toEqual([[1], [2], [3]]);
});

it("3つの連鎖をまとめ、先頭の位置と全番号の名前、lunchを保つ", () => {
  const groups = groupPixelPoints([...points].reverse(), project([0, 25, 50]));
  expect(groups).toHaveLength(1);
  expect(groups[0]).toMatchObject({ nos: [1, 2, 3], lat: points[0].lat, lon: points[0].lon, lunch: true });
  expect(pinName(groups[0])).toBe("1 地点1、2 地点2、3 地点3");
});

it("同一座標のまとめを保ち、横長の札の幅も判定する", () => {
  const near = { ...points[1], lon: points[0].lon };
  const grouped = groupPixelPoints([points[0], near, points[2]], (p) => ({ x: p.lon === points[2].lon ? 35 : 0, y: 0 }));
  expect(grouped[0].nos).toEqual([1, 2, 3]);
});

it("実際のLeafletで全番号のtitle/aria、先頭の選択、強調とzoomend後の分離", () => {
  let scale = 1;
  let map: L.Map | undefined;
  const original = L.Map.prototype.latLngToContainerPoint;
  vi.spyOn(L.Map.prototype, "latLngToContainerPoint").mockImplementation(function (this: L.Map, value) {
    map = this;
    const coord = L.latLng(value);
    if (coord.lat === 39) return L.point((coord.lng - 140) * 1000 * scale, 0);
    return original.call(this, value);
  });
  const onSelect = vi.fn();
  const { container } = render(<PlanMap points={points} activeNo={2} onSelect={onSelect} showRoute={false} />);
  const pin = container.querySelector<HTMLElement>(".plan-pin")!;
  expect(container.querySelectorAll(".plan-pin")).toHaveLength(1);
  expect(pin).toHaveAttribute("title", "1 地点1、2 地点2、3 地点3（体験）");
  expect(pin).toHaveAttribute("aria-label", "1 地点1、2 地点2、3 地点3");
  expect(pin).toHaveClass("is-active");
  expect(pin.querySelector(".is-lunch.is-selected")).toHaveTextContent("2");
  fireEvent.click(pin);
  fireEvent.keyDown(pin, { key: "Enter" });
  fireEvent.keyDown(pin, { key: " " });
  expect(onSelect.mock.calls).toEqual([[1], [1], [1]]);
  scale = 10;
  map!.fire("zoomend");
  expect(container.querySelectorAll(".plan-pin")).toHaveLength(3);
  expect(container.querySelector(".is-active")).toHaveAttribute("aria-label", "2 地点2");
  scale = 1;
  map!.fire("resize");
  expect(container.querySelectorAll(".plan-pin")).toHaveLength(1);
});


it("同じ座標の2を縮尺16へ寄せ、番号だけ強調し、seqごとに再反応する", () => {
  const same = [points[0], { ...points[1], lat: points[0].lat, lon: points[0].lon }];
  const setView = vi.spyOn(L.Map.prototype, "setView");
  const { container, rerender } = render(<PlanMap points={same} showRoute={false} focus={{ no: 2, seq: 1 }} />);
  expect(setView).toHaveBeenLastCalledWith([same[1].lat, same[1].lon], 16, expect.anything());
  expect(container.querySelector(".plan-pin.is-active .is-selected")).toHaveTextContent("2");
  setView.mockClear();
  rerender(<PlanMap points={same} showRoute={false} focus={{ no: 2, seq: 2 }} />);
  expect(setView).toHaveBeenCalledTimes(1);
  expect(container.querySelector(".plan-pin-pulse-0 .is-selected")).toHaveTextContent("2");
});

it("近接する別座標の2へ、分離する縮尺まで寄せる", () => {
  const near = [points[0], { ...points[1], lon: points[0].lon + 0.001 }];
  const setView = vi.spyOn(L.Map.prototype, "setView");
  vi.spyOn(L.Map.prototype, "project").mockImplementation(function (value, zoom) {
    const coord = L.latLng(value);
    return L.point((coord.lng - 140) * (zoom! >= 17 ? 40000 : 10000), 0);
  });
  render(<PlanMap points={near} showRoute={false} focus={{ no: 2, seq: 1 }} />);
  expect(setView).toHaveBeenLastCalledWith([near[1].lat, near[1].lon], 17, expect.anything());
});
