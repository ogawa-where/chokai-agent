import { hasLunchDetail } from "../lib/plan";
// 行程の題はゴシック、操作は輪郭で示す。
// プランのパネル（18編 §4.1・§4.2、21編 §8）。
//
// - PlanPanel: パソコン（幅1024px以上）の右側のパネル。上に地図、下に枠ごとのカード。
// - PlanOverlay: スマホのシート表示（常設の地図と時間軸）。
// - PlanSummaryCard: スマホの会話の中に出す要約カード。
// - PlanChips: 直し方のチップ（会話の中とパネルの両方で使う）。
//
// 注意・理由はサーバの文をそのまま出す。変化の帯と undo の操作は表示しない。
// 操作はすべて onAction（POST /plan）に渡す。会話（/chat）には送らない。
//
// 登録とマイプラン（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1）:
// - onSave / saveState: 「このプランを登録」（status ok で snapshot_id が分かるときだけ）。
//   押した後は「登録しました」／同じ内容なら「登録済みです」をその場に出す（止めない）。
// ルート検索: snapshot の出発地・到着地から自動表示する。RouteControls で地点を変更する。
// 読み取り専用（マイプラン）では経路を表示し、地点変更の入口は出さない。
//
// - readOnly: マイプランの詳細。登録時の payload をそのまま描き、チップ・外す・固定・
//   前提の切り替え・登録ボタンなど操作は出さない。
//
// 英語（spec §7・計画6 Task 5）: 枠の文（見出し・ボタン・注記）は lib/i18n の t。payload の文は
// 組んだときの言語のまま出す（言語を切り替えても表示中のプランは変えない。Review Focus 5）。
// 外へ出す部品（PlanPanel・PlanOverlay・PlanSummaryCard・PlanChips・NewConversationSuggest）が useLang() で購読し、中の小部品は親と一緒に描き直す（モジュールの t を読む）。
import {
  PLAN_ROW_STAGGER_MS,
  PLAN_ROW_FADE_MS,
  PLAN_ROWS_MAX_MS,
} from "../lib/revealTiming";
import { activityImage, useImageManifest } from "../lib/images";
import {
  type ReactNode,
  type CSSProperties,
  Suspense,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { useBackToClose } from "../lib/useBackToClose";
import { Loader2, X } from "lucide-react";

import { t, useLang } from "../lib/i18n";
import {
  dateLabel,
  groupSlots,
  type DismissedItem,
  type PlanAction,
  type PlanPayload,
} from "../lib/plan";
import { NoPlanDetails, PlanItinerary } from "./PlanItinerary";
import type { MapPoint } from "./PlanMap";
import { RouteControls } from "./RouteControls";
import { keepHyphenated } from "../lib/nowrap";
import { type Item, type RouteRowProps, ConditionSummary } from "./ConditionList";
import { useRouteSearch, type RouteSearch } from "../lib/useRouteSearch";

import { logEvent } from "../lib/events";
import { timelineLegs, type TimelineLeg } from "../lib/timeline";

import PlanMap from "./LazyPlanMap";

export interface PlanControls {
  plan: PlanPayload;
  proposalNavigation?: ReactNode;
  comparison?: ReactNode;
  historical?: boolean;
  busy: boolean;
  error: string | null;

  onAction: (action: PlanAction) => void;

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
  const filteredChips =
    plan.status === "ok" || plan.status === "no_plan"
      ? plan.chips.filter(
          (c) =>
            !["easier", "harder", "no_car", "rain_mode", "fair_mode"].includes(c.id) &&
            !c.id.startsWith("more:"),
        )
      : [];
  const chips =
    plan.question?.kind === "edit"
      ? []
      : plan.first_ok
        ? filteredChips
        : filteredChips.slice(0, 2);
  const dates = plan.date_chips ?? [];
  // 出発時刻を聞く（need_time）。日付のチップと同じ見た目・同じ送り方（chip_id "time:840" など）。
  const times = plan.status === "need_time" ? (plan.time_chips ?? []) : [];
  if (chips.length === 0 && dates.length === 0 && times.length === 0 && !extra)
    return null;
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
      ) : plan.first_ok && plan.question?.kind !== "edit" ? (
        <p className="plan-section-label">{heading}</p>
      ) : null}
      <div className="plan-correction-list">
        {times.map((c) => (
          <button
            key={c.id}
            type="button"
            className="condition-pill"
            disabled={disabled}
            onClick={() => onAction({ kind: "chip", chip_id: c.id })}
          >
            {keepHyphenated(c.label)}
          </button>
        ))}
        {dates.map((c) => (
          <button
            key={c.id}
            type="button"
            className="condition-pill"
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
            className="condition-pill plan-correction-link"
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
              <p className="text-foreground" style={{ fontSize: "14px" }}>
                {x.title}
              </p>
              {x.reason_label && (
                <p className="text-muted-foreground" style={{ fontSize: "14px" }}>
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
      <p className="text-body" style={{ fontSize: "14px" }}>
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
  if (!onSave || plan.status !== "ok" || (snapshotId ?? plan.snapshot_id) == null)
    return null;
  const done = saveState === "saved" || saveState === "duplicate";
  return (
    <div className="save-plan flex flex-wrap items-center gap-2" data-testid="plan-save">
      {done ? (
        <p
          className="inline-flex items-center gap-1.5 text-foreground"
          style={{ fontSize: "14px", minHeight: "44px" }}
          role="status"
        >
          {t(saveState === "saved" ? "plan.saved" : "plan.already_saved")}
          <span className="text-muted-foreground" style={{ fontSize: "14px" }}>
            {t("plan.saved_where")}
          </span>
        </p>
      ) : (
        <>
          <button
            type="button"
            className="inline-flex items-center rounded-lg border border-primary bg-card text-primary px-5"
            style={{ fontSize: "14px", minHeight: "44px" }}
            onClick={onSave}
            disabled={disabled || saveState === "saving"}
            aria-busy={saveState === "saving"}
          >
            <span role={saveState === "saving" ? "status" : undefined}>{t(saveState === "saving" ? "plan.saving" : "plan.save")}</span>
          </button>
          {saveState === "error" && (
            <p role="alert" className="text-destructive" style={{ fontSize: "14px" }}>
              {t("plan.save_failed")}
            </p>
          )}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 行程（カードの一覧）。パソコンのパネルとスマホのシートで共通
// ---------------------------------------------------------------------------

function Itinerary({
  controls,
  activeNo,
  detailNo,
  onDetailChange,
  onFocusCard,
  registerCard,
  clickToFocus,
  readOnly = false,
  onSave,
  saveState,
  snapshotId,
  conversationId,
  onFocusLeg,
  selectedLeg,
}: PlanSaveProps & {
  selectedLeg?: TimelineLeg | null;
  onFocusLeg?: (leg: TimelineLeg) => void;
  controls: PlanControls;
  clickToFocus: boolean;
  activeNo: number | null;
  detailNo: number | null;
  onDetailChange: (no: number | null) => void;
  onFocusCard: (no: number | null) => void;
  registerCard: (no: number, el: HTMLElement | null) => void;
}) {
  const { plan, busy, onAction } = controls;
  if (controls.comparison) return <>{controls.comparison}</>;
  return (
    <div className="flex flex-col gap-5 px-4 pt-3 pb-8">
      {!readOnly && !controls.historical && <NewConversationSuggest controls={controls} />}
      <PlanItinerary
        showHeading={false}
        plan={plan}
        busy={busy}
        readOnly={readOnly || controls.historical}
        onAction={onAction}
        activeNo={activeNo}
        detailNo={detailNo}
        onDetailChange={onDetailChange}
        registerCard={registerCard}
        onFocusCard={clickToFocus ? onFocusCard : undefined}
        onFocusLeg={onFocusLeg}
        selectedLeg={selectedLeg}
        conversationId={conversationId}
      />
      {!readOnly && (
        <SavePlan
          plan={plan}
          onSave={onSave}
          saveState={saveState}
          snapshotId={snapshotId}
          disabled={busy}
        />
      )}
      <DismissedList
        items={plan.dismissed_items ?? []}
        disabled={busy}
        onAction={onAction}
        readOnly={readOnly || controls.historical}
      />
    </div>
  );
}

function mapPoints(plan: PlanPayload): MapPoint[] {
  return groupSlots(plan.slots)
    .flatMap((g) => g.items)
    .filter((s) => s.point)
    .map((s) => ({
      no: s.no,
      lunch: s.kind === "lunch",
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
  selectedLeg,
  onClear,
  route,
  onRouteAction,
  routeOpen,
  routeDraft,
}: {
  routeOpen?: number;
  routeDraft?: Item[];
  selectedLeg?: TimelineLeg | null;
  onClear?: () => void;
  plan: PlanPayload;
  focus: { no: number; seq: number } | null;
  activeNo: number | null;
  onSelect: (no: number) => void;
  className: string;
  /** 親の残りの高さを埋める。 */
  fill?: boolean;
  /** ルート検索（§6.3）。無ければ今までどおり。 */
  route?: RouteSearch;
  onRouteAction?: (action: PlanAction) => void;
}) {
  return (
    <div className={`map-block flex flex-col ${fill ? "flex-[1_0_auto]" : ""}`}>
      <Suspense
        fallback={
          <div className={`${className} map-placeholder`} role="status">
            {t("plan.map_loading")}
          </div>
        }
      >
        <PlanMap
          autoLocate={plan.plan_state.origin?.kind === "here" || plan.plan_state.destination?.kind === "here"}
          planLegs={timelineLegs(plan).filter((leg) => {
            const planned = plan.plan_state.origin;
            const drawn = route ? route.origin : planned;
            const sameOrigin = planned?.lat === drawn?.lat && planned?.lon === drawn?.lon;
            return (leg.from_no !== 0 || sameOrigin) &&
              (leg.to_no !== 100 || !!plan.plan_state.destination || sameOrigin);
          })}
          selectedLeg={selectedLeg}
          showRoute={!!plan.plan_state.origin}
          onClear={onClear}
          destination={
            plan.plan_state.destination ??
            plan.plan_state.origin
          }
          points={mapPoints(plan)}
          focus={focus}
          activeNo={activeNo}
          onSelect={onSelect}
          className={`${className} plan-map`}
          legs={route?.legs}
          origin={route ? route.origin : plan.plan_state.origin}
          pickingOrigin={route?.picking}
          onPickOrigin={route?.pick}
        />
      </Suspense>
      {route && <RouteControls key={plan.snapshot_id} route={route} plan={plan} onAction={onRouteAction} openRequest={routeOpen} pending={routeDraft} />}
    </div>
  );
}

// 計画89：見出し（日付）／エリアと案の切り替え／条件の 1 行の要約（右端に「変える」）。
// 経路の出発・到着と移動手段は条件の一覧の行で直す（地図の下の操作の行は置かない）。
function PlanHeading({
  controls,
  as = "h2",
  trailing,
  editable,
  route,
  onOpenRoute,
  savedTitle,
}: {
  controls: PlanControls;
  as?: "h2" | "p";
  trailing?: ReactNode;
  /** マイプランの詳細：登録した名前（改名後の名前を含む）。あれば見出しにし、日付は副題に回す。 */
  savedTitle?: string;
  editable: boolean;
  route?: RouteSearch;
  onOpenRoute?: RouteRowProps["onOpenRoute"];
}) {
  const { plan, busy } = controls;
  const date = dateLabel(plan);
  // 名前に日付が入っている（既定の題）ときは副題に重ねて出さない。
  const subDate = savedTitle && date && !savedTitle.includes(date) ? date : null;
  const Tag = as;
  return (
    <div className="min-w-0 flex flex-col">
      <div className="flex items-center gap-2 min-h-11">
        <Tag className="plan-title whitespace-normal min-w-0 flex-1">{savedTitle || (date ? t("plan.dated_title", { date }) : t("plan.title"))}</Tag>
        {trailing}
      </div>
      {(subDate || plan.area?.name || controls.proposalNavigation) && (
        <div className="plan-heading-sub">
          {subDate && <p className="text-muted-foreground whitespace-normal min-w-0" style={{ fontSize: "14px" }}>{subDate}</p>}
          {plan.area?.name && (
            <p className="text-muted-foreground whitespace-normal min-w-0" style={{ fontSize: "14px" }}>
              {t("plan.area_label", { area: plan.area.name })}
            </p>
          )}
          {controls.proposalNavigation}
        </div>
      )}
      <ConditionSummary
        variant="header"
        plan={plan}
        disabled={busy}
        onAction={editable ? controls.onAction : undefined}
        route={route?.enabled ? route : undefined}
        onOpenRoute={editable && route?.enabled ? onOpenRoute : undefined}
      />
    </div>
  );
}

/** ピンとカードの対応（双方向）。 */
function useCardMapLink(plan: PlanPayload, conversationId?: number | null) {
  const [selectedLeg, setSelectedLeg] = useState<TimelineLeg | null>(null);
  const clear = () => {
    setActiveNo(null);
    setFocus(null);
    setSelectedLeg(null);
  };
  const focusLeg = (leg: TimelineLeg) => {
    setActiveNo(null);
    setFocus(null);
    setSelectedLeg((old) =>
      old?.from_no === leg.from_no && old.to_no === leg.to_no ? null : leg,
    );
  };
  const cards = useRef(new Map<number, HTMLElement>());
  const [detailNo, setDetailNo] = useState<number | null>(null);
  const [activeNo, setActiveNo] = useState<number | null>(null);
  const [focus, setFocus] = useState<{ no: number; seq: number } | null>(null);
  const registerCard = (no: number, el: HTMLElement | null) => {
    if (el) cards.current.set(no, el);
    else cards.current.delete(no);
  };
  const focusCard = (no: number | null) => {
    setSelectedLeg(null);
    if (no === null) {
      clear();
      return;
    }
    setActiveNo(no);
    setFocus((f) => ({ no, seq: (f?.seq ?? 0) + 1 }));
  };
  const scrollToCard = (no: number) => {
    focusCard(no);
    logEvent(conversationId, { kind: "pin", no });
    const el = cards.current.get(no);
    el?.scrollIntoView?.({
      behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "nearest",
    });
  };
  const openDetail = (no: number) => {
    scrollToCard(no);
    const slot = plan.slots.find((s) => s.no === no);
    if (no === 0 || no === 100 || !slot || (!(slot.kind === "activity" && slot.activity_id) && !hasLunchDetail(slot)))
      return;
    // 詳細を閉じたらカードへ戻す（BottomSheet が開く前のフォーカスを覚える）。
    cards.current.get(no)?.querySelector<HTMLButtonElement>("button")?.focus({ preventScroll: true });
    setDetailNo(no);
  };
  return {
    detailNo,
    setDetailNo,
    openDetail,
    selectedLeg,
    focusLeg,
    clear,
    activeNo,
    focus,
    registerCard,
    focusCard,
    scrollToCard,
    cards,
  };
}

// ---------------------------------------------------------------------------
// パソコン: 右側のパネル
// ---------------------------------------------------------------------------

// パネルとシートの準備は同じ順序で実行する。
function usePlanWorkspace(
  plan: PlanPayload,
  snapshotId: PlanSaveProps["snapshotId"],
  conversationId: PlanSaveProps["conversationId"],
  onAuthError: PlanSaveProps["onAuthError"],
) {
  const link = useCardMapLink(plan, conversationId);
  const route = useRouteSearch(
    conversationId,
    snapshotId ?? plan.snapshot_id,
    onAuthError,
    plan.plan_state.conditions.has_car.value !== false,
    plan.plan_state.origin ?? null,
  );
  const [routeOpen, setRouteOpen] = useState(0);
  const routeSave = useRef<((action: PlanAction) => void) | null>(null);
  const [routeDraft, setRouteDraft] = useState<Item[]>([]);
  const onOpenRoute = (save: (action: PlanAction) => void, pending: Item[]) => {
    routeSave.current = save;
    setRouteDraft(pending);
    setRouteOpen(n => n + 1);
  };
  return { link, route, routeOpen, routeSave, routeDraft, onOpenRoute };
}

export function PlanPanel({
  controls,
  onClose,
  readOnly = false,
  onSave,
  saveState,
  snapshotId,
  conversationId,
  onAuthError,
  savedTitle,
}: PlanSaveProps & {
  controls: PlanControls;
  onClose: () => void;
  savedTitle?: string;
}) {
  useLang();
  const { plan, busy } = controls;
  const { link, route, routeOpen, routeSave, routeDraft, onOpenRoute } = usePlanWorkspace(plan, snapshotId, conversationId, onAuthError);
  return (
    <aside
      aria-label={t("plan.title")}
      data-testid="plan-panel"
      className="plan-panel h-full flex flex-col min-h-0 bg-background border-l border-border"
    >
      <header className="px-4 pt-2 pb-1 shrink-0 border-b border-border">
        <PlanHeading
          controls={controls}
          savedTitle={savedTitle}
          editable={!readOnly && !controls.historical}
          route={route}
          onOpenRoute={onOpenRoute}
          trailing={<>
            {busy && (
              <span
                className="flex items-center gap-1 text-muted-foreground shrink-0"
                style={{ fontSize: "14px" }}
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
              className="icon-button shrink-0"
              data-testid="plan-close"
              hidden={readOnly}
            >
              <X size={18} />
            </button>
          </>}
        />
      </header>
      {controls.error && <p role="alert" className="route-walk-note">{controls.error}</p>}
      <div className="plan-workspace">
        <div className="plan-map-column shrink-0 px-4 pt-3 pb-1 border-b border-border">
          <MapBlock
            plan={plan}
            selectedLeg={link.selectedLeg}
            onClear={link.clear}
            focus={link.focus}
            activeNo={link.activeNo}
            onSelect={link.openDetail}
            className="h-[28vh] min-h-[180px] max-h-[300px]"
            route={route}
            routeOpen={routeOpen}
            routeDraft={routeDraft}
            onRouteAction={readOnly || controls.historical ? undefined : action => routeSave.current?.(action)}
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
            conversationId={conversationId}
            onFocusLeg={link.focusLeg}
            selectedLeg={link.selectedLeg}
            clickToFocus
            activeNo={link.activeNo}
            detailNo={link.detailNo}
            onDetailChange={link.setDetailNo}
            onFocusCard={link.focusCard}
            registerCard={link.registerCard}
          />
        </div>
      </div>
    </aside>
  );
}

// ---------------------------------------------------------------------------
// スマホ: 下からのシート（地図の下で時間軸をスクロール）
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
  const { link, route, routeOpen, routeSave, routeDraft, onOpenRoute } = usePlanWorkspace(plan, snapshotId, conversationId, onAuthError);
  const backRef = useRef<HTMLButtonElement>(null);

  const sheetRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useBackToClose(onClose);
  const drag = useRef<{ id: number; y: number; time: number } | null>(null);
  const [offset, setOffset] = useState(0);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const opener =
      document.querySelector<HTMLElement>('[data-testid="plan-summary-open"]') ??
      previous;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    backRef.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      // 詳細の Escape と Tab は詳細自身に任せる。
      const target = e.target instanceof Element ? e.target : document.activeElement;
      if (e.defaultPrevented || target?.closest('[role="dialog"]') !== sheetRef.current)
        return;
      if (e.key === "Escape") closeRef.current();
      if (e.key !== "Tab") return;
      const elements = Array.from(
        sheetRef.current?.querySelectorAll<HTMLElement>(
          'a[href], summary, button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]',
        ) ?? [],
      ).filter(
        (el) =>
          !el.closest("[hidden]") &&
          !(el.tagName === "SUMMARY" ? el.parentElement?.parentElement : el)?.closest(
            "details:not([open])",
          ),
      );
      const first = elements[0];
      const last = elements.at(-1);
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus({ preventScroll: true });
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus({ preventScroll: true });
      }
    };
    const onFocus = (e: FocusEvent) => {
      const target = e.target as Element;
      // body へ出る詳細シートにもフォーカスを渡す。
      if (!sheetRef.current?.contains(target) && !target.closest('[role="dialog"]')) {
        backRef.current?.focus({ preventScroll: true });
      }
    };
    document.addEventListener("focusin", onFocus);
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocus);
      opener?.focus({ preventScroll: true });
    };
  }, []);

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/30"
      data-testid="plan-overlay-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-label={t("plan.title")}
        data-testid="plan-overlay"
        className="plan-sheet forest-sheet w-full max-w-[40rem] h-[88dvh] rounded-t-[24px] flex flex-col bg-background"
        style={{
          transform: `translateY(${offset}px)`,
          transition: dragging ? "none" : "transform 240ms ease-out",
        }}
      >
        <header
          className="shrink-0 touch-none border-b border-border"
          data-testid="plan-sheet-header"
          onPointerDown={(e) => {
            if (
              (e.target as Element).closest("button, a, input, select, textarea") ||
              e.button > 0
            )
              return;
            drag.current = { id: e.pointerId, y: e.clientY, time: e.timeStamp };
            setDragging(true);
            e.currentTarget.setPointerCapture?.(e.pointerId);
          }}
          onPointerMove={(e) => {
            if (!drag.current || drag.current.id !== e.pointerId) return;
            setOffset(Math.max(0, e.clientY - drag.current.y));
          }}
          onPointerUp={(e) => {
            if (!drag.current || drag.current.id !== e.pointerId) return;
            const distance = Math.max(0, e.clientY - drag.current.y);
            const elapsed = e.timeStamp - drag.current.time;
            drag.current = null;
            setDragging(false);
            setOffset(0);
            if (
              distance >= 80 ||
              (distance > 0 && elapsed > 0 && distance / elapsed >= 0.5)
            )
              onClose();
          }}
          onPointerCancel={() => {
            drag.current = null;
            setDragging(false);
            setOffset(0);
          }}
        >
          <div aria-hidden className="mx-auto my-3 h-1 w-9 rounded-full bg-border" />
          <div className="px-4 pb-1">
            <PlanHeading
              controls={controls}
              as="p"
              editable={!controls.historical}
              route={route}
              onOpenRoute={onOpenRoute}
              trailing={<>
                {busy && (
                  <>
                    <Loader2
                      size={16}
                      className="animate-spin shrink-0 text-muted-foreground"
                      aria-hidden
                    />
                    <span role="status" className="sr-only" data-testid="plan-updating-status">
                      {t("plan.updating")}
                    </span>
                  </>
                )}
                <button
                  ref={backRef}
                  type="button"
                  onClick={onClose}
                  className="back-button shrink-0 inline-flex items-center gap-1 min-h-[44px] min-w-[44px] border border-input-border"
                  data-testid="plan-overlay-back"
                >
                  <X size={18} aria-hidden />
                  {t("plan.back_to_chat")}
                </button>
              </>}
            />
          </div>
        </header>
        {/* 地図・経路の操作・行程を 1 つのスクロール領域に入れる（地図は読み進めると
            上へ流れ、行程が全高を使える）。ヘッダーは固定。 */}
        <div
          className="flex-1 min-h-0 overflow-y-auto overscroll-contain"
          aria-busy={busy}
          data-testid="plan-scroll"
        >
          <div className="overlay-map">
            <MapBlock
              plan={plan}
              focus={link.focus}
              activeNo={link.activeNo}
              selectedLeg={link.selectedLeg}
              onClear={link.clear}
              onSelect={link.openDetail}
              className="overlay-map-canvas"
              route={route}
              routeOpen={routeOpen}
              routeDraft={routeDraft}
              onRouteAction={controls.historical ? undefined : action => routeSave.current?.(action)}
            />
          </div>
          {controls.error && <p role="alert" className="route-walk-note">{controls.error}</p>}
          <Itinerary
            controls={controls}
            onSave={onSave}
            saveState={saveState}
            snapshotId={snapshotId}
            conversationId={conversationId}
            clickToFocus
            activeNo={link.activeNo}
            detailNo={link.detailNo}
            onDetailChange={link.setDetailNo}
            onFocusCard={link.focusCard}
            onFocusLeg={link.focusLeg}
            selectedLeg={link.selectedLeg}
            registerCard={link.registerCard}
          />
        </div>
      </div>
    </div>,
    document.body,
  );
}

// ---------------------------------------------------------------------------
// スマホ: 会話の中の要約カード
// ---------------------------------------------------------------------------

// サーバの proposal_note は change_note の先頭文を24字で切ったもの。change_note が付いていて、その先頭文が
// proposal_note で始まるときは先頭文を使い（末尾の句点と括弧書きは落とす）、無いときは切れていそうなら「…」を足す。
const NOTE_LIMIT = 24;
function proposalNote(plan: Pick<PlanPayload, "proposal_note" | "change_note">): string {
  const note = (plan.proposal_note ?? "").trim();
  if (!note) return "";
  const first = (plan.change_note ?? "").split(/[。\n]|(?<=[.!?])\s/)[0]?.trim() ?? "";
  if (first.startsWith(note)) {
    const clean = first.replace(/[.。]$/, "").replace(/\s*[（(][^）)]*[）)]$/, "").replace(/[.。]$/, "").trim();
    return clean || first;
  }
  return [...note].length >= NOTE_LIMIT && !/[.。!?！？）)]$/.test(note) ? `${note}…` : note;
}

// 案カードの小見出し。サーバの違いの一言は先頭24字で切れ、好みの受け答え（「Got it — …」「…のですね」）が
// 入ることがある。受け答えのときは取り込んだ好みの名前（例：A quieter day）に置き換え、他は一言のまま。長さは CSS の省略記号に任せる。
export function proposalLabel(plan: Pick<PlanPayload, "proposal_no" | "proposal_note" | "change_note" | "plan_state">, lang: "ja" | "en"): string {
  const head = `${lang === "en" ? "Proposal " : "案"}${plan.proposal_no}`;
  const note = proposalNote(plan);
  if (!note) return head;
  const acknowledgement = lang === "en" ? /^(got it|understood|sure|okay|ok)\b/i.test(note) : /(のですね|ですね|承知しました|わかりました)/.test(note);
  if (!acknowledgement) return `${head} — ${note}`;
  const keys = plan.plan_state?.preferences ?? [];
  if (!keys.length) return head;
  const labels = keys.map(key => t(`preferences.${key}`));
  return `${head} — ${labels.join(lang === "en" ? ", " : "・")}`;
}

export function PlanSummaryCard({
  plan,
  onOpen,
  onAction,
  busy = false,
  animateRows = false,
}: {
  plan: PlanPayload;
  onOpen: () => void;
  onAction?: (a: PlanAction) => void;
  busy?: boolean;
  animateRows?: boolean;
}) {
  const { lang } = useLang();
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  let rowIndex = 0;
  // 行番号は描画ごとに同じ順序で割り当てる。復元や組み直しでは動かさない。
  const row = (className: string, style: CSSProperties = {}) =>
    !animateRows || reduced
      ? { className, style }
      : {
          className: className + " plan-row-in",
          style: {
            ...style,
            "--i": rowIndex++,
            "--fade": `${PLAN_ROW_FADE_MS}ms`,
            "--stagger": `${PLAN_ROW_STAGGER_MS}ms`,
            "--rows-max": `${PLAN_ROWS_MAX_MS}ms`,
          } as CSSProperties,
        };
  useImageManifest();
  const image = plan.slots
    .filter((slot) => slot.kind === "activity")
    .map((slot) => activityImage(slot.activity_id, slot.title))
    .find((image) => image !== null);
  const experiences = groupSlots(plan.slots).flatMap(g => g.items)
    .filter(s => s.kind === "activity" || (s.kind === "lunch" && !s.lunch?.packed && !!s.lunch?.experience)).slice(0, 5);
  if (plan.status === "no_plan") return <NoPlanDetails plan={plan} />;
  return (
    <section
      className="summary-card"
      aria-label={t("plan.summary")}
      data-testid="plan-summary"
    >
      {/* サムネイルは見出しの右端（行程の一覧を右に押さない。実機 2026-10-21） */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          {/* 計画80：案の番号と違いの一言は日付の上に小さく。日付・エリアの見出しはそのまま */}
          {plan.proposal_no && <p {...row("text-sm text-muted-foreground line-clamp-2")} data-testid="plan-proposal-label">
            {proposalLabel(plan, lang)}
          </p>}
          <p {...row("text-foreground font-bold font-sans", { fontSize: "18px" })}>
            {dateLabel(plan) ?? t("plan.title")}
            {plan.area?.name && `${lang === "ja" ? "・" : " · "}${plan.area.name}`}
          </p>
        </div>
        {image && (
          <img
            src={image.url}
            alt={image.alt}
            width={64}
            height={48}
            loading="lazy"
            className="shrink-0 rounded-[12px] object-cover"
          />
        )}
      </div>
      {/* 計画89：条件は見出しの下の 1 行（押すと一覧）。過去の案のカードには出さない */}
      {onAction && <ConditionSummary plan={plan} disabled={busy} onAction={onAction} />}
      <ul className="mt-2 flex flex-col gap-1 list-disc pl-5">
        {experiences.map(s => {
          const sentence = (s.experience || s.lunch?.experience || "").match(/^[^。.!?]+[。.!?]?/)?.[0]?.trim();
          return <li key={`${s.kind}-${s.no}`} {...row("text-body")}>
            {keepHyphenated(s.title)}{sentence && <span data-testid="slot-experience"> — {sentence}</span>}
          </li>;
        })}
      </ul>
      {(plan.departure || plan.return_leg) && <p {...row("mt-2 text-sm text-muted-foreground")}>
        {plan.departure && (lang === "ja" ? `${plan.departure.time} ${plan.departure.label}発` : <>{plan.departure.time} Depart {keepHyphenated(plan.departure.label)}</>)}
        {plan.departure && plan.return_leg && " → "}
        {plan.return_leg && (lang === "ja" ? `${plan.return_leg.time} 帰着` : `${plan.return_leg.time} Return`)}
      </p>}
      <button
        type="button"
        className="summary-open mt-3 self-start"
        onClick={onOpen}
        data-testid="plan-summary-open"
      >
        {t("plan.view_full")}
      </button>
    </section>
  );
}
