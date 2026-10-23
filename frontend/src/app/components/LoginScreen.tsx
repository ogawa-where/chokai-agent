// 入力は10px、主要ボタンは苔色、選択肢は6pxの角丸で揃える。
// ログインの画面（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1・§3.3）。
//
// ログイン ID だけを入れる（パスワードは無い）。小文字・全角・空白混じりでも通すため、
// 送る前に normalizeLoginId で整える（lib/auth.ts の login が行う。計画2 Review Focus 2）。
import { useRef, useState } from "react";

import { ApiError } from "../lib/api";
import { authErrorMessage, login, type Me } from "../lib/auth";
import { useLang } from "../lib/i18n";

export function LoginScreen({
  notice = null,
  onLoggedIn,
  onRegister,
}: {
  /** 上に出す1行（セッション切れで戻ってきたとき）。App が /login を離れたら消す。 */
  notice?: string | null;
  onLoggedIn: (user: Me) => void;
  onRegister: () => void;
}) {
  const { t } = useLang();
  const [loginId, setLoginId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);

  const valid = loginId.trim().length > 0;

  const submit = async () => {
    if (inFlight.current || !valid) return;
    inFlight.current = true;
    setPending(true);
    setError(null);
    try {
      const user = await login(loginId);
      onLoggedIn(user);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 404 ? t("login.not_found") : authErrorMessage(e),
      );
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
          {t("login.title")}
        </h1>
        {notice && (
          <p role="status" className="text-foreground" style={{ fontSize: "14px" }}>
            {notice}
          </p>
        )}
        <label className="flex flex-col gap-2">
          <span className="text-foreground" style={{ fontSize: "14px" }}>
            {t("login.id")}
          </span>
          <input
            type="text"
            value={loginId}
            onChange={(e) => setLoginId(e.target.value)}
            disabled={pending}
            autoComplete="username"
            autoCapitalize="characters"
            autoCorrect="off"
            spellCheck={false}
            placeholder="K7M2P9QX"
            className="input-pill disabled:opacity-60"
            style={{ fontSize: "16px", letterSpacing: "0.08em" }}
          />
        </label>
        {error && (
          <p role="alert" className="text-destructive" style={{ fontSize: "14px" }}>
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={pending || !valid}
          className="rounded-lg bg-primary text-primary-foreground px-4 py-3 disabled:bg-[var(--primary-disabled)] disabled:text-[var(--primary-disabled-foreground)] disabled:border disabled:border-[var(--primary-disabled-border)] disabled:opacity-100"
          style={{ fontSize: "16px" }}
        >
          {t("login.submit")}
        </button>
        <a
          href="/register"
          onClick={(e) => {
            e.preventDefault();
            onRegister();
          }}
          className="self-center inline-flex items-center text-muted-foreground underline"
          style={{ fontSize: "14px", minHeight: "44px" }}
        >
          {t("login.to_register")}
        </a>
      </form>
    </div>
  );
}
