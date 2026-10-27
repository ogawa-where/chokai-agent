// 管理画面。狭い画面では利用者をカードとして並べる。
import { useCallback, useEffect, useRef, useState } from "react";
import { adminCall, type AdminUser, type ModelStatus } from "../lib/admin";
import { AuthError, authErrorMessage, type User } from "../lib/auth";
import { useLang } from "../lib/i18n";

type Confirmation = { kind: "role"; user: AdminUser; role: "admin" | "member" } | { kind: "model"; target: "detailed" | "fast" };
const button = "min-h-11 rounded-full border border-border px-4 py-2 disabled:opacity-50";

export function AdminScreen({ user, onBack, onAuthError, onSelfDemoted }: { user: User; onBack: () => void; onAuthError: () => void; onSelfDemoted?: () => void }) {
  const { t, lang } = useLang();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [me, setMe] = useState<number>();
  const [model, setModel] = useState<ModelStatus>();
  const [filter, setFilter] = useState("");
  const [limit, setLimit] = useState(50);
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const [confirmation, setConfirmation] = useState<Confirmation>();
  const dialog = useRef<HTMLDialogElement>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const failed = useCallback((e: unknown) => {
    if (!mounted.current) return;
    if (e instanceof AuthError) onAuthError();
    else setError(authErrorMessage(e));
  }, [onAuthError]);
  const refreshUsers = useCallback(async () => {
    const result = await adminCall<{ users: AdminUser[]; me: number }>("/users");
    if (mounted.current) { setUsers(result.users); setMe(result.me); }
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
      try { await refreshModel(); } catch (e) { failed(e); }
      if (!cancelled) timer = setTimeout(() => void poll(), 3000);
    };
    timer = setTimeout(() => void poll(), 3000);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [model?.switching, refreshModel, failed]);
  useEffect(() => {
    if (confirmation) dialog.current?.showModal();
    else dialog.current?.close();
  }, [confirmation]);
  const confirm = async () => {
    if (!confirmation || pending) return;
    setPending(true); setError(undefined);
    try {
      if (confirmation.kind === "role") {
        await adminCall(`/users/${confirmation.user.id}/role`, "PUT", { role: confirmation.role });
        await refreshUsers();
        if (confirmation.user.id === me && confirmation.role === "member") { onSelfDemoted?.(); onBack(); }
      } else {
        await adminCall("/model", "POST", { target: confirmation.target });
        await refreshModel();
      }
      setConfirmation(undefined);
    } catch (e) { setConfirmation(undefined); failed(e); }
    finally { if (mounted.current) setPending(false); }
  };
  const date = (value: string | null) => value ? new Date(value).toLocaleString(lang === "ja" ? "ja-JP" : "en-US") : "—";
  const admins = users.filter((u) => u.role === "admin").length;
  const filtered = users.filter((u) => u.display_name.normalize("NFKC").toLocaleLowerCase().includes(filter.normalize("NFKC").toLocaleLowerCase()));
  const modelName = (key: "detailed" | "fast") => t(key === "detailed" ? "admin.detailed" : "admin.fast");
  return <main className="h-full overflow-y-auto bg-background p-4 text-foreground sm:p-8">
    <div className="mx-auto max-w-6xl space-y-6">
      <a href="/" className={`${button} inline-flex items-center`} onClick={(e) => { e.preventDefault(); onBack(); }}>{t("admin.back")}</a>
      <h1 className="text-2xl font-bold">{t("admin.title")}</h1>
      {!user.is_admin ? <p role="alert">{t("admin.denied")}</p> : <>
        {error && <div role="alert"><p>{error}</p><button className={button} onClick={() => { setError(undefined); void Promise.all([refreshUsers(), refreshModel()]).catch(failed); }}>{t("admin.retry")}</button></div>}
        <section className="space-y-3">
          <h2 className="text-xl font-bold">{t("admin.users")}</h2>
          <label className="block">{t("admin.filter")}<input className="input-pill mt-2 min-h-11 w-full sm:max-w-sm" value={filter} onChange={(e) => { setFilter(e.target.value); setLimit(50); }} /></label>
          <div role="table" aria-label={t("admin.users")} className="space-y-3 md:space-y-0">
            <div role="row" className="hidden grid-cols-[2fr_2fr_2fr_1fr_2fr] gap-3 p-3 md:grid">
              {(["admin.name", "admin.created", "admin.active", "admin.count", "admin.role"] as const).map((key) => <span role="columnheader" key={key}>{t(key)}</span>)}
            </div>
            {filtered.slice(0, limit).map((u) => {
              const last = u.id === me && u.role === "admin" && admins === 1;
              return <div role="row" key={u.id} className="grid min-w-0 gap-3 rounded-xl border border-border bg-card p-3 md:grid-cols-[2fr_2fr_2fr_1fr_2fr] md:rounded-none">
                <span role="cell" className="break-all font-bold">{u.display_name}</span>
                <span role="cell"><span className="md:hidden">{t("admin.created")}: </span>{date(u.created_at)}</span>
                <span role="cell"><span className="md:hidden">{t("admin.active")}: </span>{date(u.last_active_at)}</span>
                <span role="cell"><span className="md:hidden">{t("admin.count")}: </span>{u.conversation_count}</span>
                <div role="cell" className="space-y-2"><span className={`inline-block rounded-full border px-3 py-1 ${u.role === "admin" ? "bg-primary text-primary-foreground" : "bg-surface-soft text-foreground"}`}>{u.role === "admin" ? "Admin" : "Member"}</span>
                  <button className={`${button} block`} disabled={last || pending} aria-describedby={last ? `last-${u.id}` : undefined} onClick={() => setConfirmation({ kind: "role", user: u, role: u.role === "admin" ? "member" : "admin" })}>{t(u.role === "admin" ? "admin.demote" : "admin.promote")}</button>
                  {last && <p id={`last-${u.id}`} className="text-sm">{t("admin.last")}</p>}
                </div>
              </div>;
            })}
          </div>
          {filtered.length > limit && <button className={button} onClick={() => setLimit((n) => n + 50)}>{t("admin.more")}</button>}
        </section>
        <section className="space-y-3 rounded-xl border border-border bg-card p-4">
          <h2 className="text-xl font-bold">{t("admin.model")}</h2>
          <p>{t("admin.warning")}</p>
          {!model ? <p>{t("admin.loading")}</p> : <>
            <p className="font-bold">{t("admin.current")}: {modelName(model.active)}</p>
            {model.switching && <p role="status">{t("admin.switching")}</p>}
            {!model.switch_enabled && <p>{t("admin.disabled")}</p>}
            {model.last_error && <p role="alert" className="break-words text-destructive">{model.last_error}</p>}
            <p>{t("admin.switched_at")}: {date(model.last_switched_at)}</p>
            {model.profiles.map((profile) => <div key={profile.key} className="space-y-2 border-t border-border pt-3">
              <p>{modelName(profile.key)}</p><p className="break-all text-sm text-muted-foreground">{profile.model}</p>
              <button className={button} disabled={!model.switch_enabled || model.switching || model.active === profile.key || pending} onClick={() => setConfirmation({ kind: "model", target: profile.key })}>{t("admin.switch")}</button>
            </div>)}
          </>}
        </section>
      </>}
      <dialog ref={dialog} onCancel={(e) => { if (pending) e.preventDefault(); else setConfirmation(undefined); }} className="w-[calc(100%_-_2rem)] max-w-md rounded-xl border border-border bg-card p-5 text-foreground backdrop:bg-black/30" aria-labelledby="admin-confirm">
        <p id="admin-confirm">{confirmation?.kind === "role" ? t("admin.confirm_role", { name: confirmation.user.display_name, role: confirmation.role === "admin" ? "Admin" : "Member" }) : confirmation ? t("admin.confirm_model", { model: modelName(confirmation.target) }) : ""}</p>
        <div className="mt-4 flex flex-wrap gap-3"><button className={button} disabled={pending} onClick={() => setConfirmation(undefined)}>{t("admin.cancel")}</button><button className={button} disabled={pending} onClick={() => void confirm()}>{t("admin.confirm")}</button></div>
      </dialog>
    </div>
  </main>;
}
