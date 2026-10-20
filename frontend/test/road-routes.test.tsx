// 設計書 2026-10-20 §5：自動検索と手段ごとのキャッシュ。
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useRouteSearch } from "../src/app/lib/useRouteSearch";
import { postRoute } from "../src/app/lib/route";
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
