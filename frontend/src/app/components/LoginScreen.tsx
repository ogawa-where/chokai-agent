// 入力は12px、主ボタンは丸く揃える。
// ログインの画面（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1・§3.3）。
//
// 呼び名をそのまま送り、照合はサーバで行う。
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
  const [name, setName] = useState("");
  const [passwordRequired, setPasswordRequired] = useState(false);
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);

  const valid = name.trim().length > 0;

  const submit = async () => {
    if (inFlight.current || !valid) return;
    inFlight.current = true;
    setPending(true);
    setError(null);
    try {
      const user = await login(name, passwordRequired ? password : undefined);
      onLoggedIn(user);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        const detail = e.detail as { detail?: { code?: string } };
        if (detail?.detail?.code === "password_required") setPasswordRequired(true);
      }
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
        <h1 className="text-foreground font-bold" style={{ fontSize: "24px" }}>
          {t("login.title")}
        </h1>
        {notice && (
          <p role="status" className="text-foreground" style={{ fontSize: "14px" }}>
            {notice}
          </p>
        )}
        <label className="flex flex-col gap-2">
          <span className="text-foreground" style={{ fontSize: "14px" }}>
            {t("login.name")}
          </span>
          <input
            type="text"
            value={name}
            onChange={(e) => { setName(e.target.value); setPasswordRequired(false); setPassword(""); setError(null); }}
            disabled={pending}
            autoComplete="nickname"
            autoCorrect="off"
            spellCheck={false}
            className="input-pill disabled:opacity-60"
            style={{ fontSize: "16px" }}
          />
        </label>
        {passwordRequired && <label className="flex flex-col gap-2">
          <span>{t("login.password")}</span>
          <input type="password" autoComplete="current-password" autoFocus value={password}
            onChange={(e) => setPassword(e.target.value)} disabled={pending} className="input-pill min-h-11" />
        </label>}
        {error && (
          <p role="alert" className="text-destructive" style={{ fontSize: "14px" }}>
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={pending || !valid}
          className="min-h-11 rounded-full bg-primary text-primary-foreground px-4 py-3 disabled:bg-[var(--primary-disabled)] disabled:text-[var(--primary-disabled-foreground)] disabled:border disabled:border-[var(--primary-disabled-border)] disabled:opacity-100"
          style={{ fontSize: "16px" }}
        >
          <span role={pending ? "status" : undefined}>{t(pending ? "login.pending" : "login.submit")}</span>
        </button>
        <a
          href="/register"
          onClick={(e) => {
            e.preventDefault();
            onRegister();
          }}
          className="plan-chip self-center inline-flex items-center px-4"
          style={{ fontSize: "14px", minHeight: "44px" }}
        >
          {t("login.to_register")}
        </a>
      </form>
    </div>
  );
}
