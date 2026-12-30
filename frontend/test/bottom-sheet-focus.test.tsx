import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BottomSheet } from "../src/app/components/BottomSheet";

it("親の再描画ではフォーカスを動かさず最新の閉じる処理を呼ぶ", () => {
  const oldClose = vi.fn();
  const close = vi.fn();
  const trigger = document.createElement("button");
  document.body.append(trigger);
  trigger.focus();
  const content = <input aria-label="入力" />;
  const view = render(
    <BottomSheet open title="題" onClose={oldClose}>
      {content}
    </BottomSheet>,
  );
  const input = screen.getByRole("textbox");
  input.focus();
  view.rerender(
    <BottomSheet open title="題" onClose={close}>
      {content}
    </BottomSheet>,
  );
  expect(input).toHaveFocus();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).toHaveBeenCalledOnce();
  expect(oldClose).not.toHaveBeenCalled();
  view.unmount();
  expect(trigger).toHaveFocus();
  trigger.remove();
});
