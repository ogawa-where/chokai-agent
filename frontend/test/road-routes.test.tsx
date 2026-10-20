// 設計書 2026-10-20 §5：自動検索と手段ごとのキャッシュ。
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useRouteSearch } from "../src/app/lib/useRouteSearch";
import { RouteControls } from "../src/app/components/RouteControls";
import type { LatLon, RouteOrigin, RoutePayload } from "../src/app/lib/plan";
import { getCurrentPosition, getOrigins, postRoute } from "../src/app/lib/route";
vi.mock("../src/app/lib/route", () => ({
  postRoute: vi.fn(),
  getOrigins: vi.fn(),
  getCurrentPosition: vi.fn(),
}));
afterEach(() => vi.resetAllMocks());
it("表示時に既定の徒歩を1回、切り替えと snapshot ごとに検索する", async () => {
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin: null, error: null });
  const { result, rerender } = renderHook(
    ({ id }) => useRouteSearch(5, id, undefined, false),
    { initialProps: { id: 42 } },
  );
  await waitFor(() =>
    expect(postRoute).toHaveBeenCalledWith(5, 42, null, undefined, "foot", "auto"),
  );
  act(() => result.current.setProfile("driving"));
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(2));
  act(() => result.current.setProfile("foot"));
  await waitFor(() => expect(result.current.autoRoute).not.toBeNull());
  expect(postRoute).toHaveBeenCalledTimes(2);
  rerender({ id: 43 });
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(3));
});
it("出発点を保って切り替え、戻すとキャッシュを使う", async () => {
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin: null, error: null });
  const { result } = renderHook(() => useRouteSearch(5, 42));
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(1));
  act(() => result.current.startPicking());
  act(() => result.current.pick({ lat: 39, lon: 140 }));
  await waitFor(() => expect(result.current.busy).toBe(false));
  act(() => result.current.setProfile("foot"));
  await waitFor(() =>
    expect(postRoute).toHaveBeenLastCalledWith(
      5,
      42,
      { lat: 39, lon: 140 },
      { mode: "tap", ref: null },
      "foot",
      "user",
    ),
  );
  await waitFor(() => expect(result.current.busy).toBe(false));
  act(() => result.current.setProfile("driving"));
  expect(postRoute).toHaveBeenCalledTimes(3);
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

function SearchControls() {
  return <RouteControls route={useRouteSearch(5, 42)} />;
}

function expectOriginButtonsEnabled() {
  for (const name of ["現在地から", "地図をタップして選ぶ", "道の駅から"]) {
    expect(screen.getByRole("button", { name })).toBeEnabled();
  }
}

it.each([true, false])("現在地の取得中に手段を変えても完了する（位置あり: %s）", async (available) => {
  const position = deferred<LatLon | null>();
  vi.mocked(getCurrentPosition).mockReturnValue(position.promise);
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin: null, error: null });
  render(<SearchControls />);
  fireEvent.click(screen.getByRole("button", { name: "現在地から" }));
  expect(screen.getByRole("button", { name: "現在地から" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "徒歩" }));
  await act(async () => position.resolve(available ? { lat: 39, lon: 140 } : null));
  await waitFor(expectOriginButtonsEnabled);
  if (!available) {
    expect(screen.getByRole("button", { name: "地図をタップして選ぶ" })).toHaveAttribute("aria-pressed", "true");
    expect(vi.mocked(postRoute).mock.calls.filter((call) => call[5] === "user")).toHaveLength(0);
    return;
  }
  expect(vi.mocked(postRoute).mock.calls.filter((call) => call[5] === "user")).toEqual([
    [5, 42, { lat: 39, lon: 140 }, { mode: "here", ref: null }, "foot", "user"],
  ]);
});

it("道の駅の初回取得中に手段を変えても候補を選べ、最新の手段で検索する", async () => {
  const origins = deferred<RouteOrigin[]>();
  vi.mocked(getOrigins).mockReturnValue(origins.promise);
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin: null, error: null });
  render(<SearchControls />);
  fireEvent.click(screen.getByRole("button", { name: "道の駅から" }));
  expect(screen.getByRole("button", { name: "道の駅から" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "徒歩" }));
  await act(async () => origins.resolve([{ id: "station", kind: "station", label: "道の駅", lat: 39, lon: 140 }]));
  await waitFor(expectOriginButtonsEnabled);
  expect(screen.getByRole("combobox")).toBeEnabled();
  expect(vi.mocked(postRoute).mock.calls.filter((call) => call[5] === "user")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "この道の駅から出す" }));
  await waitFor(expectOriginButtonsEnabled);
  expect(vi.mocked(postRoute).mock.calls.filter((call) => call[5] === "user")).toEqual([
    [5, 42, { lat: 39, lon: 140 }, { mode: "station", ref: "station" }, "foot", "user"],
  ]);
});


it.each([true, false])("同じ snapshot を再マウントしても自動 POST は1回（完了済み: %s）", async (completed) => {
  const response = deferred<RoutePayload>();
  const route: RoutePayload = { legs: [], origin: null, error: null };
  vi.mocked(postRoute).mockReturnValue(response.promise);
  const first = renderHook(() => useRouteSearch(5, 42));
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(1));
  if (completed) await act(async () => response.resolve(route));
  first.unmount();
  const second = renderHook(() => useRouteSearch(5, 42));
  if (!completed) await act(async () => response.resolve(route));
  await waitFor(() => expect(second.result.current.autoRoute).toEqual(route));
  expect(postRoute).toHaveBeenCalledTimes(1);
  expect(postRoute).toHaveBeenCalledWith(5, 42, null, undefined, "driving", "auto");
});

it("新しい snapshot の要求は同じ会話の古いキャッシュだけを破棄する", async () => {
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin: null, error: null });
  const first = renderHook(() => useRouteSearch(5, 42));
  const other = renderHook(() => useRouteSearch(6, 42));
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(2));
  first.unmount();
  other.unmount();
  const newer = renderHook(() => useRouteSearch(5, 43));
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(3));
  newer.unmount();
  const previous = renderHook(() => useRouteSearch(5, 42));
  const retained = renderHook(() => useRouteSearch(6, 42));
  await waitFor(() => expect(previous.result.current.autoRoute).not.toBeNull());
  await waitFor(() => expect(retained.result.current.autoRoute).not.toBeNull());
  expect(postRoute).toHaveBeenCalledTimes(4);
});
