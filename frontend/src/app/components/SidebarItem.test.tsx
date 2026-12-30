import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SidebarItem } from "./SidebarItem";
import { setCurrentLang } from "../lib/i18n";

function show() {
  setCurrentLang("en");
  const onRename = vi.fn().mockResolvedValue(undefined);
  render(
    <SidebarItem
      title="Old title"
      busy={false}
      testId="item"
      onOpen={() => {}}
      onRename={onRename}
      onDelete={async () => {}}
    >
      preview
    </SidebarItem>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Menu for Old title" }));
  return onRename;
}
function edit() {
  fireEvent.click(screen.getByRole("menuitem", { name: /Rename/i }));
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "New title" } });
  return input;
}
it.each([{ isComposing: true }, { keyCode: 229 }])("ignores composing Enter %j", (composition) => {
  const rename = show();
  const input = edit();
  fireEvent.keyDown(input, { key: "Enter", ...composition });
  expect(input).toHaveFocus();
  expect(rename).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(rename).toHaveBeenCalledWith("New title");
});
it.each([false, true])("handles Escape without closing the parent drawer (editing=%s)", (editing) => {
  const rename = show();
  const target = editing ? edit() : screen.getByRole("menu");
  const parentEscape = vi.fn();
  document.addEventListener("keydown", parentEscape);
  try {
    fireEvent.keyDown(target, { key: "Escape" });
    expect(parentEscape).not.toHaveBeenCalled();
    expect(screen.queryByRole("menu")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(rename).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Menu for Old title" })).toHaveFocus();
  } finally {
    document.removeEventListener("keydown", parentEscape);
  }
});
