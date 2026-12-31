import { afterEach, expect, it, vi } from "vitest";
import { installPreloadRecovery } from "../src/app/lib/preloadRecovery";

afterEach(() => {
  sessionStorage.clear();
  vi.restoreAllMocks();
});
it("複数回のイベントや再登録でも再読み込みはセッションで一度だけ", () => {
  const reload = vi.fn();
  let remove = installPreloadRecovery(reload);
  window.dispatchEvent(new Event("vite:preloadError", { cancelable: true }));
  remove();
  remove = installPreloadRecovery(reload);
  window.dispatchEvent(new Event("vite:preloadError", { cancelable: true }));
  expect(reload).toHaveBeenCalledOnce();
  remove();
});
it("ストレージが使えない場合は例外を外へ出さず再読み込みしない", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  const reload = vi.fn();
  const remove = installPreloadRecovery(reload);
  const event = new Event("vite:preloadError", { cancelable: true });
  window.dispatchEvent(event);
  expect(reload).not.toHaveBeenCalled();
  expect(event.defaultPrevented).toBe(false);
  remove();
});
