// 入力は12px、主ボタンは丸く揃える。
// ログインの画面。呼び名をそのまま送り、照合はサーバで行う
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
      if (e instanceof ApiError && e.code === "password_required") setPasswordRequired(true);
      setError(e instanceof ApiError && e.status === 404 ? t("login.not_found") : authErrorMessage(e));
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
        <h1 className="text-foreground font-bold" style={{ fontSize: "1.5rem" }}>
          {t("login.title")}
        </h1>
        {notice && (
          <p role="status" className="text-foreground" style={{ fontSize: "0.875rem" }}>
            {notice}
          </p>
        )}
        <label className="flex flex-col gap-2">
          <span className="text-foreground" style={{ fontSize: "0.875rem" }}>
            {t("login.name")}
          </span>
          <input
            type="text"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              setPasswordRequired(false);
              setPassword("");
              setError(null);
            }}
            disabled={pending}
            autoComplete="nickname"
            autoCorrect="off"
            spellCheck={false}
            className="input-pill disabled:opacity-60"
            style={{ fontSize: "1rem" }}
          />
        </label>
        {passwordRequired && <LoginPasswordField password={password} onChange={setPassword} pending={pending} />}
        {error && (
          <p role="alert" className="text-destructive" style={{ fontSize: "0.875rem" }}>
            {error}
          </p>
        )}
        <LoginSubmitRow pending={pending} valid={valid} onOther={onRegister} />
      </form>
    </div>
  );
}

// 合言葉の欄（サーバに求められたときだけ出る）。
function LoginPasswordField({
  password,
  onChange,
  pending,
}: {
  password: string;
  onChange: (value: string) => void;
  pending: boolean;
}): JSX.Element {
  const { t } = useLang();
  return (
    <label className="flex flex-col gap-2">
      <span>{t("login.password")}</span>
      <input
        type="password"
        autoComplete="current-password"
        autoFocus
        value={password}
        onChange={(e) => onChange(e.target.value)}
        disabled={pending}
        className="input-pill min-h-11"
      />
    </label>
  );
}

// 送信ボタンと、もう一方の画面への行き来。
function LoginSubmitRow({
  pending,
  valid,
  onOther,
}: {
  pending: boolean;
  valid: boolean;
  onOther: () => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <>
      <button
        type="submit"
        disabled={pending || !valid}
        className="min-h-11 rounded-full bg-primary text-primary-foreground px-4 py-3 disabled:bg-[var(--primary-disabled)] disabled:text-[var(--primary-disabled-foreground)] disabled:border disabled:border-[var(--primary-disabled-border)] disabled:opacity-100"
        style={{ fontSize: "1rem" }}
      >
        <span role={pending ? "status" : undefined}>{t(pending ? "login.pending" : "login.submit")}</span>
      </button>
      <a
        href="/register"
        onClick={(e) => {
          e.preventDefault();
          onOther();
        }}
        className="plan-chip self-center inline-flex items-center px-4"
        style={{ fontSize: "0.875rem", minHeight: "44px" }}
      >
        {t("login.to_register")}
      </a>
    </>
  );
}
