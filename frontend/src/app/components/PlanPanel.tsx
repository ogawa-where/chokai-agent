// 森と湧水：直し方は白地のチップ、要約の日付は明朝、操作は苔色の罫で示す。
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
// 外へ出す部品（PlanPanel・PlanOverlay・PlanSummaryCard・PlanChips・NewConversationSuggest）が useLang() で購読し、中の小部品は親と一緒に描き直す（モジュールの t を読む）。
import { activityImage, useImageManifest } from "../lib/images";
import {
  type ReactNode,
  Suspense,
  lazy,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import {
  ArrowLeft,
  BookmarkPlus,
  Check,
  Loader2,
  RotateCcw,
  Undo2,
  X,
} from "lucide-react";

import { t, useLang } from "../lib/i18n";
import {
  mapCaption,
  dateLabel,
  countCautions,
  groupSlots,
  slotFreeNote,
  type DismissedItem,
  type PlanAction,
  type PlanPayload,
} from "../lib/plan";
import { PlanItinerary } from "./PlanItinerary";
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

const CIRCLED = "①②③④⑤⑥⑦⑧⑨";
// 番号なし（no=0：昼食・休憩など）は印を付けない（「0」と出さない）。
const circled = (n: number) => (n <= 0 ? "" : (CIRCLED[n - 1] ?? `${n}`));

// ---------------------------------------------------------------------------
// 直し方のチップ（日付のチップを含む）
// ---------------------------------------------------------------------------

export function PlanChips({
  plan,
  disabled,
  onAction,
  label,
  extra,
}: {
  plan: PlanPayload;
  disabled: boolean;
  onAction: (a: PlanAction) => void;
  label?: string;
  extra?: ReactNode;
}) {
  const { t } = useLang();
  const heading = label ?? t("plan.chips");
  // 条件のチップ（💪 体力・🚗 車・♨ 関心）と同じ操作のものは出さない（研究者の判断 2026-10-20）。
  // 残るのはほかの地域で・どれを中心に・ペットなし・急な道を避ける。
  const chips =
    plan.status === "ok"
      ? plan.chips.filter(
          (c) => !["easier", "harder", "no_car", "rain_mode", "fair_mode"].includes(c.id) && !c.id.startsWith("more:"),
        )
      : [];
  const dates = plan.date_chips ?? [];
  // 出発時刻を聞く（need_time）。日付のチップと同じ見た目・同じ送り方（chip_id "time:840" など）。
  const times = plan.status === "need_time" ? (plan.time_chips ?? []) : [];
  if (chips.length === 0 && dates.length === 0 && times.length === 0 && !extra) return null;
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
        {extra}
      </div>
    </div>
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
            className="inline-flex items-center gap-1.5 rounded-lg border border-primary bg-card text-primary px-5"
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
  return (
    <div className="flex flex-col gap-5 px-4 pt-3 pb-8">
      {!readOnly && <NewConversationSuggest controls={controls} />}
      <PlanItinerary showHeading={false} plan={plan} busy={busy} readOnly={readOnly} onAction={onAction}
        activeNo={activeNo} registerCard={registerCard}
        onFocusCard={clickToFocus ? onFocusCard : undefined} />
      {!readOnly && <SavePlan plan={plan} onSave={onSave} saveState={saveState} snapshotId={snapshotId} disabled={busy} />}
      <DismissedList items={plan.dismissed_items ?? []} disabled={busy} onAction={onAction} readOnly={readOnly} />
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
    backRef.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      // 設計書 2026-10-20 計画11：詳細の Escape は詳細だけを閉じる。
      const target = e.target instanceof Element ? e.target : document.activeElement;
      if (e.key === "Escape" && !e.defaultPrevented &&
        target?.closest('[role="dialog"]')?.getAttribute("data-testid") === "plan-overlay") onClose();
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
  useImageManifest();
  const image = plan.slots
    .filter((slot) => slot.kind === "activity")
    .map((slot) => activityImage(slot.activity_id))
    .find((image) => image !== null);
  const groups = groupSlots(plan.slots);
  const cautions = countCautions(plan);
  const checks = plan.day_checks.length;
  return (
    <section
      className="summary-card"
      aria-label={t("plan.summary")}
      data-testid="plan-summary"
    >
      {/* サムネイルは見出しの右端（行程の一覧を右に押さない。実機 2026-10-21） */}
      <div className="flex items-start justify-between gap-2">
        <p className="text-foreground font-[family-name:var(--font-serif)]" style={{ fontSize: "14px" }}>
          {dateLabel(plan) ?? t("plan.title")}
          {plan.area?.name && (
            <span className="block text-muted-foreground font-[family-name:var(--font-sans)] text-[13px]">{plan.area.name}</span>
          )}
        </p>
        {image && (
          <img
            src={image.url}
            alt={image.alt}
            width={64}
            height={48}
            loading="lazy"
            className="shrink-0 rounded-[4px] object-cover"
          />
        )}
      </div>
      <ul className="mt-2 flex flex-col gap-1">
        {groups.map((g) => (
          <li
            key={`${g.slot}-${g.items[0].no}`}
            className="flex items-baseline gap-2"
            style={{ fontSize: "13px" }}
          >
            {/* 英語の枠名（Afternoon）は長いので幅を広げる（計画6 Task 5） */}
            <span
              className={`${lang === "en" ? "w-20" : "w-14"} shrink-0 text-muted-foreground`}
            >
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
        className="mt-3 min-h-[44px] w-full rounded-lg border border-primary bg-card text-primary py-2.5"
        style={{ fontSize: "14px" }}
        onClick={onOpen}
        data-testid="plan-summary-open"
      >
        {t("plan.view_full")}
      </button>
    </section>
  );
}
