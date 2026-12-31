// 入力は12px、主ボタンは丸く揃える。
// 新規登録の画面。ユーザー名（1〜40文字。前後の空白は除く）だけを入れる。氏名・連絡先の欄は作らない
// 送信中はボタンを無効にし、2回押しても2ユーザー作らない
import { useRef, useState } from "react";

import { ApiError } from "../lib/api";
import { authErrorMessage, register, type User } from "../lib/auth";
import { useLang } from "../lib/i18n";

const MAX_NAME = 40;

export function RegisterScreen({ onRegistered, onLogin }: { onRegistered: (user: User) => void; onLogin: () => void }) {
  const { t } = useLang();
  const [name, setName] = useState("");
  const [passwordRequired, setPasswordRequired] = useState(false);
  const [password, setPassword] = useState("");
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
      const user = await register(trimmed, passwordRequired ? password : undefined);
      onRegistered(user);
    } catch (e) {
      // 管理者の呼び名は合言葉が要る。ログイン画面と同じく、サーバに言われてから欄を出す。
      if (e instanceof ApiError && e.code === "password_required") setPasswordRequired(true);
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
        <h1 className="text-foreground font-bold" style={{ fontSize: "1.5rem" }}>
          {t("register.title")}
        </h1>
        <p className="text-muted-foreground leading-[1.8]" style={{ fontSize: "0.875rem" }}>
          {t("register.lead")}
        </p>
        <label className="flex flex-col gap-2">
          <span className="text-foreground" style={{ fontSize: "0.875rem" }}>
            {t("register.name")}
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
            maxLength={MAX_NAME}
            autoComplete="nickname"
            className="input-pill disabled:opacity-60"
            style={{ fontSize: "1rem" }}
          />
        </label>
        {passwordRequired && <RegisterPasswordField password={password} onChange={setPassword} pending={pending} />}
        <p className="text-muted-foreground" style={{ fontSize: "0.875rem" }}>
          {t("register.help")}
        </p>
        <p className="text-muted-foreground" style={{ fontSize: "0.875rem" }}>
          {t("register.research")}
        </p>
        {error && (
          <p role="alert" className="text-destructive" style={{ fontSize: "0.875rem" }}>
            {error}
          </p>
        )}
        <RegisterSubmitRow pending={pending} valid={valid} onOther={onLogin} />
      </form>
    </div>
  );
}

// 合言葉の欄（サーバに求められたときだけ出る）。
function RegisterPasswordField({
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
      <span className="text-foreground" style={{ fontSize: "0.875rem" }}>
        {t("login.password")}
      </span>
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
function RegisterSubmitRow({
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
        <span role={pending ? "status" : undefined}>{t(pending ? "register.pending" : "register.submit")}</span>
      </button>
      <a
        href="/login"
        onClick={(e) => {
          e.preventDefault();
          onOther();
        }}
        className="plan-chip self-center inline-flex items-center px-4"
        style={{ fontSize: "0.875rem", minHeight: "44px" }}
      >
        {t("register.to_login")}
      </a>
    </>
  );
}
