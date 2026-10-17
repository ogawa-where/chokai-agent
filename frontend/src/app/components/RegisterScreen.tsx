// 新規登録の画面（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1・§3.3）。
//
// ユーザー名（1〜40文字。前後の空白は除く）だけを入れる。氏名・連絡先の欄は作らない。
// 送信中はボタンを無効にし、2回押しても2ユーザー作らない（計画2 Review Focus 5）。
import { useRef, useState } from "react";

import { authErrorMessage, register, type User } from "../lib/auth";

const MAX_NAME = 40;

export function RegisterScreen({
  onRegistered,
  onLogin,
}: {
  onRegistered: (user: User) => void;
  onLogin: () => void;
}) {
  const [name, setName] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // state の更新は次の描画まで見えないので、同じ tick の2回目のクリックは ref で止める。
  const inFlight = useRef(false);

  const trimmed = name.trim();
  const valid = trimmed.length >= 1 && trimmed.length <= MAX_NAME;

  const submit = async () => {
    if (inFlight.current || !valid) return;
    inFlight.current = true;
    setPending(true);
    setError(null);
    try {
      const user = await register(trimmed);
      onRegistered(user);
    } catch (e) {
      setError(authErrorMessage(e));
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto bg-background px-5">
      <form
        className="mx-auto flex min-h-full w-full max-w-[400px] flex-col justify-center gap-4 py-10"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <h1 className="text-foreground" style={{ fontSize: "24px" }}>
          はじめての方
        </h1>
        <p className="text-muted-foreground leading-relaxed" style={{ fontSize: "14px" }}>
          ユーザー名を入れると、ログイン ID が発行されます。
        </p>
        <label className="flex flex-col gap-2">
          <span className="text-foreground" style={{ fontSize: "14px" }}>
            ユーザー名
          </span>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={pending}
            maxLength={MAX_NAME}
            autoComplete="nickname"
            className="input-pill disabled:opacity-60"
            style={{ fontSize: "16px" }}
          />
        </label>
        <p className="text-muted-foreground" style={{ fontSize: "12px" }}>
          会話とプランは研究のために保存します
        </p>
        {error && (
          <p role="alert" className="text-destructive" style={{ fontSize: "13px" }}>
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={pending || !valid}
          className="rounded-full bg-surface-dark text-on-dark px-4 py-3 disabled:opacity-30"
          style={{ fontSize: "15px" }}
        >
          登録する
        </button>
        <a
          href="/login"
          onClick={(e) => {
            e.preventDefault();
            onLogin();
          }}
          className="self-center inline-flex items-center py-2 text-muted-foreground underline"
          style={{ fontSize: "13px", minHeight: "44px" }}
        >
          ログイン ID をお持ちの方
        </a>
      </form>
    </div>
  );
}
