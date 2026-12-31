// 管理画面。モデル設定と、画面幅に合わせた利用者一覧。
import { useCallback, useEffect, useRef, useState } from "react";
import { adminCall, type AdminUser, type ModelStatus } from "../lib/admin";
import { AuthError, authErrorMessage, type User } from "../lib/auth";
import { useLang } from "../lib/i18n";
import { ModelSection, UserFilters, UserTable, button } from "./AdminSections";

type Confirmation =
  { kind: "role"; user: AdminUser; role: "admin" | "member" } | { kind: "model"; target: "detailed" | "fast" };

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
            <ModelSection
              model={model}
              elapsed={elapsed}
              busy={busy}
              modelName={modelName}
              onSwitch={(target) => setConfirmation({ kind: "model", target })}
            />
            <section className="space-y-3" aria-labelledby="admin-users">
              <h2 id="admin-users" className="text-xl font-bold">
                {t("admin.users")}
              </h2>
              <UserFilters
                filter={filter}
                roleFilter={roleFilter}
                onFilter={(text) => {
                  setFilter(text);
                  setLimit(50);
                }}
                onRoleFilter={(role) => {
                  setRoleFilter(role);
                  setLimit(50);
                }}
              />
              <UserTable
                rows={filtered.slice(0, limit)}
                me={me}
                admins={admins}
                pending={pending}
                onToggleRole={(u) =>
                  setConfirmation({ kind: "role", user: u, role: u.role === "admin" ? "member" : "admin" })
                }
              />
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
