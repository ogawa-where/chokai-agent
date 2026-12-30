import { readFileSync } from "node:fs";
import path from "node:path";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as L from "leaflet";
import PlanMap from "./PlanMap";
import { groupPixelPoints, pinName, type MapPoint } from "../lib/pinGroups";

vi.mock("../lib/basemap", () => ({ webglAvailable: () => false }));
vi.mock("../lib/mapAttribution", () => ({ installMapAttribution: () => () => {} }));

const points: MapPoint[] = [1, 2, 3].map((no) => ({
  no,
  lat: 39,
  lon: 140 + no * 0.01,
  title: `地点${no}`,
  label: "体験",
  lunch: no === 2,
}));
const project = (xs: number[]) => (p: { lon: number }) => ({
  x: xs[points.findIndex((point) => point.lon === p.lon)]!,
  y: 0,
});

afterEach(() => vi.restoreAllMocks());

it("32px以内をまとめ、離れた札は残す", () => {
  expect(groupPixelPoints(points, project([0, 32, 90])).map((g) => g.nos)).toEqual([[1, 2], [3]]);
  expect(groupPixelPoints(points, project([0, 33, 90])).map((g) => g.nos)).toEqual([[1], [2], [3]]);
});

it("3つの連鎖をまとめ、先頭の位置と全番号の名前、lunchを保つ", () => {
  const groups = groupPixelPoints([...points].reverse(), project([0, 25, 50]));
  expect(groups).toHaveLength(1);
  expect(groups[0]).toMatchObject({ nos: [1, 2, 3], lat: points[0]!.lat, lon: points[0]!.lon, lunch: true });
  expect(pinName(groups[0]!)).toBe("1 地点1、2 地点2、3 地点3");
});

it("同一座標のまとめを保ち、横長の札の幅も判定する", () => {
  const near = { ...points[1]!, lon: points[0]!.lon };
  const grouped = groupPixelPoints([points[0]!, near, points[2]!], (p) => ({
    x: p.lon === points[2]!.lon ? 35 : 0,
    y: 0,
  }));
  expect(grouped[0]!.nos).toEqual([1, 2, 3]);
});

