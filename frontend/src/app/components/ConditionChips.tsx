import { ChevronDown, ChevronUp, Pencil } from "lucide-react";
import { getOrigins } from "../lib/route";
// 条件は項目名と値の丸いチップで示す。
import { useCallback, useEffect, useState } from "react";
import { useLang } from "../lib/i18n";
import { INTEREST_TAGS, dateLabel, interestLabel, type PlanAction, type PlanPayload } from "../lib/plan";
import { ConditionSheet, type ConditionKind } from "./ConditionSheet";

// 最新の返答に条件と編集の入口を置く。
export function ConditionChips({
  plan,
  disabled,
  onAction,
  resetKey,
  collapsed = false,
}: {
  collapsed?: boolean;
  resetKey?: string;
  plan: PlanPayload;
  disabled: boolean;
  onAction: (action: PlanAction) => void;
}) {
  const { t, lang } = useLang();
  const [expanded, setExpanded] = useState(false);
  const [open, setOpen] = useState<ConditionKind | null>(null);
  type Item = { key: string; value: string | number | boolean };
  const [draft, setDraft] = useState<Item[]>([]);
  const [originLabels, setOriginLabels] = useState<Record<string, string>>({});
  const draftOrigin = draft.find(item => item.key === "origin")?.value;
  useEffect(() => {
    if (typeof draftOrigin !== "string" || !draftOrigin.startsWith("ORG-")) return;
    let active = true;
    void getOrigins().then(origins => {
      if (active) setOriginLabels(Object.fromEntries(origins.map(origin => [origin.id, origin.label.replace(/「.*?」|『.*?』/g, "").trim()])));
    }, () => {});
    return () => { active = false; };
  }, [draftOrigin]);
  useEffect(() => { setDraft([]); setOpen(null); setExpanded(false); }, [plan, resetKey]);
  const saveDraft = (action: PlanAction) => {
    if (action.kind === "chip") { onAction(action); return; }
    const items = action.kind === "set_condition" ? [{ key: action.key, value: action.value }]
      : action.kind === "set_conditions" ? action.items : [];
    const identity = (item: Item) => item.key === "interest" ? `interest:${String(item.value).split(":")[0]}` : item.key;
    const editedKeys = open === "party" ? ["party_size", "youngest", "has_75plus", "wheelchair", "pets"] : open === "interest" ? ["interest"] : [];
    setDraft(old => [...old.filter(i => !editedKeys.includes(i.key) && !items.some(next => identity(next) === identity(i))), ...items]);
  };
  const draftLabel = (item: Item): string => {
    const v = item.value;
    if (item.key === "origin") {
      if (String(v).startsWith("here:")) return t("conditions.here");
      return originLabels[String(v)] ?? (plan.plan_state.origin?.ref === v ? plan.plan_state.origin.label : t("conditions.origin"));
    }
    if (item.key === "visit_date") {
      // 反映済みの表示（「10月26日（月）」／"Mon, Oct 26"）と同じ形にする
      const [y, m, d] = String(v).split("-").map(Number);
      const wd = Number.isFinite(y) ? "日月火水木金土"[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] : undefined;
      return dateLabel({ date: String(v), weekday_ja: wd }) ?? String(v);
    }
    if (item.key === "start_time" || item.key === "end_time") return typeof v === "number" ? `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}` : t("conditions.sunset");
    if (item.key === "party_size") return t("conditions.people", { n: Number(v) });
    if (item.key === "youngest") return t(`conditions.${v === "none" ? "adults" : v}` as Parameters<typeof t>[0]);
    if (item.key === "has_car") return t(v ? "conditions.available" : "conditions.no_car");
    if (item.key === "effort") return t(`conditions.${v}` as Parameters<typeof t>[0]);
    return String(v);
  };
  const close = useCallback(() => setOpen(null), []);
  const groups: { kind: ConditionKind; keys: string[] }[] = [
    { kind: "date", keys: ["visit_date"] },
    { kind: "origin", keys: ["origin", "return_trip"] },
    { kind: "time", keys: ["start_time", "end_time"] },
    {
      kind: "party",
      keys: ["party_size", "youngest", "has_75plus", "wheelchair", "pets"],
    },
    { kind: "car", keys: ["has_car"] },
    { kind: "effort", keys: ["effort"] },
    { kind: "interest", keys: ["interest", "interests"] },
  ];
  const priority =
    plan.status === "need_time"
      ? "time"
      : plan.status === "need_date" || plan.status === "day_over"
        ? "date"
        : null;
  groups.sort((a, b) => Number(b.kind === priority) - Number(a.kind === priority));
  // 要約もチップと同じ値を使い、下書きの表示も揃える。
  const groupValue = (group: typeof groups[number]) => {
    const pending = draft.filter(i => group.keys.includes(i.key));
    const assumptions = plan.assumptions.filter(a => group.keys.includes(a.key) && !pending.some(i => i.key === a.key));
    if (group.kind === "origin" && !pending.length && plan.plan_state.origin) {
      assumptions.splice(0);
      assumptions.push({ key: "origin", label: "", value_label: plan.plan_state.origin.kind === "here" ? t("conditions.here") : plan.plan_state.origin.label, inferred: false, options: [] });
    }
    assumptions.push(...pending.filter(i => i.key !== "interest" && i.key !== "return_trip").map(i => ({ key: i.key, label: "", value_label: draftLabel(i), inferred: false, options: [] })));
    if (group.kind === "interest" && pending.length) {
      assumptions.splice(0);
      const selected = INTEREST_TAGS.filter(tag => {
        const item = pending.find(i => String(i.value).split(":")[0] === tag.id);
        const original = plan.plan_state.interests[tag.id];
        return item ? !String(item.value).endsWith(":neutral") : original && original.mean > 0 && !original.avoid;
      });
      assumptions.push({ key: "interest", label: "", value_label: selected.map(tag => interestLabel(tag, lang)).join(lang === "en" ? ", " : "・"), inferred: false, options: [] });
    }
    const flags = {
      has_75plus: "conditions.senior",
      wheelchair: "conditions.wheelchair",
      pets: "conditions.pets",
    } as const;
    const flagLabels =
      group.kind === "party"
        ? (Object.keys(flags) as (keyof typeof flags)[])
            .filter((k) => (draft.find(i => i.key === k)?.value ?? plan.plan_state.conditions[k]?.value) === true)
            .map((k) => t(flags[k]))
        : [];
    const value = [
      ...assumptions
        .filter((a) => !(a.key in flags))
        .map((a) =>
          lang === "en" && a.key === "party_size" && /^\d+$/.test(a.value_label)
            ? `${a.value_label} ${a.value_label === "1" ? "person" : "people"}`
            : shortValue(a.key, a.value_label),
        ),
      ...flagLabels,
    ]
      .filter(Boolean)
      .join(
        group.kind === "time"
          ? lang === "en"
            ? " – "
            : "〜"
          : lang === "en"
            ? ", "
            : "・",
      );
    return { pending, value };
  };
  // 最初のプランでも「このプランの条件」を押すと畳める（研究者 2026-11-01）。畳んだあとは要約の1行から開き直す
  const [folded, setFolded] = useState(false);
  const isCollapsible = collapsed || folded;
  const isExpanded = !isCollapsible || expanded || draft.length > 0;
  const summary = [
    ...["date", "time", "party"].map(kind => groupValue(groups.find(g => g.kind === kind)!).value.replace(/ – /g, "–")),
    t((draft.find(i => i.key === "has_car")?.value ?? plan.plan_state.conditions.has_car.value) ? "conditions.summary_car" : "conditions.summary_no_car"),
  ].filter(Boolean).join(lang === "en" ? " · " : "・");
  return (
    <div data-testid="condition-chips">
      {/* 畳んだときは要約の1行、開いたときは見出しの1行。どちらも押すと切り替わる（2つ同時には出さない。2026-11-03） */}
      {isCollapsible && !isExpanded && <button type="button" className="condition-summary" aria-expanded={false}
        disabled={disabled} onClick={() => setExpanded(true)}>
        <span className="min-w-0">{t("conditions.summary", { v: summary })}</span>
        <ChevronDown aria-hidden="true" size={16} className="conditions-heading-icon" />
      </button>}
      {isExpanded && <>
      <button type="button" className="conditions-heading conditions-heading-toggle" aria-expanded={true}
        disabled={draft.length > 0}
        onClick={() => { setFolded(true); setExpanded(false); }}>
        {t("conditions.heading")}
        <ChevronUp aria-hidden="true" size={16} className="conditions-heading-icon" />
      </button>
      <div role="group" aria-label={t("conditions.title")} className="condition-pills">
        {groups.map((group) => {
          if (group.kind === "origin" && !plan.plan_state.origin && !draft.some(i => i.key === "origin")) return null;
          const { pending, value } = groupValue(group);
          const label = t(group.kind === "date" ? "conditions.label_date" : group.kind === "time" ? "conditions.label_time" : group.kind === "party" ? "conditions.size" : `conditions.${group.kind}`);
          const remainder = value.startsWith(label) ? value.slice(label.length).trimStart() : "";
          const displayValue = remainder || value;
          return (
            <button
              type="button"
              key={group.kind}
              disabled={disabled}
              data-kind={group.kind}
              aria-label={`${t(`conditions.${group.kind}`)}${value ? `：${value}` : ""}${pending.length ? t("conditions.pending_suffix") : ""}`}
              onClick={() => setOpen(group.kind)}
              className={`condition-pill ${pending.length ? "condition-pill-pending" : ""} disabled:opacity-50 ${priority === group.kind ? "font-bold" : ""}`}
            >
              <span className="condition-pill-label">{label}</span>
              {displayValue && <span className="condition-pill-value">{displayValue}</span>}
              <Pencil aria-hidden="true" size={12} className="condition-pill-icon" />
            </button>
          );
        })}
      </div>
      {/* 組み直すボタンは条件を変えたときだけ出す（説明の文と薄いボタンを常に置かない。2026-11-03） */}
      {draft.length > 0 && <button type="button" data-testid="conditions-rebuild"
        disabled={disabled}
        className="conditions-rebuild min-h-11 rounded-full bg-primary px-5 py-3 font-bold text-primary-foreground disabled:opacity-50"
        onClick={() => {
          const order = ["visit_date", "start_time", "end_time", "party_size", "youngest", "has_75plus", "wheelchair", "pets", "has_car", "effort", "interest"];
          onAction({ kind: "set_conditions", items: [...draft].sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key)) });
          // 下書きはここで消さない。組み直しに成功して新しいプランが届いたとき（上の plan の効果）にだけ消え、失敗したときは残る
        }}>{t("conditions.rebuild")}</button>}
      </>}
      {open && (
        <ConditionSheet
          kind={open}
          plan={plan}
          disabled={disabled}
          onClose={close}
          pending={draft}
          onAction={saveDraft}
        />
      )}
    </div>
  );
}

// チップの中では短く（「16:49（日の入り）まで」→「16:49」、「ふつう（山道を3〜5時間）」→「ふつう」）。
// 6つのチップがスマホ幅で5段になり、返答の本文を押し出していた（実機 2026-10-20）。長い説明はシートの中に残す。
function shortValue(key: string, label: string): string {
  if (key === "end_time")
    return label
      .replace(/^until\s+/i, "")
      .replace(/\s*\(sunset\)|（日の入り）/i, "")
      .replace(/まで$/, "");
  if (key === "effort") return label.replace(/\s*\([^)]*\)|（[^）]*）/g, "");
  return label;
}
