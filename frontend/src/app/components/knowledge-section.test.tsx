import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AssistantAnswer } from "./AssistantAnswer";

afterEach(() => vi.unstubAllGlobals());

it("opens the cited section in the shared sheet and retries a failed request", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce({ ok: false }).mockResolvedValueOnce({ ok: true, json: async () => ({ heading: "湧水 > 丸池様", text: "資料の段落です。" }) });
  vi.stubGlobal("fetch", fetcher);
  render(<AssistantAnswer>{"案内です。（出典: 06_水環境.md > 湧水 > 丸池様）"}</AssistantAnswer>);
  fireEvent.click(screen.getByRole("button", { name: "06編 水環境 > 丸池様" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "もう一度" }));
  await waitFor(() => expect(screen.getByRole("dialog").textContent).toContain("資料の段落です。"));
  expect(fetcher.mock.calls[1][0]).toContain("/knowledge/section?");
  expect(fetcher.mock.calls[1][1].credentials).toBe("include");
});
