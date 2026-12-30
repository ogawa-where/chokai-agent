import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { AuthError } from "../src/app/lib/auth";
import * as conversations from "../src/app/lib/conversations";
import { useProposalList } from "../src/app/lib/useProposalList";

afterEach(() => vi.restoreAllMocks());

it("onAuthError が描画のたびに作り直されても取り直さず、401 のときは最新の onAuthError を呼ぶ", async () => {
  let reject!: (e: unknown) => void;
  const get = vi.spyOn(conversations, "getProposals").mockImplementation(
    () =>
      new Promise((_ok, ng) => {
        reject = ng;
      }),
  );
  const first = vi.fn();
  const latest = vi.fn();
  const { rerender } = renderHook(({ cb }) => useProposalList(5, 9, 2, cb), { initialProps: { cb: first } });
  rerender({ cb: latest });
  expect(get).toHaveBeenCalledTimes(1);
  reject(new AuthError());
  await waitFor(() => expect(latest).toHaveBeenCalledTimes(1));
  expect(first).not.toHaveBeenCalled();
});
