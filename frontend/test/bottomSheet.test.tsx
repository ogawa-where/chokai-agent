// シートの Tab は見えている操作だけを巡る。
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BottomSheet } from "../src/app/components/BottomSheet";
import { LangProvider } from "../src/app/lib/i18n";

it("閉じた折りたたみの中（入れ子の summary・リンク）と hidden は Tab の対象にしない", () => {
  render(
    <LangProvider initial="ja">
      <BottomSheet open title="注意" onClose={vi.fn()}>
        <details>
          <summary>当日の注意</summary>
          <details>
            <summary>理由</summary>
            <a href="https://example.com">公式</a>
          </details>
        </details>
        <div hidden>
          <button type="button">外す</button>
        </div>
      </BottomSheet>
    </LangProvider>,
  );
  const outer = screen.getByText("当日の注意");
  const dialog = screen.getByRole("dialog");
  const buttons = Array.from(dialog.querySelectorAll("button"));
  const first = buttons.find((b) => !b.closest("[hidden]"))!;
  first.focus();
  fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
  expect(document.activeElement).toBe(outer);
  outer.focus();
  fireEvent.keyDown(document, { key: "Tab" });
  expect(document.activeElement).toBe(first);
});

describe("BottomSheet focus does not scroll the conversation behind it", () => {
  it("focuses the sheet and returns focus with preventScroll", () => {
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    const opener = document.createElement("button");
    document.body.appendChild(opener);
    opener.focus();
    focus.mockClear();
    const { rerender } = render(
      <LangProvider initial="ja">
        <BottomSheet open title="時間を選ぶ" onClose={() => {}}>
          <p>x</p>
        </BottomSheet>
      </LangProvider>,
    );
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    focus.mockClear();
    rerender(
      <LangProvider initial="ja">
        <BottomSheet open={false} title="時間を選ぶ" onClose={() => {}}>
          <p>x</p>
        </BottomSheet>
      </LangProvider>,
    );
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    expect(focus.mock.instances.at(-1)).toBe(opener);
    opener.remove();
  });
});

it("textarea も Tab の巡回に入る（末尾の textarea から Tab で先頭へ戻る）", () => {
  render(
    <LangProvider initial="ja">
      <BottomSheet open title="入力" onClose={vi.fn()}>
        <button type="button">最初</button>
        <textarea aria-label="メモ" />
      </BottomSheet>
    </LangProvider>,
  );
  const first = screen.getByRole("button", { name: "閉じる" });
  const area = screen.getByLabelText("メモ");
  area.focus();
  fireEvent.keyDown(document, { key: "Tab" });
  expect(document.activeElement).toBe(first);
  first.focus();
  fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
  expect(document.activeElement).toBe(area);
});
