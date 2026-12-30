import { AREA_IDS } from "../lib/areas";
import { keepHyphenated } from "../lib/nowrap";
import { ChevronLeft, ChevronRight } from "lucide-react";
// 条件は 1 行の要約で示し、押すと設定の一覧（縦の行）で直す（検索条件の要約バー→一覧の型）。
import { useCallback, useEffect, useRef, useState } from "react";
import { getOrigins } from "../lib/route";
import { useLang, type TKey } from "../lib/i18n";
import { INTEREST_TAGS, dateLabel, interestLabel, type PlanAction, type PlanPayload } from "../lib/plan";
import type { RouteSearch } from "../lib/useRouteSearch";
import { BottomSheet } from "./BottomSheet";
import { ConditionForm, type ConditionKind } from "./ConditionForm";

export type Item = { key: string; value: string | number | boolean | string[] };
// 人数の値の文（数だけ、または「4人」「4 people」「1 person」）。
const PARTY_COUNT = /^\d+\s*(人|people|person)?$/i;
const PARTY_KEYS = ["party_size", "youngest", "has_75plus", "wheelchair", "pets"];
const GROUPS: { kind: ConditionKind; keys: string[] }[] = [
  { kind: "areas", keys: ["areas"] },
  { kind: "date", keys: ["visit_date"] },
  { kind: "origin", keys: ["origin", "destination", "destination_same", "return_trip"] },
  { kind: "time", keys: ["start_time", "end_time"] },
  { kind: "party", keys: PARTY_KEYS },
  { kind: "car", keys: ["has_car"] },
  { kind: "effort", keys: ["effort"] },
  { kind: "interest", keys: ["interest", "interests"] },
];
const ORDER = [
  "areas",
  "origin",
  "destination",
  "destination_same",
  "return_trip",
  "visit_date",
  "start_time",
  "end_time",
  ...PARTY_KEYS,
  "has_car",
  "effort",
  "interest",
];
const FLAGS = {
  has_75plus: "conditions.senior",
  wheelchair: "conditions.wheelchair",
  pets: "conditions.pets",
} as const;

