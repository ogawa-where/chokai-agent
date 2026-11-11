import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DeleteToasts, showDeleted } from "./DeleteToasts";
import { setCurrentLang } from "../lib/i18n";

afterEach(() => vi.useRealTimers());
it("削除通知は8秒間表示し、元に戻す操作で復元する", async () => {
  vi.useFakeTimers();
  setCurrentLang("ja");
  render(<DeleteToasts />);
  const undo = vi.fn().mockResolvedValue(undefined);
  act(() => showDeleted(undo));
  expect(screen.getByRole("status")).toHaveTextContent("削除しました");
  act(() => vi.advanceTimersByTime(7999));
  expect(screen.getByRole("button", { name: "元に戻す" })).toHaveClass("min-h-11");
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "元に戻す" })));
  expect(undo).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("status")).toBeNull();
  act(() => showDeleted(undo));
  act(() => vi.advanceTimersByTime(8000));
  expect(screen.queryByRole("status")).toBeNull();
  expect(undo).toHaveBeenCalledTimes(1);
});
it("復元に失敗しても再試行できる", async () => {
  vi.useFakeTimers();
  setCurrentLang("ja");
  render(<DeleteToasts />);
  const undo = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue(undefined);
  act(() => showDeleted(undo));
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "元に戻す" })));
  act(() => vi.advanceTimersByTime(10000));
  expect(screen.getByRole("status")).toBeInTheDocument();
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "元に戻す" })));
  expect(undo).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("status")).toBeNull();
});
