// プランのパネル（18編 §4.1・§4.2、21編 §8）。
//
// - PlanPanel: パソコン（幅1024px以上）の右側のパネル。上に地図、下に枠ごとのカード。
// - PlanOverlay: スマホの全画面表示（行程／地図の2タブ）。
// - PlanSummaryCard: スマホの会話の中に出す要約カード。
// - PlanChips: 直し方のチップ（会話の中とパネルの両方で使う）。
//
// 注意・理由・変化の1行はサーバの定型文をそのまま出す（21編 §4.2：言い換えない）。
// 操作はすべて onAction（POST /plan）に渡す。会話（/chat）には送らない。
//
// 登録とマイプラン（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1）:
// - onSave / saveState: 「このプランを登録」（status ok で snapshot_id が分かるときだけ）。
//   押した後は「登録しました」／同じ内容なら「登録済みです」をその場に出す（止めない）。
// ルート検索（同 §6.3）: conversationId と snapshot の id が分かるとき、地図の上に「ルートを出す」
// （RouteControls）。読み取り専用（マイプラン）でも出す。
//
// - readOnly: マイプランの詳細。登録時の payload をそのまま描き、チップ・外す・固定・
//   元に戻す・前提の切り替え・登録ボタンなど操作は出さない。
//
// 英語（spec §7・計画6 Task 5）: 枠の文（見出し・ボタン・注記）は lib/i18n の t。payload の文は
// 組んだときの言語のまま出す（言語を切り替えても表示中のプランは変えない。Review Focus 5）。
// 外へ出す部品（PlanPanel・PlanOverlay・PlanSummaryCard・PlanChips・NewConversationSuggest・
// NoticeItem）が useLang() で購読し、中の小部品は親と一緒に描き直す（モジュールの t を読む）。
import {
  Suspense,
  lazy,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  ArrowLeft,
  BookmarkPlus,
  Check,
  ChevronDown,
  ExternalLink,
  Loader2,
  MapPin,
  Pin,
  RotateCcw,
  Undo2,
  X,
} from "lucide-react";

import { t, useLang } from "../lib/i18n";
import {
  REMOVE_REASONS,
  levelLabel,
  mapCaption,
  dateLabel,
  countCautions,
  groupSlots,
  shortTime,
  slotFreeNote,
  type Assumption,
  type DismissedItem,
  type Excluded,
  type Link,
  type Notice,
  type PlanAction,
  type PlanPayload,
  type Slot,
} from "../lib/plan";
import type { MapPoint } from "./PlanMap";
import { RouteControls, RouteNotes } from "./RouteControls";
import { useRouteSearch, type RouteSearch } from "../lib/useRouteSearch";

const PlanMap = lazy(() => import("./PlanMap"));

export interface PlanControls {
  plan: PlanPayload;
  busy: boolean;
  error: string | null;
  canUndo: boolean;
  onAction: (action: PlanAction) => void;
  onUndo: () => void;
  /** 「新しい相談を始める」（suggest_new_conversation のとき）。無ければボタンを出さない。 */
  onNewConversation?: () => void;
}

/** 「このプランを登録」の状態（§5.1）。 */
export type SaveState = "idle" | "saving" | "saved" | "duplicate" | "error";

/** 登録まわりの props（PlanPanel・PlanOverlay 共通）。 */
export interface PlanSaveProps {
  /** マイプランの詳細：操作を出さない。 */
  readOnly?: boolean;
  /** 「このプランを登録」。無ければボタンを出さない。 */
  onSave?: () => void;
  saveState?: SaveState;
  /** 今のプランの snapshot の id。省略時は plan.snapshot_id（復元した会話の payload は null なので渡す）。 */
  snapshotId?: number | null;
  /** 会話の id（§6.3 ルート検索）。snapshot の id と揃ったときだけ「ルートを出す」を出す。 */
  conversationId?: number | null;
  /** ルート検索が 401 のとき（ログインへ戻す）。 */
  onAuthError?: () => void;
}

// ---------------------------------------------------------------------------
// 共通の小部品
// ---------------------------------------------------------------------------

function ExtLink({ link, className }: { link: Link; className?: string }) {
  return (
    <a
      href={link.url}
      target="_blank"
      rel="noopener noreferrer"
      className={`plan-link ${className ?? ""}`}
    >
      {link.label}
      <ExternalLink size={12} aria-hidden className="inline ml-0.5 -mt-0.5" />
      <span className="sr-only">{t("plan.new_tab")}</span>
    </a>
  );
}

function LevelTag({ level }: { level: Notice["level"] }) {
  return <span className={`level-tag level-${level}`}>{levelLabel(level)}</span>;
}

/** 注意1件（何が・どうする＋理由は開いて読む＋確認先）。 */
export function NoticeItem({ notice, extra }: { notice: Notice; extra?: ReactNode }) {
  useLang();
  return (
    <li
      className={`notice notice-${notice.level}`}
      data-testid="plan-notice"
      data-level={notice.level}
    >
      <div className="flex items-start gap-2">
        <LevelTag level={notice.level} />
        <div className="min-w-0 flex-1">
          <p className="text-foreground" style={{ fontSize: "13px", lineHeight: 1.6 }}>
            {notice.what}
          </p>
          <p className="text-body" style={{ fontSize: "13px", lineHeight: 1.6 }}>
            {notice.do}
          </p>
          {notice.why && (
            <details className="plan-why mt-0.5">
              <summary>{t("plan.why")}</summary>
              <p>{notice.why}</p>
            </details>
          )}
          {notice.link && (
            <p className="mt-0.5" style={{ fontSize: "12px" }}>
              {t("plan.check_at")}
              <ExtLink link={notice.link} />
            </p>
          )}
          {extra}
        </div>
      </div>
    </li>
  );
}