// 行の値と要約は同じ作り方にする（下書きがあればその値）。
function useConditionValues(plan: PlanPayload, draft: Item[]) {
  const { t, lang } = useLang();
  const [originLabels, setOriginLabels] = useState<Record<string, string>>({});
  const draftOrigin = draft.find((item) => item.key === "origin" || item.key === "destination")?.value;
  // 候補の名前（英語は name_en）。下書きの候補 ID と、英語で地点の名前を出すときだけ読む
  const needNames =
    (typeof draftOrigin === "string" && draftOrigin.startsWith("ORG-")) ||
    (lang === "en" && !!(plan.plan_state.origin?.ref || plan.plan_state.destination?.ref));
  useEffect(() => {
    if (!needNames) return;
    let active = true;
    void getOrigins().then(
      (origins) => {
        if (active)
          setOriginLabels(
            Object.fromEntries(
              origins.map((origin) => [
                origin.id,
                (lang === "en" && origin.name_en) || origin.label.replace(/「.*?」|『.*?』/g, "").trim(),
              ]),
            ),
          );
      },
      () => {},
    );
    return () => {
      active = false;
    };
  }, [needNames, lang]);
  const placeName = (point: NonNullable<PlanPayload["plan_state"]["origin"]>) =>
    point.kind === "here"
      ? t("conditions.here")
      : lang === "en" && point.ref
        ? (originLabels[point.ref] ?? point.label)
        : point.label;
  const draftLabel = (item: Item): string => {
    const v = item.value;
    if (item.key === "origin" || item.key === "destination") {
      if (String(v).startsWith("here:")) return t("conditions.here");
      return (
        originLabels[String(v)] ??
        (plan.plan_state.origin?.ref === v ? plan.plan_state.origin.label : t("conditions.origin"))
      );
    }
    if (item.key === "visit_date") {
      const [y, m, d] = String(v).split("-").map(Number);
      const wd = Number.isFinite(y) ? "日月火水木金土"[new Date(Date.UTC(y!, m! - 1, d)).getUTCDay()] : undefined;
      return dateLabel({ date: String(v), weekday_ja: wd }) ?? String(v);
    }
    if (item.key === "start_time" || item.key === "end_time")
      return typeof v === "number"
        ? `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`
        : t("conditions.sunset");
    if (item.key === "party_size") return t("conditions.people", { n: Number(v) });
    if (item.key === "youngest") return t(`conditions.${v === "none" ? "adults" : v}` as Parameters<typeof t>[0]);
    if (item.key === "has_car") return t(v ? "conditions.available" : "conditions.no_car");
    if (item.key === "effort") return t(`conditions.${v}` as Parameters<typeof t>[0]);
    return String(v);
  };
  const sep = lang === "en" ? ", " : "・";
  const originValue = () => {
    const pending = draft.find((i) => i.key === "origin");
    const origin = plan.plan_state.origin;
    if (!pending && !origin) return "";
    const start = pending ? draftLabel(pending) : placeName(origin!);
    const destination = plan.plan_state.destination;
    const same = (draft.find((i) => i.key === "return_trip")?.value ?? origin?.return_trip ?? true) !== false;
    const pendingDestination = draft.find((i) => i.key === "destination");
    if (pendingDestination) return t("conditions.route_one_way", { a: start, b: draftLabel(pendingDestination) });
    if (
      !draft.some((i) => i.key === "destination_same") &&
      !pending &&
      destination &&
      origin &&
      (destination.lat !== origin.lat || destination.lon !== origin.lon)
    )
      return t("conditions.route_one_way", { a: start, b: placeName(destination) });
    return t(same ? "conditions.route_round" : "conditions.route_from", { v: start });
  };
  // 体力の値（easy・normal・hard）。draft で変えていればそちら
  const effortValue = (): "easy" | "normal" | "hard" | null => {
    const v = draft.find((i) => i.key === "effort")?.value ?? plan.plan_state.conditions.effort?.value;
    return v === "easy" || v === "normal" || v === "hard" ? v : null;
  };
  const valueOf = (kind: ConditionKind) => {
    const group = GROUPS.find((g) => g.kind === kind)!;
    const pending = draft.filter((i) => group.keys.includes(i.key));
    if (kind === "areas") {
      const ids = (pending[0]?.value ?? plan.plan_state.conditions.areas?.value ?? []) as string[];
      return {
        pending,
        value: ids.length
          ? ids
              .flatMap((id) => {
                const area = AREA_IDS.find((area) => area === id);
                return area ? [t(`area.${area}`)] : [];
              })
              .join(sep)
          : t("conditions.areas_auto"),
      };
    }
    if (kind === "origin") return { pending, value: originValue() };
    if (kind === "interest") {
      const selected = INTEREST_TAGS.filter((tag) => {
        const item = pending.find((i) => String(i.value).split(":")[0] === tag.id);
        const original = plan.plan_state.interests[tag.id];
        return item ? !String(item.value).endsWith(":neutral") : original && original.mean > 0 && !original.avoid;
      });
      return { pending, value: selected.map((tag) => interestLabel(tag, lang)).join(sep) };
    }
    const labels = [
      ...plan.assumptions
        .filter((a) => group.keys.includes(a.key) && !pending.some((i) => i.key === a.key) && !(a.key in FLAGS))
        .map((a) => ({ key: a.key, label: a.value_label })),
      ...pending.filter((i) => !(i.key in FLAGS)).map((i) => ({ key: i.key, label: draftLabel(i) })),
    ]
      .sort((a, b) => ORDER.indexOf(a.key) - ORDER.indexOf(b.key))
      .map((a) =>
        a.key === "party_size" && PARTY_COUNT.test(a.label)
          ? // サーバーは組んだときの言語で文を作る（「4人」「4 people」）。画面の言語を切り替えても語が混ざらないよう、数から画面の辞書で出す
            lang === "en"
            ? `${parseInt(a.label, 10)} ${parseInt(a.label, 10) === 1 ? "person" : "people"}`
            : t("conditions.people", { n: parseInt(a.label, 10) })
          : a.key === "effort" && effortValue()
            ? t(`conditions.${effortValue()}` as TKey)
            : shortValue(a.key, a.label),
      );
    if (kind === "party")
      labels.push(
        ...(Object.keys(FLAGS) as (keyof typeof FLAGS)[])
          .filter((k) => (draft.find((i) => i.key === k)?.value ?? plan.plan_state.conditions[k]?.value) === true)
          .map((k) => t(FLAGS[k])),
      );
    return { pending, value: labels.filter(Boolean).join(kind === "time" ? (lang === "en" ? "–" : "〜") : sep) };
  };
  // 日付は見出しにあるので要約からは省く。
  const summaryParts = () => {
    const car = draft.find((i) => i.key === "has_car")?.value ?? plan.plan_state.conditions.has_car.value;
    const effort = valueOf("effort").value;
    const origin = plan.plan_state.origin;
    return [
      origin ? t("conditions.summary_origin", { v: placeName(origin) }) : "",
      (
        (draft.find((i) => i.key === "areas")?.value as string[] | undefined) ??
        plan.plan_state.conditions.areas?.value ??
        []
      ).length
        ? valueOf("areas").value
        : "",
      valueOf("time").value,
      valueOf("party").value.split(sep)[0]!,
      t(car ? "conditions.summary_car" : "conditions.summary_no_car"),
      effort ? t("conditions.summary_effort", { v: effort }) : "",
    ].filter(Boolean);
  };
  const summary = () => summaryParts().join(lang === "en" ? " · " : "・");
  return { valueOf, summary, summaryParts };
}

