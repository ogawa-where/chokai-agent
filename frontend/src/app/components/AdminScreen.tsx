// 管理画面。モデル設定と、画面幅に合わせた利用者一覧。
import { useCallback, useEffect, useRef, useState } from "react";
import { adminCall, type AdminUser, type ModelStatus } from "../lib/admin";
import { AuthError, authErrorMessage, type User } from "../lib/auth";
import { useLang } from "../lib/i18n";

type Confirmation =
  { kind: "role"; user: AdminUser; role: "admin" | "member" } | { kind: "model"; target: "detailed" | "fast" };
const button = "min-h-11 rounded-full border border-border px-4 py-2 disabled:opacity-50";

export function AdminScreen({
  user,
  onBack,
  onAuthError,
  onSelfDemoted,
}: {
  user: User;
  onBack: () => void;
  onAuthError: () => void;
  onSelfDemoted?: () => void;
}) {
  const { t, lang } = useLang();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [me, setMe] = useState<number>();
  const [model, setModel] = useState<ModelStatus>();
  const [filter, setFilter] = useState("");
  const [roleFilter, setRoleFilter] = useState<"all" | "admin" | "member">("all");
  const [elapsed, setElapsed] = useState(0);
  const [limit, setLimit] = useState(50);
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const [confirmation, setConfirmation] = useState<Confirmation>();
  const dialog = useRef<HTMLDialogElement>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const failed = useCallback(
    (e: unknown) => {
      if (!mounted.current) return;
      if (e instanceof AuthError) onAuthError();
      else setError(authErrorMessage(e));
    },
    [onAuthError],
  );
  const refreshUsers = useCallback(async () => {
    const result = await adminCall<{ users: AdminUser[]; me: number }>("/users");
    if (mounted.current) {
      setUsers(result.users);
      setMe(result.me);
    }
  }, []);
  const refreshModel = useCallback(async () => {
    const result = await adminCall<ModelStatus>("/model");
    if (mounted.current) setModel(result);
  }, []);
  useEffect(() => {
    if (!user.is_admin) return;
    void Promise.all([refreshUsers(), refreshModel()]).catch(failed);
  }, [user.is_admin, refreshUsers, refreshModel, failed]);
  useEffect(() => {
    if (!model?.switching) return;
    // 直前の取得が終わってから次を予約し、遅い通信でも重ねない。
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        await refreshModel();
      } catch (e) {
        failed(e);
      }
      if (!cancelled) timer = setTimeout(() => void poll(), 3000);
    };
    timer = setTimeout(() => void poll(), 3000);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [model?.switching, refreshModel, failed]);
  useEffect(() => {
    setElapsed(0);
    if (!model?.switching) return;
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [model?.switching]);
  useEffect(() => {
    if (confirmation) dialog.current?.showModal();
    else dialog.current?.close();
  }, [confirmation]);
  const confirm = async () => {
    if (!confirmation || pending) return;
    setPending(true);
    setError(undefined);
    try {
      if (confirmation.kind === "role") {
        await adminCall(`/users/${confirmation.user.id}/role`, "PUT", { role: confirmation.role });
        await refreshUsers();
        if (confirmation.user.id === me && confirmation.role === "member") {
          onSelfDemoted?.();
          onBack();
        }
      } else {
        await adminCall("/model", "POST", { target: confirmation.target });
        await refreshModel();
      }
      setConfirmation(undefined);
    } catch (e) {
      setConfirmation(undefined);
      failed(e);
    } finally {
      if (mounted.current) setPending(false);
    }
  };
  const date = (value: string | null, full = false) => {
    if (!value) return "—";
    const d = new Date(value);
    return full
      ? `${d.getFullYear()}/${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getDate()).padStart(2, "0")}`
      : `${d.getMonth() + 1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
  };
  const admins = users.filter((u) => u.role === "admin").length;
  const filtered = users.filter(
    (u) =>
      (roleFilter === "all" || u.role === roleFilter) &&
      u.display_name.normalize("NFKC").toLocaleLowerCase().includes(filter.normalize("NFKC").toLocaleLowerCase()),
  );
  const busy = pending || !!model?.switching;
  const modelName = (key: "detailed" | "fast") =>
    `${model?.profiles.find((p) => p.key === key)?.display_name ?? key}${lang === "ja" ? `（${key === "detailed" ? "くわしい" : "はやい"}）` : ` (${key === "detailed" ? "Detailed" : "Fast"})`}`;
  return (
    <main className="h-full overflow-y-auto bg-background py-6 text-foreground">
      <div className="max-w-5xl mx-auto px-4 md:px-8 space-y-6">
        <header className="flex items-start gap-4">
          <a
            href="/"
            className={`${button} inline-flex items-center`}
            onClick={(e) => {
              e.preventDefault();
              onBack();
            }}
          >
            {t("admin.back")}
          </a>
          <div>
            <h1 className="text-2xl font-bold">{t("admin.title")}</h1>
            {user.is_admin && (
              <p className="text-sm text-muted-foreground">{t("admin.summary", { n: users.length, m: admins })}</p>
            )}
          </div>
        </header>
        {!user.is_admin ? (
          <p role="alert">{t("admin.denied")}</p>
        ) : (
          <>
            {error && (
              <div role="alert">
                <p>{error}</p>
                <button
                  className={button}
                  onClick={() => {
                    setError(undefined);
                    void Promise.all([refreshUsers(), refreshModel()]).catch(failed);
                  }}
                >
                  {t("admin.retry")}
                </button>
              </div>
            )}
            <section aria-labelledby="admin-model" className="space-y-3 rounded-xl border border-border bg-card p-4">
              <h2 id="admin-model" className="text-xl font-bold">
                {t("admin.model")}
              </h2>
              {model?.switching && (
                <div role="status" className="rounded-lg bg-accent-soft p-3 text-sm">
                  {t("admin.switching")} · {t("admin.elapsed", { n: elapsed })}
                </div>
              )}
              <p className="rounded-lg border-l-2 border-warning bg-surface-soft px-3 py-2 text-sm text-foreground">
                {t("admin.warning")}
              </p>
              {!model ? (
                <p>{t("admin.loading")}</p>
              ) : (
                <>
                  <div className="grid gap-3 sm:grid-cols-2">
                    {model.profiles.map((profile) => (
                      <div
                        key={profile.key}
                        className={`min-w-0 space-y-2 rounded-xl border p-3 ${model.active === profile.key ? "border-primary" : "border-border"}`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="font-bold">{modelName(profile.key)}</h3>
                          {model.active === profile.key && !model.switching && (
                            <span className="shrink-0 whitespace-nowrap rounded-full bg-primary px-2 py-1 text-sm text-primary-foreground">
                              {t("admin.in_use")}
                            </span>
                          )}
                          {model.switching && model.target === profile.key && (
                            <span className="rounded-full border border-primary px-2 py-1 text-sm text-primary">
                              {t("admin.starting")}
                            </span>
                          )}
                        </div>
                        <p className="text-sm">
                          {t(profile.key === "detailed" ? "admin.detailed_desc" : "admin.fast_desc")}
                        </p>
                        <p className="break-all font-mono text-sm text-muted-foreground">{profile.model}</p>
                        {model.active !== profile.key && (
                          <button
                            className={button}
                            disabled={!model.switch_enabled || busy}
                            onClick={() => setConfirmation({ kind: "model", target: profile.key })}
                          >
                            {t("admin.switch")}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                  {!model.switch_enabled && <p className="text-sm text-muted-foreground">{t("admin.disabled")}</p>}
                  <p className="text-sm text-muted-foreground">
                    {t("admin.switched_at")} {date(model.last_switched_at)}
                  </p>
                  {model.last_error && (
                    <p
                      role="alert"
                      className="rounded-lg border-l-2 border-destructive bg-surface-soft px-3 py-2 text-sm text-destructive break-words"
                    >
                      {model.last_error}
                    </p>
                  )}
                </>
              )}
            </section>
            <section className="space-y-3" aria-labelledby="admin-users">
              <h2 id="admin-users" className="text-xl font-bold">
                {t("admin.users")}
              </h2>
              <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
                <label className="flex w-full flex-col gap-1 md:w-80">
                  <span className="text-sm text-muted-foreground">{t("admin.filter")}</span>
                  <input
                    className="input-pill block min-h-11 w-full min-w-0"
                    placeholder={t("admin.filter")}
                    value={filter}
                    onChange={(e) => {
                      setFilter(e.target.value);
                      setLimit(50);
                    }}
                  />
                </label>
                <div className="flex gap-2" role="group" aria-label={t("admin.role")}>
                  {(["all", "admin", "member"] as const).map((role) => (
                    <button
                      key={role}
                      className={`${button} ${roleFilter === role ? "border-primary bg-primary text-primary-foreground" : ""}`}
                      aria-pressed={roleFilter === role}
                      onClick={() => {
                        setRoleFilter(role);
                        setLimit(50);
                      }}
                    >
                      {role === "all" ? t("admin.all") : role === "admin" ? "Admin" : "Member"}
                    </button>
                  ))}
                </div>
              </div>
              <table className="admin-users w-full text-sm" aria-label={t("admin.users")}>
                <thead>
                  <tr>
                    {(
                      [
                        "admin.name",
                        "admin.created",
                        "admin.active",
                        "admin.count",
                        "admin.role",
                        "admin.actions",
                      ] as const
                    ).map((key) => (
                      <th scope="col" key={key}>
                        {t(key)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filtered.slice(0, limit).map((u) => {
                    const last = u.id === me && u.role === "admin" && admins === 1;
                    return (
                      <tr key={u.id}>
                        <td className="admin-name">
                          <span className="block truncate font-bold" title={u.display_name}>
                            {u.display_name}
                          </span>
                          {u.id === me && <span className="text-sm text-muted-foreground">{t("admin.you")}</span>}
                        </td>
                        <td className="admin-detail">
                          <span className="md:hidden">{t("admin.registered_short")} </span>
                          {date(u.created_at, true)}
                        </td>
                        <td className="admin-detail">
                          <span className="md:hidden">・{t("admin.active_short")} </span>
                          {date(u.last_active_at)}
                        </td>
                        <td className="admin-detail tabular-nums">
                          <span className="md:hidden">・{t("admin.count_short")} </span>
                          {u.conversation_count}
                        </td>
                        <td className="admin-role">
                          <span
                            className={`inline-block whitespace-nowrap rounded-full border px-2 py-1 text-sm ${u.role === "admin" ? "border-primary bg-primary text-primary-foreground" : "border-border"}`}
                          >
                            {u.role === "admin" ? "Admin" : "Member"}
                          </span>
                        </td>
                        <td className="admin-action">
                          <button
                            className={`${button} whitespace-nowrap text-sm`}
                            disabled={last || pending}
                            aria-describedby={last ? `last-${u.id}` : undefined}
                            onClick={() =>
                              setConfirmation({ kind: "role", user: u, role: u.role === "admin" ? "member" : "admin" })
                            }
                          >
                            {t(u.role === "admin" ? "admin.demote" : "admin.promote")}
                          </button>
                          {last && (
                            <p id={`last-${u.id}`} className="mt-1 text-sm text-muted-foreground">
                              {t("admin.last")}
                            </p>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {filtered.length > limit && (
                <button className={button} onClick={() => setLimit((n) => n + 50)}>
                  {t("admin.more", { n: filtered.length - limit })}
                </button>
              )}
            </section>
          </>
        )}
        <dialog
          ref={dialog}
          onCancel={(e) => {
            if (pending) e.preventDefault();
            else setConfirmation(undefined);
          }}
          className="admin-dialog rounded-xl border border-border bg-card p-5 text-foreground backdrop:bg-black/30"
          aria-labelledby="admin-confirm"
        >
          <h2 id="admin-confirm" className="font-bold">
            {t("admin.confirm_title")}
          </h2>
          <p className="mt-2">
            {confirmation?.kind === "role"
              ? t("admin.confirm_role", {
                  name: confirmation.user.display_name,
                  role: confirmation.role === "admin" ? "Admin" : "Member",
                })
              : confirmation
                ? t("admin.confirm_model", { model: modelName(confirmation.target) })
                : ""}
          </p>
          {confirmation?.kind === "role" && confirmation.role === "member" && (
            <p className="mt-2">{t("admin.demote_warning")}</p>
          )}
          <div className="mt-4 flex flex-wrap gap-3">
            <button className={button} disabled={pending} onClick={() => setConfirmation(undefined)}>
              {t("admin.cancel")}
            </button>
            <button
              className={`${button} border-primary bg-primary text-primary-foreground`}
              disabled={pending}
              onClick={() => void confirm()}
            >
              {t("admin.confirm")}
            </button>
          </div>
        </dialog>
      </div>
    </main>
  );
}