function NoticeList({ notices, label }: { notices: Notice[]; label: string }) {
  const shown = notices.filter((n) => !n.collapsed);
  const folded = notices.filter((n) => n.collapsed);
  if (notices.length === 0) return null;
  return (
    <div className="mt-2" aria-label={label} role="group">
      {shown.length > 0 && (
        <ul className="flex flex-col gap-1.5">{shown.map(noticeEl)}</ul>
      )}
      {folded.length > 0 && (
        <details className="plan-fold mt-1.5">
          <summary>
            {t(shown.length > 0 ? "plan.fold_other" : "plan.fold_all", { n: folded.length })}
          </summary>
          <ul className="flex flex-col gap-1.5 mt-1.5">{folded.map(noticeEl)}</ul>
        </details>
      )}
    </div>
  );
}

const noticeEl = (n: Notice) => <NoticeItem key={n.rule_id} notice={n} />;

const CIRCLED = "①②③④⑤⑥⑦⑧⑨";
// 番号なし（no=0：昼食・休憩など）は印を付けない（「0」と出さない）。
const circled = (n: number) => (n <= 0 ? "" : (CIRCLED[n - 1] ?? `${n}`));

// ---------------------------------------------------------------------------
// 前提の1行（各語がボタン。押すと選択肢＝set_condition）
// ---------------------------------------------------------------------------

function currentValue(plan: PlanPayload, key: string): string | null {
  const cond = (
    plan.plan_state.conditions as unknown as Record<string, { value: unknown }>
  )[key];
  if (!cond || cond.value === null || cond.value === undefined) return null;
  return String(cond.value);
}

