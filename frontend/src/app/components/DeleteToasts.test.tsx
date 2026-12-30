import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DeleteToasts } from "./DeleteToasts";
import { clearToasts, showDeleted, showNotice } from "../lib/toasts";
import { setCurrentLang } from "../lib/i18n";

beforeEach(clearToasts);
afterEach(() => vi.useRealTimers());
it("削除通知は8秒間表示し、元に戻す操作で復元する", async () => {
  vi.useFakeTimers();
  setCurrentLang("ja");
  render(<DeleteToasts />);
  const undo = vi.fn().mockResolvedValue(undefined);
  act(() => showDeleted(undo));
  expect(screen.getByRole("status")).toHaveTextContent("削除しました");
  act(() => {
    vi.advanceTimersByTime(7999);
  });
  expect(screen.getByRole("button", { name: "元に戻す" })).toHaveClass("min-h-11");
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "元に戻す" })));
  expect(undo).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("status")).toBeNull();
  act(() => showDeleted(undo));
  act(() => {
    vi.advanceTimersByTime(8000);
  });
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
  act(() => {
    vi.advanceTimersByTime(10000);
  });
  expect(screen.getByRole("status")).toBeInTheDocument();
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "元に戻す" })));
  expect(undo).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("status")).toBeNull();
});
it("外枠は左右16pxを残した全幅で、中身が最大幅28rem・横1行で並び、入力欄の上に出る", () => {
  setCurrentLang("ja");
  const { baseElement } = render(<DeleteToasts />);
  act(() => showDeleted(vi.fn().mockResolvedValue(undefined)));
  const toast = screen.getByRole("status");
  expect(toast).toHaveClass("w-full", "justify-between");
  const slot = toast.parentElement!;
  expect(slot).toHaveClass("w-full", "max-w-[28rem]");
  const frame = slot.parentElement!;
  expect(frame).toHaveClass("fixed", "inset-x-4", "bottom-28");
  expect(frame.className).not.toMatch(/\bw-auto\b|\bmx-auto\b/);
  expect(baseElement.contains(frame)).toBe(true);
});
it("お知らせは元に戻す操作なしで、8秒で消える", () => {
  vi.useFakeTimers();
  setCurrentLang("ja");
  render(<DeleteToasts />);
  act(() => showNotice("chat.conversation_missing"));
  expect(screen.getByRole("status")).toHaveTextContent("その相談は見つかりませんでした。最新の相談を開きました");
  expect(screen.queryByRole("button", { name: "元に戻す" })).toBeNull();
  act(() => {
    vi.advanceTimersByTime(8000);
  });
  expect(screen.queryByRole("status")).toBeNull();
});