export interface RouteRowProps {
  /** 出発・到着の行を押したとき、プラン画面の経路シートで直す（無ければ一覧の中で直す）。 */
  onOpenRoute?: (save: (action: PlanAction) => void, pending: Item[]) => void;
  /** 移動手段（車・徒歩）の行。プラン画面だけ。 */
  route?: RouteSearch;
}

/**
 * 1 行の要約。押すと条件の一覧を開く。
 * - card：要約カードの見出しの下（行全体が押せる）
 * - header：プラン画面の見出しの下（右端に「変える」）
 * onAction が無ければ（過去の案・マイプラン）文だけを出す。
 */
/** 条件の要約は項目ごとのまとまりで折り返す。区切りの「・」は各項目の左に置き、行頭に来た分は枠の外へ隠す（行頭・行末に区切りが残らない）。 */
function ConditionItems({ parts }: { parts: string[] }) {
  const { lang } = useLang();
  return (
    <span className="condition-items">
      {parts.map((part, i) => (
        <span key={i} className="condition-item">
          {i > 0 && (
            <span className="condition-sep" aria-hidden="true">
              {lang === "en" ? " · " : "・"}
            </span>
          )}
          {keepHyphenated(part)}
        </span>
      ))}
    </span>
  );
}

export function ConditionSummary({
  plan,
  disabled,
  onAction,
  variant = "card",
  ...routeProps
}: RouteRowProps & {
  plan: PlanPayload;
  disabled: boolean;
  onAction?: (action: PlanAction) => void;
  variant?: "card" | "header";
}) {
  const { t, lang } = useLang();
  const { summary, summaryParts } = useConditionValues(plan, []);
  const [open, setOpen] = useState(false);
  const text = summary();
  if (!onAction)
    return text ? (
      <p className="condition-line condition-line-static" data-testid="condition-summary">
        <ConditionItems parts={summaryParts()} />
      </p>
    ) : null;
  return (
    <>
      <button
        type="button"
        className={`condition-line condition-line-${variant}`}
        data-testid="condition-summary"
        aria-haspopup="dialog"
        aria-label={`${t("conditions.heading")}${lang === "en" ? ": " : "："}${text}`}
        disabled={disabled}
        onClick={(e) => {
          e.currentTarget.focus({ preventScroll: true });
          setOpen(true);
        }}
      >
        <span className="condition-line-text">
          <ConditionItems parts={summaryParts()} />
        </span>
        {variant === "header" ? (
          <span className="condition-line-change" aria-hidden="true">
            {t("conditions.change")}
          </span>
        ) : (
          <ChevronRight size={16} aria-hidden="true" className="condition-line-icon" />
        )}
      </button>
      <ConditionList
        plan={plan}
        open={open}
        disabled={disabled}
        onAction={onAction}
        onClose={() => setOpen(false)}
        onResume={() => setOpen(true)}
        {...routeProps}
      />
    </>
  );
}

