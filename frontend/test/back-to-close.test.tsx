import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useBackToClose } from "../src/app/lib/useBackToClose";

afterEach(() => vi.restoreAllMocks());

it("開くと履歴を一つ積み、通常の閉じ方とアンマウントで一度だけ戻る", () => {
  const before = history.length;
  const push = vi.spyOn(history, "pushState");
  const back = vi.spyOn(history, "back").mockImplementation(() => {});
  const hook = renderHook(() => useBackToClose(vi.fn()));
  expect(history.length).toBe(before + 1);
  expect(push).toHaveBeenCalledWith(expect.objectContaining({ planSheet: true }), "");
  hook.unmount();
  expect(back).toHaveBeenCalledTimes(1);
});

it("戻るで閉じたときは history.back を重ねない", () => {
  const close = vi.fn();
  const back = vi.spyOn(history, "back").mockImplementation(() => {});
  const hook = renderHook(() => useBackToClose(close));
  void act(() => window.dispatchEvent(new PopStateEvent("popstate")));
  expect(close).toHaveBeenCalledTimes(1);
  hook.unmount();
  expect(back).not.toHaveBeenCalled();
});

it("別の履歴が先頭ならアンマウントで戻さない", () => {
  const back = vi.spyOn(history, "back").mockImplementation(() => {});
  const hook = renderHook(() => useBackToClose(vi.fn()));
  history.pushState({ other: true }, "");
  hook.unmount();
  expect(back).not.toHaveBeenCalled();
});