it("実際のLeafletで全番号のtitle/aria、先頭の選択、強調とzoomend後の分離", () => {
  let scale = 1;
  const original = L.Map.prototype.latLngToContainerPoint;
  const spy = vi.spyOn(L.Map.prototype, "latLngToContainerPoint").mockImplementation(function (this: L.Map, value) {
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
  (spy.mock.contexts[spy.mock.contexts.length - 1] as L.Map).fire("zoomend");
  expect(container.querySelectorAll(".plan-pin")).toHaveLength(3);
  expect(container.querySelector(".is-active")).toHaveAttribute("aria-label", "2 地点2");
  scale = 1;
  (spy.mock.contexts[spy.mock.contexts.length - 1] as L.Map).fire("resize");
  expect(container.querySelectorAll(".plan-pin")).toHaveLength(1);
});

it("同じ座標の2を縮尺16へ寄せ、番号だけ強調し、seqごとに再反応する", () => {
  const same = [points[0]!, { ...points[1]!, lat: points[0]!.lat, lon: points[0]!.lon }];
  const setView = vi.spyOn(L.Map.prototype, "setView");
  const { container, rerender } = render(<PlanMap points={same} showRoute={false} focus={{ no: 2, seq: 1 }} />);
  expect(setView).toHaveBeenLastCalledWith([same[1]!.lat, same[1]!.lon], 16, expect.anything());
  expect(container.querySelector(".plan-pin.is-active .is-selected")).toHaveTextContent("2");
  setView.mockClear();
  rerender(<PlanMap points={same} showRoute={false} focus={{ no: 2, seq: 2 }} />);
  expect(setView).toHaveBeenCalledTimes(1);
  expect(container.querySelector(".plan-pin-pulse-0 .is-selected")).toHaveTextContent("2");
});

it("近接する別座標の2へ、分離する縮尺まで寄せる", () => {
  const near = [points[0]!, { ...points[1]!, lon: points[0]!.lon + 0.001 }];
  const setView = vi.spyOn(L.Map.prototype, "setView");
  vi.spyOn(L.Map.prototype, "project").mockImplementation(function (value, zoom) {
    const coord = L.latLng(value);
    return L.point((coord.lng - 140) * (zoom! >= 17 ? 40000 : 10000), 0);
  });
  render(<PlanMap points={near} showRoute={false} focus={{ no: 2, seq: 1 }} />);
  expect(setView).toHaveBeenLastCalledWith([near[1]!.lat, near[1]!.lon], 17, expect.anything());
});

// 見た目30pxのまま、触れる範囲を44pxにする。重ねた札は中心の真ん中で当たりを分ける。
it("番号ピンの当たり判定を44px四方に広げ、重ねた札では隣との境で分ける", () => {
  const css = readFileSync(path.resolve(__dirname, "../../styles/plan.css"), "utf8");
  expect(css).toMatch(/\.plan-pin-number::before \{[^}]*inset: -9px/);
  expect(css).toMatch(/:not\(:only-child\)::before \{ left: 4px; right: 4px; \}/);
  expect(css).toMatch(/:first-child::before \{ left: -9px; \}/);
  expect(css).toMatch(/:last-child::before \{ right: -9px; \}/);
  // 見た目は30pxのまま。
  expect(css).toMatch(/--pin-size: 30px/);
});

// まとめた札は番号ごとに Tab で止まり、Enter/Space で選べる。作り直してもフォーカスが残る。
it("まとめた札は番号ごとに操作でき、縮尺の変更でフォーカスが同じ番号に残る", () => {
  let scale = 1;
  const original = L.Map.prototype.latLngToContainerPoint;
  const spy = vi.spyOn(L.Map.prototype, "latLngToContainerPoint").mockImplementation(function (this: L.Map, value) {
    const coord = L.latLng(value);
    if (coord.lat === 39) return L.point((coord.lng - 140) * 1000 * scale, 0);
    return original.call(this, value);
  });
  const onSelect = vi.fn();
  const { container } = render(<PlanMap points={points} onSelect={onSelect} showRoute={false} />);
  const numbers = container.querySelectorAll<HTMLElement>(".plan-pin-number");
  expect([...numbers].map((n) => n.getAttribute("aria-label"))).toEqual(["1 地点1", "2 地点2", "3 地点3"]);
  for (const n of numbers) {
    expect(n).toHaveAttribute("tabindex", "0");
    expect(n).toHaveAttribute("role", "button");
  }
  expect(container.querySelector(".plan-pin")).not.toHaveAttribute("tabindex");
  numbers[1]!.focus();
  fireEvent.keyDown(numbers[1]!, { key: "Enter" });
  fireEvent.keyDown(numbers[2]!, { key: " " });
  expect(onSelect.mock.calls).toEqual([[2], [3]]);
  // ズームで作り直しても、フォーカスは同じ番号の札に戻る（離れて単独になった札はピン本体）。
  scale = 10;
  numbers[1]!.focus();
  act(() => {
    (spy.mock.contexts[spy.mock.contexts.length - 1] as L.Map).fire("zoomend");
  });
  expect(document.activeElement).toHaveAttribute("aria-label", "2 地点2");
  scale = 1;
  act(() => {
    (spy.mock.contexts[spy.mock.contexts.length - 1] as L.Map).fire("resize");
  });
  expect(document.activeElement).toHaveAttribute("aria-label", "2 地点2");
  expect((document.activeElement as HTMLElement).dataset.no).toBe("2");
});

// 背景（国土地理院の代替も）が読めないとき、一覧は使えると伝えて再試行できる。
it("代替の地図タイルも読めないとき、案内と「もう一度」を出す", () => {
  vi.useFakeTimers();
  try {
    const layers: L.Layer[] = [];
    const add = L.Map.prototype.addLayer;
    vi.spyOn(L.Map.prototype, "addLayer").mockImplementation(function (this: L.Map, layer: L.Layer) {
      layers.push(layer);
      return add.call(this, layer);
    });
    const { container } = render(<PlanMap points={points} showRoute={false} />);
    const tiles = layers.find((l) => l instanceof L.TileLayer) as L.TileLayer;
    const redraw = vi.spyOn(tiles, "redraw");
    act(() => {
      tiles.fire("tileerror");
      tiles.fire("tileerror");
    });
    expect(screen.queryByRole("status")).toBeNull();
    act(() => {
      vi.advanceTimersByTime(1600);
    });
    const note = screen.getByRole("status");
    expect(note).toHaveTextContent("地図を読み込めません。行程の一覧は使えます");
    expect(container.querySelectorAll(".plan-pin").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "もう一度" }));
    expect(redraw).toHaveBeenCalled();
    expect(screen.queryByRole("status")).toBeNull();
    // 1枚でも読めれば出さない。
    act(() => {
      tiles.fire("tileerror");
      tiles.fire("tileload");
      vi.advanceTimersByTime(1600);
    });
    expect(screen.queryByRole("status")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

// 遠い出発地が表示範囲から外れたら、全体を表示する操作を出す。
it("出発地が範囲から外れているとき「出発地を含めて全体を表示」で全体に合わせ、押したら消す", () => {
  vi.spyOn(L.Map.prototype, "getBoundsZoom").mockReturnValue(6);
  const fit = vi.spyOn(L.Map.prototype, "fitBounds");
  render(<PlanMap points={points} origin={{ lat: 35, lon: 135 }} showRoute={false} />);
  fit.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "出発地を含めて全体を表示" }));
  const bounds = fit.mock.calls[0]![0] as L.LatLngBounds;
  expect(bounds.contains([35, 135])).toBe(true);
  expect(bounds.contains([39, 140.02])).toBe(true);
  expect(screen.queryByRole("button", { name: "出発地を含めて全体を表示" })).toBeNull();
});

it("出発地が範囲に入っているときは全体表示の操作を出さない", () => {
  vi.spyOn(L.Map.prototype, "getBoundsZoom").mockReturnValue(12);
  render(<PlanMap points={points} origin={{ lat: 39.01, lon: 140.0 }} showRoute={false} />);
  expect(screen.queryByRole("button", { name: "出発地を含めて全体を表示" })).toBeNull();
});