/** 条件の一覧（設定画面のような縦の行）。行を押すとその条件の選び方に替わり、「決定」で一覧へ戻る。 */
export function ConditionList({
  plan,
  open,
  disabled,
  onAction,
  onClose,
  onOpenRoute,
  route,
  onResume,
}: RouteRowProps & {
  plan: PlanPayload;
  open: boolean;
  disabled: boolean;
  onAction: (action: PlanAction) => void;
  onClose: () => void;
  onResume?: () => void;
}) {
  const { t } = useLang();
  const [draft, setDraft] = useState<Item[]>([]);
  const [view, setView] = useState<ConditionKind | null>(null);
  const { valueOf } = useConditionValues(plan, draft);
  // 組み直しに成功して新しいプランが届いたら下書きを消す。失敗したときは残す。
  useEffect(() => {
    setDraft([]);
    setView(null);
  }, [plan]);
  const submitted = useRef(false);
  const viewRef = useRef(view);
  viewRef.current = view;
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  // 閉じる（×・背景・Esc）：選び方の中なら一覧へ戻る。一覧なら下書きを捨てて閉じる（組み直しを押した後は残す）。
  const close = useCallback(() => {
    if (viewRef.current) {
      setView(null);
      return;
    }
    if (!submitted.current) setDraft([]);
    submitted.current = false;
    closeRef.current();
  }, []);
  const saveDraft = (action: PlanAction) => {
    if (action.kind === "chip") {
      onAction(action);
      return;
    }
    const items =
      action.kind === "set_condition"
        ? [{ key: action.key, value: action.value }]
        : action.kind === "set_conditions"
          ? action.items
          : [];
    const identity = (item: Item) =>
      item.key === "interest" ? `interest:${String(item.value).split(":")[0]}` : item.key;
    const edited = items.some((i) => ["origin", "destination", "destination_same"].includes(i.key))
      ? ["origin", "destination", "destination_same"]
      : view === "party"
        ? PARTY_KEYS
        : view === "interest"
          ? ["interest"]
          : [];
    setDraft((old) => [
      ...old.filter((i) => !edited.includes(i.key) && !items.some((next) => identity(next) === identity(i))),
      ...items,
    ]);
  };
  const rows = GROUPS.map((g) => g.kind).filter(
    (kind) => kind !== "origin" || plan.plan_state.origin || onOpenRoute || draft.some((i) => i.key === "origin"),
  );
  const label = (kind: ConditionKind) => t(`conditions.row_${kind}`);
  return (
    <BottomSheet open={open} title={view ? label(view) : t("conditions.heading")} onClose={close}>
      {view ? (
        <>
          <button type="button" className="condition-back" onClick={() => setView(null)}>
            <ChevronLeft size={20} aria-hidden="true" />
            {t("conditions.heading")}
          </button>
          <ConditionForm
            kind={view}
            plan={plan}
            disabled={disabled}
            pending={draft}
            onAction={saveDraft}
            onClose={() => setView(null)}
          />
        </>
      ) : (
        <>
          <ul className="condition-rows" data-testid="condition-list">
            {rows.map((kind) => {
              const { pending, value } = valueOf(kind);
              // 値の頭が項目名と同じなら省く（「車」の行に「車あり」→「あり」）。読み上げは元の値。ただし出発・到着の英語は「Start & finish: …」が二重になるので省く
              const rest = value.startsWith(label(kind))
                ? value.slice(label(kind).length).replace(/^[\s:：]+/, "")
                : "";
              const shown = rest || value || (kind === "origin" ? t("conditions.not_selected") : "—");
              return (
                <li key={kind}>
                  <button
                    type="button"
                    className="condition-row"
                    data-kind={kind}
                    disabled={disabled}
                    aria-label={`${label(kind)}：${(kind === "origin" && rest) || value || shown}${pending.length ? t("conditions.pending_suffix") : ""}`}
                    onClick={() => {
                      if (kind === "origin" && onOpenRoute) {
                        submitted.current = true;
                        close();
                        onOpenRoute((action) => {
                          saveDraft(action);
                          onResume?.();
                        }, draft);
                        return;
                      }
                      setView(kind);
                    }}
                  >
                    <span className="condition-row-label">{label(kind)}</span>
                    <span className={`condition-row-value${pending.length ? " condition-row-pending" : ""}`}>
                      {shown}
                    </span>
                    <ChevronRight size={18} aria-hidden="true" className="condition-row-icon" />
                  </button>
                </li>
              );
            })}
            {!!plan.plan_state.preferences?.length && (
              <li className="condition-row condition-row-static" data-testid="condition-preferences">
                <span className="condition-row-label">{t("preferences.heading")}</span>
                <span className="flex flex-wrap gap-2">
                  {plan.plan_state.preferences.map((key) => (
                    <span key={key} className="rounded-full bg-secondary px-3 py-1 text-sm text-secondary-foreground">
                      {t(`preferences.${key}`)}
                    </span>
                  ))}
                </span>
              </li>
            )}
            {route?.enabled && (
              <li className="condition-row condition-row-static">
                <span className="condition-row-label" id="condition-mode-label">
                  {t("conditions.row_mode")}
                </span>
                <span className="route-segments" role="radiogroup" aria-labelledby="condition-mode-label">
                  {(["driving", "foot"] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      role="radio"
                      aria-checked={route.profile === mode}
                      tabIndex={route.profile === mode ? 0 : -1}
                      onClick={() => route.setProfile(mode)}
                      onKeyDown={(event) => {
                        if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key))
                          return;
                        event.preventDefault();
                        const next =
                          event.key === "Home"
                            ? "driving"
                            : event.key === "End"
                              ? "foot"
                              : mode === "driving"
                                ? "foot"
                                : "driving";
                        route.setProfile(next);
                        const radios =
                          event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]');
                        radios?.[next === "driving" ? 0 : 1]?.focus();
                      }}
                    >
                      {t(mode === "foot" ? "route.mode_walk" : "route.mode_car")}
                    </button>
                  ))}
                </span>
              </li>
            )}
          </ul>
          {draft.length > 0 && (
            <button
              type="button"
              data-testid="conditions-rebuild"
              disabled={disabled}
              className="mt-5 min-h-11 w-full rounded-full bg-primary p-3 font-bold text-primary-foreground disabled:opacity-50"
              onClick={() => {
                onAction({
                  kind: "set_conditions",
                  items: [...draft].sort((a, b) => ORDER.indexOf(a.key) - ORDER.indexOf(b.key)),
                });
                submitted.current = true;
                close();
              }}
            >
              {t("conditions.rebuild")}
            </button>
          )}
        </>
      )}
    </BottomSheet>
  );
}

// 行の中では短く（「16:49（日の入り）まで」→「16:49」、「ふつう（山道を3〜5時間）」→「ふつう」）。
function shortValue(key: string, label: string): string {
  if (key === "end_time")
    return label
      .replace(/^until\s+/i, "")
      .replace(/\s*\(sunset\)|（日の入り）/i, "")
      .replace(/まで$/, "");
  if (key === "effort") return label.replace(/\s*\([^)]*\)|（[^）]*）/g, "");
  return label;
}
