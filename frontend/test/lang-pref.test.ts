// 言語の選び直しは「利用者が最後に選んだものが勝つ」（ログイン前に選んだ EN がログインで日本語に戻らない）。
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { readStoredLang, reconcileLang, rememberLang } from "../src/app/lib/langPref";

beforeEach(() => localStorage.clear());
afterEach(() => vi.restoreAllMocks());

it("ログイン前に選んだ言語は、サーバの言語より優先してサーバへ送る", async () => {
  rememberLang("en", true);
  const send = vi.fn().mockResolvedValue(undefined);
  expect(reconcileLang("ja", send)).toBe("en");
  expect(send).toHaveBeenCalledWith("en");
  await Promise.resolve();
  await Promise.resolve();
  // 送れたあとは pending が消え、次はサーバの値が勝つ（別の端末で選んだ言語に追いつく）
  expect(reconcileLang("ja", send)).toBe("ja");
  expect(readStoredLang()).toBe("ja");
});

it("選択が無ければサーバの言語を使い、端末にも写す（ログアウト後・再読み込み後の初期言語になる）", () => {
  const send = vi.fn();
  expect(reconcileLang("en", send)).toBe("en");
  expect(send).not.toHaveBeenCalled();
  expect(readStoredLang()).toBe("en");
});

it("送れなかったときは pending のまま残して次の機会に送る", async () => {
  rememberLang("en", true);
  const send = vi.fn().mockRejectedValue(new Error("offline"));
  expect(reconcileLang("ja", send)).toBe("en");
  await Promise.resolve();
  await Promise.resolve();
  expect(reconcileLang("ja", vi.fn().mockResolvedValue(undefined))).toBe("en");
});

it("端末の記憶が使えなくても動く", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  expect(readStoredLang()).toBeNull();
  expect(reconcileLang("en", vi.fn())).toBe("en");
  expect(() => rememberLang("ja", true)).not.toThrow();
});

it("登録・ログアウトで未送信の印を消せば、同じ端末で入る別の利用者の言語を上書きしない", () => {
  rememberLang("ja", true); // 登録した利用者の選択（サーバにはもう同じ値がある）
  rememberLang("ja", false); // App が登録直後・ログアウト後に呼ぶ
  const send = vi.fn();
  expect(reconcileLang("en", send)).toBe("en"); // 別の利用者のサーバの値が勝つ
  expect(send).not.toHaveBeenCalled();
});