function AssumptionPill({
  item,
  plan,
  disabled,
  onAction,
}: {
  item: Assumption;
  plan: PlanPayload;
  disabled: boolean;
  onAction: (a: PlanAction) => void;
}) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const current = currentValue(plan, item.key);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const body = (
    <>
      <span className="text-muted-foreground">{item.label}</span>
      <span className="text-foreground">{item.value_label}</span>
      {item.inferred && (
        <span className="pill-mark" title={t("plan.inferred_title")}>
          {t("plan.inferred")}
        </span>
      )}
    </>
  );

  if (item.options.length === 0) {
    return (
      <span className="assumption-pill is-static" data-testid={`assumption-${item.key}`}>
        {body}
      </span>
    );
  }
  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        className="assumption-pill"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={t("plan.pill_aria", {
          label: item.label,
          value: item.value_label,
          inferred: item.inferred ? t("plan.pill_inferred") : "",
        })}
        data-testid={`assumption-${item.key}`}
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
      >
        {body}
        <ChevronDown size={12} aria-hidden className="text-muted-foreground" />
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          aria-label={t("plan.choose", { label: item.label })}
          className="plan-menu"
        >
          {item.options.map((o) => {
            const selected = current !== null && current === o.value;
            return (
              <button
                key={o.value}
                type="button"
                role="menuitemradio"
                aria-checked={selected}
                className="plan-menu-item"
                onClick={() => {
                  setOpen(false);
                  onAction({ kind: "set_condition", key: item.key, value: o.value });
                }}
              >
                {o.label}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Assumptions({
  plan,
  disabled,
  onAction,
  readOnly = false,
}: {
  plan: PlanPayload;
  disabled: boolean;
  onAction: (a: PlanAction) => void;
  /** 読み取り専用：押せない語として出す（選択肢を空にする）。 */
  readOnly?: boolean;
}) {
  // 天気は下の天気の行（気象庁・取得時刻つき）で出すので、語のボタンにはしない。
  const items = plan.assumptions
    .filter((a) => a.key !== "weather")
    .map((a) => (readOnly ? { ...a, options: [] } : a));
  if (items.length === 0) return null;
  return (
    <section aria-label={t("plan.assumptions")} data-testid="plan-assumptions">
      <p className="plan-section-label">
        {t(readOnly ? "plan.assumptions" : "plan.assumptions_edit")}
      </p>
      <div className="flex flex-wrap gap-1.5">
        {items.map((a) => (
          <AssumptionPill
            key={a.key}
            item={a}
            plan={plan}
            disabled={disabled}
            onAction={onAction}
          />
        ))}
      </div>
    </section>
  );
}

function WeatherLine({ plan }: { plan: PlanPayload }) {
  const w = plan.weather;
  const at = shortTime(w.fetched_at);
  const parts: string[] = [];
  if (w.available) {
    if (w.text) parts.push(w.text);
    if (w.pop !== null && w.pop !== undefined) parts.push(t("plan.weather_pop", { pop: w.pop }));
    if (w.temp_max !== null && w.temp_max !== undefined)
      parts.push(t("plan.weather_max", { t: Math.round(w.temp_max) }));
  } else {
    parts.push(w.note || t("plan.weather_none"));
  }
  // 出典の既定（気象庁）は枠の語として言語に合わせる。ほかの名前はサーバの文のまま。
  const source = !w.source || w.source === "気象庁" ? t("plan.weather_jma") : w.source;
  return (
    <p
      className="text-muted-foreground"
      style={{ fontSize: "12px" }}
      data-testid="plan-weather"
    >
      {t("plan.weather")}
      {parts.join(t("plan.weather_sep"))}
      {plan.mode === "rain" && t("plan.weather_rain")}
      <span className="ml-1">
        {t("plan.weather_src", { source, at: at ? t("plan.weather_at", { at }) : "" })}
      </span>
    </p>
  );
}

// ---------------------------------------------------------------------------
// 直し方のチップ（日付のチップを含む）
// ---------------------------------------------------------------------------

export function PlanChips({
  plan,
  disabled,
  onAction,
  label,
}: {
  plan: PlanPayload;
  disabled: boolean;
  onAction: (a: PlanAction) => void;
  label?: string;
}) {
  const { t } = useLang();
  const heading = label ?? t("plan.chips");
  const chips = plan.status === "ok" ? plan.chips : [];
  const dates = plan.date_chips ?? [];
  // 出発時刻を聞く（need_time）。日付のチップと同じ見た目・同じ送り方（chip_id "time:840" など）。
  const times = plan.status === "need_time" ? (plan.time_chips ?? []) : [];
  if (chips.length === 0 && dates.length === 0 && times.length === 0) return null;
  return (
    <div
      role="group"
      aria-label={
        dates.length > 0
          ? t("plan.choose_day")
          : times.length > 0
            ? t("plan.choose_time")
            : heading
      }
      data-testid="plan-chips"
    >
      {dates.length > 0 ? (
        <p className="plan-section-label">{t("plan.day")}</p>
      ) : times.length > 0 ? (
        <p className="plan-section-label">{t("plan.start")}</p>
      ) : (
        <p className="plan-section-label">{heading}</p>
      )}
      <div className="flex flex-wrap gap-1.5">
        {times.map((c) => (
          <button
            key={c.id}
            type="button"
            className="plan-chip"
            disabled={disabled}
            onClick={() => onAction({ kind: "chip", chip_id: c.id })}
          >
            {c.label}
          </button>
        ))}
        {dates.map((c) => (
          <button
            key={c.id}
            type="button"
            className="plan-chip"
            disabled={disabled}
            onClick={() => onAction({ kind: "chip", chip_id: c.id })}
          >
            {c.label}
          </button>
        ))}
        {chips.map((c) => (
          <button
            key={c.id}
            type="button"
            className="plan-chip"
            disabled={disabled}
            onClick={() => onAction({ kind: "chip", chip_id: c.id })}
          >
            {c.label}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// カード
// ---------------------------------------------------------------------------

function SlotCard({
  slot,
  active,
  disabled,
  onAction,
  onFocus,
  cardRef,
  clickToFocus,
  readOnly = false,
}: {
  slot: Slot;
  /** 読み取り専用：固定・外すを出さない。 */
  readOnly?: boolean;
  /** カードの余白を押してもピンを中央へ（パソコンだけ。スマホは番号のボタンだけ）。 */
  clickToFocus: boolean;
  active: boolean;
  disabled: boolean;
  onAction: (a: PlanAction) => void;
  onFocus: (no: number) => void;
  cardRef: (el: HTMLElement | null) => void;
}) {
  const [removing, setRemoving] = useState(false);
  const isActivity = slot.kind === "activity" && !!slot.activity_id;
  const titleId = useId();
  const removeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (disabled) setRemoving(false);
  }, [disabled]);

  // 理由のチップがスクロール領域の下に隠れないように寄せる。
  useEffect(() => {
    if (removing)
      removeRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [removing]);

  if (!isActivity) {
    return (
      <article
        ref={cardRef}
        aria-labelledby={titleId}
        className="slot-card is-placeholder"
        data-testid="plan-slot-card"
        data-no={slot.no}
      >
        <div className="flex items-center gap-2">
          <span className="slot-no is-muted" aria-hidden>
            {slot.no > 0 ? slot.no : t("sep")}
          </span>
          <h4 id={titleId} className="slot-title text-body">
            {slot.title}
          </h4>
        </div>
        <p className="mt-1 ml-9 text-muted-foreground" style={{ fontSize: "12px" }}>
          {t("plan.range", { a: slot.start, b: slot.end })}
        </p>
      </article>
    );
  }

  const meta = [
    t("plan.range", { a: slot.start, b: slot.end }),
    slot.duration_label,
    slot.interest_label,
  ].filter(Boolean);
  return (
    <article
      ref={cardRef}
      aria-labelledby={titleId}
      className={`slot-card ${active ? "is-active" : ""}`}
      data-testid="plan-slot-card"
      data-no={slot.no}
      onClick={(e) => {
        if (!clickToFocus) return;
        // ボタン・リンク・折りたたみの操作では地図を動かさない。
        if ((e.target as HTMLElement).closest("a,button,summary,details")) return;
        onFocus(slot.no);
      }}
    >
      <div className="flex items-start gap-2.5">
        <button
          type="button"
          className="slot-no"
          aria-label={t("plan.show_on_map", { no: slot.no })}
          onClick={() => onFocus(slot.no)}
        >
          {slot.no}
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <h4 id={titleId} className="slot-title flex-1 min-w-0">
              {slot.title}
            </h4>
            {slot.verdict && (
              <span
                className={`verdict verdict-${slot.verdict}`}
                data-testid="plan-verdict"
                title={t(
                  slot.verdict === "ok" ? "plan.verdict_ok_title" : "plan.verdict_check_title",
                )}
              >
                {t(slot.verdict === "ok" ? "plan.verdict_ok" : "plan.verdict_check")}
              </span>
            )}
          </div>
          <p className="text-muted-foreground mt-0.5" style={{ fontSize: "12px" }}>
            {meta.join(` ${t("sep")} `)}
            {slot.pinned && (
              <span className="ml-1.5 text-foreground">{t("plan.pinned_meta")}</span>
            )}
          </p>
          {slot.free_note && (
            <p className="free-note mt-1" data-testid="plan-free-note">
              {slot.free_note}
            </p>
          )}
          {slot.reason && (
            <p className="mt-1.5 text-body" style={{ fontSize: "13px", lineHeight: 1.6 }}>
              <span className="text-muted-foreground">{t("plan.reason")}</span>
              {slot.reason.text}
            </p>
          )}
        </div>
      </div>

      <div className="ml-[38px]">
        <NoticeList notices={slot.notices} label={t("plan.notices")} />

        {slot.access_notes.length > 0 && (
          <div className="mt-2">
            <p className="plan-section-label">{t("plan.access")}</p>
            <NoticeList notices={slot.access_notes} label={t("plan.access")} />
          </div>
        )}

        {slot.tozan?.required && (
          <div className="tozan-box mt-2" data-testid="plan-tozan">
            <p className="text-foreground" style={{ fontSize: "13px" }}>
              {t("plan.tozan")}
            </p>
            {slot.tozan.note && (
              <p className="text-body" style={{ fontSize: "12px" }}>
                {slot.tozan.note}
              </p>
            )}
            <ul className="mt-1 flex flex-col gap-0.5" style={{ fontSize: "12px" }}>
              {slot.tozan.links.map((l) => (
                <li key={l.url}>
                  <ExtLink link={l} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {(slot.links.length > 0 || slot.maps_url) && (
          <div className="mt-2" style={{ fontSize: "12px" }}>
            {slot.links.length > 0 && (
              <ul className="flex flex-col gap-0.5">
                {slot.links.map((l) => (
                  <li key={l.url}>
                    <span className="text-muted-foreground">{t("plan.official")}</span>
                    <ExtLink link={l} />
                  </li>
                ))}
              </ul>
            )}
            {slot.maps_url && (
              <a
                href={slot.maps_url}
                target="_blank"
                rel="noopener noreferrer"
                className="plan-link inline-flex items-center gap-1 mt-1"
              >
                <MapPin size={12} aria-hidden />
                {t("plan.gmaps")}
                <span className="sr-only">{t("plan.new_tab")}</span>
              </a>
            )}
            {slot.maps_url && slot.point?.label && (
              <span className="ml-1 text-muted-foreground">{t("paren", { x: slot.point.label })}</span>
            )}
          </div>
        )}

        <div className="mt-3 flex flex-wrap items-center gap-2" hidden={readOnly}>
          <button
            type="button"
            className={`plan-action ${slot.pinned ? "is-on" : ""}`}
            aria-pressed={slot.pinned}
            aria-label={
              t(slot.pinned ? "plan.unpin_aria" : "plan.pin_aria", { title: slot.title })
            }
            disabled={disabled}
            onClick={() =>
              onAction(
                slot.pinned
                  ? { kind: "unpin", slot: slot.slot }
                  : { kind: "pin", slot: slot.slot, activity_id: slot.activity_id! },
              )
            }
          >
            <Pin size={13} aria-hidden />
            {t(slot.pinned ? "plan.pinned" : "plan.pin")}
          </button>
          <button
            type="button"
            className="plan-action"
            aria-expanded={removing}
            aria-label={t("plan.remove_aria", { title: slot.title })}
            disabled={disabled}
            onClick={() => setRemoving((v) => !v)}
          >
            <X size={13} aria-hidden />
            {t("plan.remove")}
          </button>
        </div>

        {removing && !readOnly && (
          <div
            ref={removeRef}
            className="remove-box mt-2"
            role="group"
            aria-label={t("plan.remove_reasons")}
            data-testid="plan-remove-reasons"
          >
            <p className="text-body" style={{ fontSize: "12px" }}>
              {t("plan.remove_lead")}
            </p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {REMOVE_REASONS.map((r) => (
                <button
                  key={r.reason}
                  type="button"
                  className="plan-chip is-small"
                  disabled={disabled}
                  onClick={() => {
                    setRemoving(false);
                    onAction({
                      kind: "remove",
                      activity_id: slot.activity_id!,
                      reason: r.reason,
                    });
                  }}
                >
                  {t(r.key)}
                </button>
              ))}
              <button
                type="button"
                className="plan-chip is-small is-ghost"
                onClick={() => setRemoving(false)}
              >
                {t("plan.cancel")}
              </button>
            </div>
          </div>
        )}
      </div>
    </article>
  );
}

// ---------------------------------------------------------------------------
// 折りたたみ（入れなかった体験・当日に確かめること）と注記
// ---------------------------------------------------------------------------

function ExcludedList({ items }: { items: Excluded[] }) {
  if (items.length === 0) return null;
  return (
    <details className="plan-fold-section" data-testid="plan-excluded">
      <summary>{t("plan.excluded", { n: items.length })}</summary>
      <ul className="flex flex-col gap-3 mt-2">
        {items.map((x) => (
          <li key={x.activity_id}>
            <p className="text-foreground" style={{ fontSize: "13px" }}>
              {x.title}
            </p>
            <p
              className="mt-0.5 flex items-start gap-1.5 text-body"
              style={{ fontSize: "12px", lineHeight: 1.6 }}
            >
              <LevelTag level={x.reason.level} />
              <span className="min-w-0 flex-1">{x.reason.text}</span>
            </p>
            {x.alternatives.length > 0 && (
              <ul
                className="mt-1 ml-1 flex flex-col gap-0.5"
                style={{ fontSize: "12px" }}
              >
                {x.alternatives.map((a) => (
                  <li key={a.activity_id} className="text-body">
                    <span className="text-muted-foreground">{t("plan.instead")}</span>
                    {a.title}
                    {a.note && (
                      <span className="text-muted-foreground">{t("paren", { x: a.note })}</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** 外した体験（新しい順）。「戻す」で候補に戻す（restore）。元に戻すとは別で、順番に関係なく選べる。 */
function DismissedList({
  items,
  disabled,
  onAction,
  readOnly = false,
}: {
  items: DismissedItem[];
  disabled: boolean;
  onAction: (a: PlanAction) => void;
  /** 読み取り専用：「戻す」を出さない。 */
  readOnly?: boolean;
}) {
  if (items.length === 0) return null;
  return (
    <details className="plan-fold-section" data-testid="plan-dismissed">
      <summary>{t("plan.dismissed", { n: items.length })}</summary>
      <ul className="flex flex-col gap-2 mt-2">
        {items.map((x) => (
          <li
            key={x.activity_id}
            className="flex items-center gap-2"
            data-testid="plan-dismissed-item"
          >
            <div className="min-w-0 flex-1">
              <p className="text-foreground" style={{ fontSize: "13px" }}>
                {x.title}
              </p>
              {x.reason_label && (
                <p className="text-muted-foreground" style={{ fontSize: "12px" }}>
                  {t("plan.dismissed_reason")}
                  {x.reason_label}
                </p>
              )}
            </div>
            <button
              type="button"
              className="plan-action shrink-0"
              hidden={readOnly}
              disabled={disabled}
              aria-label={t("plan.restore_aria", { title: x.title })}
              onClick={() => onAction({ kind: "restore", activity_id: x.activity_id })}
            >
              <Undo2 size={13} aria-hidden />
              {t("plan.restore")}
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}

function DayChecks({ items }: { items: Notice[] }) {
  if (items.length === 0) return null;
  return (
    <details className="plan-fold-section" data-testid="plan-day-checks">
      <summary>{t("plan.day_checks", { n: items.length })}</summary>
      <ul className="flex flex-col gap-1.5 mt-2">
        {items.map((n) => (
          <NoticeItem
            key={n.rule_id}
            notice={n}
            extra={
              n.applies_to && n.applies_to.length > 0 ? (
                <p className="text-muted-foreground mt-0.5" style={{ fontSize: "11px" }}>
                  {t("plan.applies_to")}
                  {n.applies_to.map(circled).join("")}
                </p>
              ) : null
            }
          />
        ))}
      </ul>
    </details>
  );
}

/**
 * 別の日の相談を新しい会話で始める勧め（設計書 2026-10-17 §5.3）。パネル・オーバーレイの行程と、
 * チャット側のプランの塊（スマホはここでしか見えない）の両方に出す。
 */
export function NewConversationSuggest({ controls }: { controls: PlanControls }) {
  const { t } = useLang();
  const { plan, busy, onNewConversation } = controls;
  if (!plan.suggest_new_conversation || !onNewConversation) return null;
  return (
    <div className="flex flex-col gap-2" data-testid="plan-new-conversation">
      <p className="text-body" style={{ fontSize: "12px" }}>
        {t("plan.new_conv_lead")}
      </p>
      <button
        type="button"
        className="plan-action self-start"
        style={{ minHeight: "44px" }}
        onClick={onNewConversation}
        disabled={busy}
      >
        {t("plan.new_conv")}
      </button>
    </div>
  );
}

/** 注記。地図の下の1行と同じ内容は重ねて出さない（payload は組んだときの言語なので両方と比べる）。 */
function Notes({ notes }: { notes: string[] }) {
  const captions = [mapCaption("ja"), mapCaption("en")];
  const rest = notes.filter((n) => !captions.some((c) => c.includes(n)));
  if (rest.length === 0) return null;
  return (
    <ul
      className="flex flex-col gap-0.5 text-muted-foreground"
      style={{ fontSize: "12px" }}
      data-testid="plan-notes"
    >
      {rest.map((n) => (
        <li key={n}>※ {n}</li>
      ))}
    </ul>
  );
}

function ChangeBar({
  plan,
  busy,
  canUndo,
  onUndo,
  error,
}: Omit<PlanControls, "onAction">) {
  if (!plan.change_note && !canUndo && !error) return null;
  return (
    <div className="change-bar" data-testid="plan-change-bar">
      {error ? (
        <p
          role="alert"
          className="flex-1 min-w-0 text-destructive"
          style={{ fontSize: "12px" }}
        >
          {error}
        </p>
      ) : (
        <p
          className="flex-1 min-w-0 text-body"
          style={{ fontSize: "12px" }}
          aria-live="polite"
          data-testid="plan-change-note"
        >
          {plan.change_note ?? ""}
        </p>
      )}
      {canUndo && (
        <button
          type="button"
          className="plan-action shrink-0"
          onClick={onUndo}
          disabled={busy}
          data-testid="plan-undo"
        >
          <RotateCcw size={13} aria-hidden />
          {t("plan.undo")}
        </button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 「このプランを登録」（§5.1）
// ---------------------------------------------------------------------------

/** 登録ボタン。status ok で snapshot_id が分かるときだけ出す。結果はその場の1行（止めない）。 */
function SavePlan({
  plan,
  onSave,
  saveState = "idle",
  snapshotId,
  disabled,
}: {
  plan: PlanPayload;
  onSave?: () => void;
  saveState?: SaveState;
  snapshotId?: number | null;
  disabled: boolean;
}) {
  if (!onSave || plan.status !== "ok" || (snapshotId ?? plan.snapshot_id) == null) return null;
  const done = saveState === "saved" || saveState === "duplicate";
  return (
    <div className="save-plan flex flex-wrap items-center gap-2" data-testid="plan-save">
      {done ? (
        <p
          className="inline-flex items-center gap-1.5 text-foreground"
          style={{ fontSize: "14px", minHeight: "44px" }}
          role="status"
        >
          <Check size={16} aria-hidden />
          {t(saveState === "saved" ? "plan.saved" : "plan.already_saved")}
          <span className="text-muted-foreground" style={{ fontSize: "12px" }}>
            {t("plan.saved_where")}
          </span>
        </p>
      ) : (
        <>
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-full bg-surface-dark text-on-dark px-5"
            style={{ fontSize: "14px", minHeight: "44px" }}
            onClick={onSave}
            disabled={disabled || saveState === "saving"}
            aria-busy={saveState === "saving"}
          >
            <BookmarkPlus size={16} aria-hidden />
            {t("plan.save")}
          </button>
          {saveState === "error" && (
            <p role="alert" className="text-destructive" style={{ fontSize: "12px" }}>
              {t("plan.save_failed")}
            </p>
          )}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 行程（カードの一覧）。パソコンのパネルとスマホの「行程」タブで共通
// ---------------------------------------------------------------------------

function Itinerary({
  controls,
  activeNo,
  onFocusCard,
  registerCard,
  clickToFocus,
  readOnly = false,
  onSave,
  saveState,
  snapshotId,
}: PlanSaveProps & {
  controls: PlanControls;
  clickToFocus: boolean;
  activeNo: number | null;
  onFocusCard: (no: number) => void;
  registerCard: (no: number, el: HTMLElement | null) => void;
}) {
  const { plan, busy, onAction } = controls;
  const groups = groupSlots(plan.slots);
  return (
    <div className="flex flex-col gap-5 px-4 pt-3 pb-8">
      {!readOnly && <NewConversationSuggest controls={controls} />}
      <div className="flex flex-col gap-2">
        <Assumptions plan={plan} disabled={busy} onAction={onAction} readOnly={readOnly} />
        <WeatherLine plan={plan} />
      </div>

      <section aria-label={t("plan.itinerary")} className="flex flex-col gap-4" data-testid="plan-slots">
        {groups.map((g) => (
          <div key={`${g.slot}-${g.items[0].no}`}>
            <h3 className="slot-heading">{g.heading}</h3>
            <div className="flex flex-col gap-2">
              {g.items.map((s) => (
                <SlotCard
                  key={`${s.no}-${s.activity_id ?? s.kind}`}
                  slot={s}
                  active={activeNo === s.no}
                  disabled={busy}
                  onAction={onAction}
                  onFocus={onFocusCard}
                  cardRef={(el) => registerCard(s.no, el)}
                  clickToFocus={clickToFocus}
                  readOnly={readOnly}
                />
              ))}
            </div>
          </div>
        ))}
        {groups.length === 0 && (
          <p className="text-muted-foreground" style={{ fontSize: "13px" }}>
            {t("plan.nothing")}
          </p>
        )}
      </section>

      {!readOnly && (
        <SavePlan
          plan={plan}
          onSave={onSave}
          saveState={saveState}
          snapshotId={snapshotId}
          disabled={busy}
        />
      )}

      {!readOnly && <PlanChips plan={plan} disabled={busy} onAction={onAction} />}

      <div className="flex flex-col gap-2">
        <DayChecks items={plan.day_checks} />
        <ExcludedList items={plan.excluded} />
        <DismissedList
          items={plan.dismissed_items ?? []}
          disabled={busy}
          onAction={onAction}
          readOnly={readOnly}
        />
      </div>
      <Notes notes={plan.notes} />
    </div>
  );
}

function mapPoints(plan: PlanPayload): MapPoint[] {
  return plan.slots
    .filter((s) => s.point)
    .map((s) => ({
      no: s.no,
      lat: s.point!.lat,
      lon: s.point!.lon,
      title: s.title,
      label: s.point!.label,
    }));
}

function MapBlock({
  plan,
  focus,
  activeNo,
  onSelect,
  className,
  fill = false,
  route,
}: {
  plan: PlanPayload;
  focus: { no: number; seq: number } | null;
  activeNo: number | null;
  onSelect: (no: number) => void;
  className: string;
  /** 親の残りの高さを埋める（スマホの地図タブ）。 */
  fill?: boolean;
  /** ルート検索（§6.3）。無ければ今までどおり。 */
  route?: RouteSearch;
}) {
  return (
    <div className={`flex flex-col ${fill ? "flex-1 min-h-0" : ""}`}>
      {route && <RouteControls route={route} />}
      <Suspense
        fallback={
          <div className={`${className} map-placeholder`} aria-hidden>
            {t("plan.map_loading")}
          </div>
        }
      >
        <PlanMap
          points={mapPoints(plan)}
          focus={focus}
          activeNo={activeNo}
          onSelect={onSelect}
          className={`${className} plan-map`}
          legs={route?.legs}
          origin={route?.origin}
          pickingOrigin={route?.picking}
          onPickOrigin={route?.pick}
        />
      </Suspense>
      {route && <RouteNotes route={route} />}
      <p className="map-caption" data-testid="plan-map-caption">
        {mapCaption()}
      </p>
    </div>
  );
}

function PlanTitle({ plan, as = "h2" }: { plan: PlanPayload; as?: "h2" | "p" }) {
  const date = dateLabel(plan);
  const Tag = as;
  return (
    <div className="min-w-0">
      <Tag className="plan-title truncate">{date ?? t("plan.title")}</Tag>
      {plan.area?.name && (
        <p className="text-muted-foreground truncate" style={{ fontSize: "12px" }}>
          {plan.area.name}
        </p>
      )}
    </div>
  );
}

/** ピンとカードの対応（双方向）。 */
function useCardMapLink() {
  const cards = useRef(new Map<number, HTMLElement>());
  const [activeNo, setActiveNo] = useState<number | null>(null);
  const [focus, setFocus] = useState<{ no: number; seq: number } | null>(null);
  const registerCard = (no: number, el: HTMLElement | null) => {
    if (el) cards.current.set(no, el);
    else cards.current.delete(no);
  };
  const focusCard = (no: number) => {
    setActiveNo(no);
    setFocus((f) => ({ no, seq: (f?.seq ?? 0) + 1 }));
  };
  const scrollToCard = (no: number) => {
    setActiveNo(no);
    const el = cards.current.get(no);
    el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  return { activeNo, focus, registerCard, focusCard, scrollToCard, cards };
}

// ---------------------------------------------------------------------------
// パソコン: 右側のパネル
// ---------------------------------------------------------------------------

export function PlanPanel({
  controls,
  onClose,
  readOnly = false,
  onSave,
  saveState,
  snapshotId,
  conversationId,
  onAuthError,
}: PlanSaveProps & {
  controls: PlanControls;
  onClose: () => void;
}) {
  useLang();
  const { plan, busy } = controls;
  const link = useCardMapLink();
  const route = useRouteSearch(conversationId, snapshotId ?? plan.snapshot_id, onAuthError, plan.plan_state.conditions.has_car.value !== false);
  return (
    <aside
      aria-label={t("plan.title")}
      data-testid="plan-panel"
      className="plan-panel h-full flex flex-col min-h-0 bg-background border-l border-border"
    >
      <header className="flex items-center gap-3 px-4 h-14 shrink-0 border-b border-border">
        <PlanTitle plan={plan} />
        <span className="flex-1" />
        {busy && (
          <span
            className="flex items-center gap-1 text-muted-foreground"
            style={{ fontSize: "12px" }}
            role="status"
          >
            <Loader2 size={14} className="animate-spin" aria-hidden />
            {t("plan.updating")}
          </span>
        )}
        <button
          type="button"
          onClick={onClose}
          aria-label={t("plan.close")}
          className="icon-button"
          data-testid="plan-close"
          hidden={readOnly}
        >
          <X size={18} />
        </button>
      </header>
      {!readOnly && <ChangeBar {...controls} />}
      <div className="shrink-0 px-4 pt-3 pb-1 border-b border-border">
        <MapBlock
          plan={plan}
          focus={link.focus}
          activeNo={link.activeNo}
          onSelect={link.scrollToCard}
          className="h-[28vh] min-h-[180px] max-h-[300px]"
          route={route}
        />
      </div>
      <div
        className={`flex-1 min-h-0 overflow-y-auto ${busy ? "opacity-70" : ""}`}
        data-testid="plan-scroll"
      >
        <Itinerary
          controls={controls}
          readOnly={readOnly}
          onSave={onSave}
          saveState={saveState}
          snapshotId={snapshotId}
          clickToFocus
          activeNo={link.activeNo}
          onFocusCard={link.focusCard}
          registerCard={link.registerCard}
        />
      </div>
    </aside>
  );
}

// ---------------------------------------------------------------------------
// スマホ: 全画面（行程／地図の2タブ）
// ---------------------------------------------------------------------------

export function PlanOverlay({
  controls,
  onClose,
  onSave,
  saveState,
  snapshotId,
  conversationId,
  onAuthError,
}: Omit<PlanSaveProps, "readOnly"> & {
  controls: PlanControls;
  onClose: () => void;
}) {
  useLang();
  const { plan, busy } = controls;
  const [tab, setTab] = useState<"list" | "map">("list");
  const link = useCardMapLink();
  const route = useRouteSearch(conversationId, snapshotId ?? plan.snapshot_id, onAuthError, plan.plan_state.conditions.has_car.value !== false);
  const backRef = useRef<HTMLButtonElement>(null);
  const tabsId = useId();

  useEffect(() => {
    backRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  // 地図タブでピンを押したら、行程タブのそのカードへ。
  const [pendingScroll, setPendingScroll] = useState<number | null>(null);
  useEffect(() => {
    if (tab !== "list" || pendingScroll === null) return;
    link.scrollToCard(pendingScroll);
    setPendingScroll(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, pendingScroll]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("plan.title")}
      data-testid="plan-overlay"
      className="fixed inset-0 z-50 flex flex-col bg-background"
    >
      <header className="flex items-center gap-2 px-2 h-14 shrink-0 border-b border-border">
        <button
          ref={backRef}
          type="button"
          onClick={onClose}
          className="back-button"
          data-testid="plan-overlay-back"
        >
          <ArrowLeft size={18} aria-hidden />
          {t("plan.back_to_chat")}
        </button>
        <span className="flex-1" />
        <div className="text-right">
          <PlanTitle plan={plan} as="p" />
        </div>
        {busy && (
          <Loader2
            size={16}
            className="animate-spin text-muted-foreground mr-1"
            aria-label={t("plan.updating")}
          />
        )}
      </header>
      <div
        role="tablist"
        aria-label={t("plan.view")}
        className="flex shrink-0 gap-1 px-4 pt-2"
      >
        {(
          [
            ["list", t("plan.tab_list")],
            ["map", t("plan.tab_map")],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            id={`${tabsId}-${key}`}
            aria-selected={tab === key}
            aria-controls={`${tabsId}-${key}-panel`}
            className="plan-tab"
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <ChangeBar {...controls} />
      {tab === "list" ? (
        <div
          role="tabpanel"
          id={`${tabsId}-list-panel`}
          aria-labelledby={`${tabsId}-list`}
          className="flex-1 min-h-0 overflow-y-auto"
        >
          <Itinerary
            controls={controls}
            onSave={onSave}
            saveState={saveState}
            snapshotId={snapshotId}
            clickToFocus={false}
            activeNo={link.activeNo}
            onFocusCard={(no) => {
              link.focusCard(no);
              setTab("map");
            }}
            registerCard={link.registerCard}
          />
        </div>
      ) : (
        <div
          role="tabpanel"
          id={`${tabsId}-map-panel`}
          aria-labelledby={`${tabsId}-map`}
          className="flex-1 min-h-0 flex flex-col px-4 pt-3 pb-4"
        >
          <MapBlock
            plan={plan}
            focus={link.focus}
            activeNo={link.activeNo}
            onSelect={(no) => {
              setPendingScroll(no);
              setTab("list");
            }}
            className="flex-1 min-h-[240px]"
            fill
            route={route}
          />
          <ol className="mt-2 flex flex-col gap-0.5" style={{ fontSize: "12px" }}>
            {plan.slots
              .filter((s) => s.kind === "activity")
              .map((s) => (
                <li key={s.no} className="text-body truncate">
                  {circled(s.no)} {s.title}
                </li>
              ))}
          </ol>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// スマホ: 会話の中の要約カード
// ---------------------------------------------------------------------------

export function PlanSummaryCard({
  plan,
  onOpen,
}: {
  plan: PlanPayload;
  onOpen: () => void;
}) {
  const { lang } = useLang();
  const groups = groupSlots(plan.slots);
  const cautions = countCautions(plan);
  const checks = plan.day_checks.length;
  return (
    <section
      className="summary-card"
      aria-label={t("plan.summary")}
      data-testid="plan-summary"
    >
      <p className="text-foreground" style={{ fontSize: "14px" }}>
        {dateLabel(plan) ?? t("plan.title")}
        {plan.area?.name && (
          <span className="text-muted-foreground ml-2">{plan.area.name}</span>
        )}
      </p>
      <ul className="mt-2 flex flex-col gap-1">
        {groups.map((g) => (
          <li
            key={`${g.slot}-${g.items[0].no}`}
            className="flex items-baseline gap-2"
            style={{ fontSize: "13px" }}
          >
            {/* 英語の枠名（Afternoon）は長いので幅を広げる（計画6 Task 5） */}
            <span className={`${lang === "en" ? "w-20" : "w-14"} shrink-0 text-muted-foreground`}>
              {g.heading}
            </span>
            <span className="min-w-0 flex-1 flex flex-col gap-0.5 text-body">
              {g.items.map((s) => (
                <span key={s.no}>
                  {circled(s.no)} {s.title}
                </span>
              ))}
              {slotFreeNote(g.items) && (
                <span className="free-note" data-testid="plan-summary-free-note">
                  {slotFreeNote(g.items)}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {(cautions > 0 || checks > 0) && (
        <p
          className="mt-2 text-body"
          style={{ fontSize: "12px" }}
          data-testid="plan-summary-cautions"
        >
          {cautions > 0 && (
            <span className="level-tag level-caution mr-1">
              {t("plan.summary_cautions", { n: cautions })}
            </span>
          )}
          {checks > 0 && (
            <span className="level-tag level-check">
              {t("plan.summary_checks", { n: checks })}
            </span>
          )}
        </p>
      )}
      <button
        type="button"
        className="mt-3 w-full rounded-full bg-surface-dark text-on-dark py-2.5"
        style={{ fontSize: "14px" }}
        onClick={onOpen}
        data-testid="plan-summary-open"
      >
        {t("plan.view_full")}
      </button>
    </section>
  );
}
