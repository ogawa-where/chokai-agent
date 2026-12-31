import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as L from "leaflet";
import PlanMap from "./PlanMap";

vi.mock("../lib/basemap", () => ({ webglAvailable: () => false }));
vi.mock("../lib/mapAttribution", () => ({ installMapAttribution: () => () => {} }));
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
const points = [{ no: 1, lat: 39, lon: 140, title: "地点", label: "体験" }];
function mockGeo() {
  let success: PositionCallback;
  let error: PositionErrorCallback;
  const watchPosition = vi.fn((ok: PositionCallback, fail: PositionErrorCallback) => {
    success = ok;
    error = fail;
    return 42;
  });
  const clearWatch = vi.fn();
  vi.stubGlobal("navigator", { geolocation: { watchPosition, clearWatch } });
  return {
    watchPosition,
    clearWatch,
    success: () =>
      act(() => success({ coords: { latitude: 35, longitude: 135, accuracy: 30 } } as GeolocationPosition)),
    fail: () => act(() => error({ code: 1 } as GeolocationPositionError)),
  };
}
it("トグルで点と精度円を表示し、手で押したときは最初だけ現在地へ寄せ、オフで監視を止める。位置を送信しない", () => {
  const geo = mockGeo();
  vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const fit = vi.spyOn(L.Map.prototype, "setView");
  const circle = vi.spyOn(L.Circle.prototype, "onAdd");
  const dot = vi.spyOn(L.CircleMarker.prototype, "onAdd");
  const { container, unmount } = render(<PlanMap points={points} />);
  const button = screen.getByRole("button", { name: "現在地を表示" });
  expect(button.parentElement).toHaveClass("leaflet-control-zoom");
  expect(button).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(button);
  expect(geo.watchPosition).toHaveBeenCalledWith(expect.any(Function), expect.any(Function), {
    enableHighAccuracy: true,
    maximumAge: 10000,
    timeout: 10000,
  });
  fit.mockClear();
  geo.success();
  expect(circle).toHaveBeenCalled();
  expect(circle.mock.instances[0]!.options.radius).toBe(30);
  expect(dot).toHaveBeenCalled();
  // 見えている・いないに関わらず現在地へ寄せる（ズーム 15 以上）。2 回目の位置更新では動かさない
  expect(fit).toHaveBeenCalledTimes(1);
  expect(L.latLng(fit.mock.calls[0]![0]).equals(L.latLng(35, 135))).toBe(true);
  expect(fit.mock.calls[0]![1]).toBeGreaterThanOrEqual(15);
  expect(fit.mock.calls[0]![2]).toMatchObject({ animate: false });
  geo.success();
  expect(fit).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "現在地を隠す" }));
  expect(geo.clearWatch).toHaveBeenCalledWith(42);
  expect(container.querySelectorAll(".leaflet-overlay-pane path")).toHaveLength(0);
  expect(fetch).not.toHaveBeenCalled();
  unmount();
});
it("自動オン、手動オフは再描画後も維持し、アンマウントでも監視を止める", () => {
  const geo = mockGeo();
  const { rerender, unmount } = render(<PlanMap points={points} autoLocate />);
  expect(screen.getByRole("button", { name: "現在地を隠す" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "現在地を隠す" }));
  rerender(<PlanMap points={[...points]} autoLocate />);
  expect(geo.watchPosition).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "現在地を表示" }));
  unmount();
  expect(geo.clearWatch).toHaveBeenCalledTimes(2);
});
it("手動の拒否だけ一行通知してオフに戻し、5秒で消す", () => {
  vi.useFakeTimers();
  const geo = mockGeo();
  render(<PlanMap points={points} />);
  fireEvent.click(screen.getByRole("button", { name: "現在地を表示" }));
  geo.fail();
  expect(screen.getByRole("status")).toHaveTextContent("現在地を取得できませんでした（位置情報の許可を確認）");
  expect(screen.getByRole("button", { name: "現在地を表示" })).toHaveAttribute("aria-pressed", "false");
  expect(geo.clearWatch).toHaveBeenCalledWith(42);
  act(() => {
    vi.advanceTimersByTime(5000);
  });
  expect(screen.queryByRole("status")).toBeNull();
});
it("自動オンの取得失敗は静かにオフにする", () => {
  const geo = mockGeo();
  render(<PlanMap points={points} autoLocate />);
  geo.fail();
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("button", { name: "現在地を表示" })).toHaveAttribute("aria-pressed", "false");
});
