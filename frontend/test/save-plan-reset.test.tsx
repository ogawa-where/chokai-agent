import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useSavePlan } from "../src/app/lib/useSavePlan";

it("F7: 登録済みの状態は reset で idle に戻り、登録し直せる", async () => {
  const savePlan = vi.fn().mockResolvedValue({ duplicate: false });
  const { result } = renderHook(() => useSavePlan(1, 5, savePlan, undefined, { current: true }, vi.fn()));
  await act(async () => { result.current.handleSave(); });
  expect(result.current.saveState).toBe("saved");
  act(() => result.current.reset());
  expect(result.current.saveState).toBe("idle");
  await act(async () => { result.current.handleSave(); });
  expect(savePlan).toHaveBeenCalledTimes(2);
});
