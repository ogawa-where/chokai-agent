// 管理画面の部品（モデルの設定・利用者の絞り込み・利用者の表）。
import type { RefObject } from "react";
import type { AdminUser, ModelStatus } from "../lib/admin";
import { useLang } from "../lib/i18n";

export type Confirmation =
  { kind: "role"; user: AdminUser; role: "admin" | "member" } | { kind: "model"; target: "detailed" | "fast" };

export const button = "min-h-11 rounded-full border border-border px-4 py-2 disabled:opacity-50";

// 日時を短い表記にする（full は日付だけ）。
function formatAdminDate(value: string | null, full = false) {
  if (!value) return "—";
  const d = new Date(value);
  return full
    ? `${d.getFullYear()}/${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getDate()).padStart(2, "0")}`
    : `${d.getMonth() + 1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// モデルの設定（使用中の表示・切り替えボタン・直近のエラー）。
export function ModelSection({
  model,
  elapsed,
  busy,
  modelName,
  onSwitch,
}: {
  model: ModelStatus | undefined;
  elapsed: number;
  busy: boolean;
  modelName: (key: "detailed" | "fast") => string;
  onSwitch: (target: "detailed" | "fast") => void;
}) {
  const { t } = useLang();
  return (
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
                <p className="text-sm">{t(profile.key === "detailed" ? "admin.detailed_desc" : "admin.fast_desc")}</p>
                <p className="break-all font-mono text-sm text-muted-foreground">{profile.model}</p>
                {model.active !== profile.key && (
                  <button
                    className={button}
                    disabled={!model.switch_enabled || busy}
                    onClick={() => onSwitch(profile.key)}
                  >
                    {t("admin.switch")}
                  </button>
                )}
              </div>
            ))}
          </div>
          {!model.switch_enabled && <p className="text-sm text-muted-foreground">{t("admin.disabled")}</p>}
          <p className="text-sm text-muted-foreground">
            {t("admin.switched_at")} {formatAdminDate(model.last_switched_at)}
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
  );
}

// 利用者の絞り込み（名前と役割）。
export function UserFilters({
  filter,
  roleFilter,
  onFilter,
  onRoleFilter,
}: {
  filter: string;
  roleFilter: "all" | "admin" | "member";
  onFilter: (text: string) => void;
  onRoleFilter: (role: "all" | "admin" | "member") => void;
}) {
  const { t } = useLang();
  return (
    <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
      <label className="flex w-full flex-col gap-1 md:w-80">
        <span className="text-sm text-muted-foreground">{t("admin.filter")}</span>
        <input
          className="input-pill block min-h-11 w-full min-w-0"
          placeholder={t("admin.filter")}
          value={filter}
          onChange={(e) => onFilter(e.target.value)}
        />
      </label>
      <div className="flex gap-2" role="group" aria-label={t("admin.role")}>
        {(["all", "admin", "member"] as const).map((role) => (
          <button
            key={role}
            className={`${button} ${roleFilter === role ? "border-primary bg-primary text-primary-foreground" : ""}`}
            aria-pressed={roleFilter === role}
            onClick={() => onRoleFilter(role)}
          >
            {role === "all" ? t("admin.all") : role === "admin" ? "Admin" : "Member"}
          </button>
        ))}
      </div>
    </div>
  );
}

// 利用者の表。
export function UserTable({
  rows,
  me,
  admins,
  pending,
  onToggleRole,
}: {
  rows: AdminUser[];
  me: number | undefined;
  admins: number;
  pending: boolean;
  onToggleRole: (user: AdminUser) => void;
}) {
  const { t } = useLang();
  return (
    <table className="admin-users w-full text-sm" aria-label={t("admin.users")}>
      <thead>
        <tr>
          {(["admin.name", "admin.created", "admin.active", "admin.count", "admin.role", "admin.actions"] as const).map(
            (key) => (
              <th scope="col" key={key}>
                {t(key)}
              </th>
            ),
          )}
        </tr>
      </thead>
      <tbody>
        {rows.map((u) => {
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
                {formatAdminDate(u.created_at, true)}
              </td>
              <td className="admin-detail">
                <span className="md:hidden">・{t("admin.active_short")} </span>
                {formatAdminDate(u.last_active_at)}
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
                  onClick={() => onToggleRole(u)}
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
  );
}

// 取得に失敗したときの 1 行と「もう一度」。
export function AdminErrorBanner({ error, onRetry }: { error: string; onRetry: () => void }): JSX.Element {
  const { t } = useLang();
  return (
    <div role="alert">
      <p>{error}</p>
      <button className={button} onClick={onRetry}>
        {t("admin.retry")}
      </button>
    </div>
  );
}

// 権限・モデルの切り替えの確認ダイアログ。
export function AdminConfirmDialog({
  dialogRef,
  confirmation,
  pending,
  modelName,
  onCancel,
  onConfirm,
}: {
  dialogRef: RefObject<HTMLDialogElement>;
  confirmation: Confirmation | undefined;
  pending: boolean;
  modelName: (key: "detailed" | "fast") => string;
  onCancel: () => void;
  onConfirm: () => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <dialog
      ref={dialogRef}
      onCancel={(e) => {
        if (pending) e.preventDefault();
        else onCancel();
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
        <button className={button} disabled={pending} onClick={onCancel}>
          {t("admin.cancel")}
        </button>
        <button
          className={`${button} border-primary bg-primary text-primary-foreground`}
          disabled={pending}
          onClick={onConfirm}
        >
          {t("admin.confirm")}
        </button>
      </div>
    </dialog>
  );
}
