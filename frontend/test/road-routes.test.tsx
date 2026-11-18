// 設計書 2026-10-20 §5：自動検索と手段ごとのキャッシュ。
import { act, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useRouteSearch } from "../src/app/lib/useRouteSearch";
import type { RoutePayload } from "../src/app/lib/plan";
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
it("地点変更後の snapshot で再取得し、手段ごとのキャッシュを使う", async () => {
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin: null, error: null });
  const { result, rerender } = renderHook(({ id }) => useRouteSearch(5, id), { initialProps: { id: 42 } });
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(1));
  act(() => result.current.setProfile("foot"));
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(2));
  act(() => result.current.setProfile("driving"));
  expect(postRoute).toHaveBeenCalledTimes(2);
  rerender({ id: 43 });
  await waitFor(() => expect(postRoute).toHaveBeenLastCalledWith(5, 43, null, undefined, "driving", "auto"));
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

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

it.each(["reject", "error", "error_code"])("失敗した要求は再表示で取り直す: %s", async (failure) => {
  const mock = vi.mocked(postRoute);
  if (failure === "reject") mock.mockRejectedValueOnce(new Error("offline"));
  else mock.mockResolvedValueOnce({ legs: [], origin: null, error: failure === "error" ? "failed" : null, ...(failure === "error_code" ? { error_code: "failed" } : {}) });
  mock.mockResolvedValue({ legs: [], origin: null, error: null });
  const first = renderHook(() => useRouteSearch(50, 420));
  await waitFor(() => expect(first.result.current.autoRoute).not.toBeNull());
  first.unmount();
  const second = renderHook(() => useRouteSearch(50, 420));
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(second.result.current.error).toBeNull());
});
