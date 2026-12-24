import { screen } from "@testing-library/react";

export function getChatInput() {
  return screen.getByTestId("chat-input");
}

export function getChatSend() {
  return screen.getByTestId("chat-send");
}
