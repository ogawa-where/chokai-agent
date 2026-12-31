// 行程の1行（時刻と、体験・お昼・空きの札）。
import { keepHyphenated } from "../lib/nowrap";
import { activityImage, lunchImage } from "../lib/images";
import { useLang } from "../lib/i18n";
import {
  freeDuration,
  freeSlotTitle,
  hasLunchDetail,
  levelLabel,
  showLunchHours,
  type PlanAction,
  type Slot,
} from "../lib/plan";
import { ChevronRight } from "lucide-react";

type SlotImage = NonNullable<ReturnType<typeof activityImage>>;

// 行程の札に出す小さな写真（右端に寄せる）。
function SlotThumbnail({ image }: { image: SlotImage }) {
  return (
    <img
      src={image.url}
      alt={image.alt}
      width={64}
      height={48}
      loading="lazy"
      className="float-right ml-2 rounded-[12px] object-cover"
    />
  );
}

// 体験の札（押すと開閉し、地図のピンへ寄る）。
function ActivityCardButton({
  s,
  level,
  image,
  openNo,
  onToggle,
}: {
  s: Slot;
  level: ReturnType<typeof slotLevel>;
  image: SlotImage | null;
  openNo: number | null;
  onToggle: (no: number) => void;
}) {
  const { t } = useLang();
  return (
    <button
      type="button"
      className="slot-layout w-full text-left"
      aria-expanded={openNo === s.no}
      onClick={() => onToggle(s.no)}
    >
      <span className="slot-content">
        {/* サムネイルは右端（番号と本文の位置を画像の無いカードと揃える） */}
        {image && <SlotThumbnail image={image} />}
        <span className="block overflow-hidden">
          <span className="slot-title-row flex items-start gap-2">
            <span className="slot-title flex-1">{keepHyphenated(s.title)}</span>
            {level && (
              <span className={`level-tag level-${level}`} data-testid="plan-verdict">
                {levelLabel(level)}
              </span>
            )}
          </span>
          {s.experience && (
            <span className="slot-experience block text-sm text-muted-foreground" data-testid="slot-experience">
              {s.experience}
            </span>
          )}
          <span className="itinerary-range block text-sm text-muted-foreground">
            {t("plan.range", { a: s.start, b: s.end })}
          </span>
          {s.reason && (
            <span className={`itinerary-reason block text-sm text-body ${openNo === s.no ? "" : "line-clamp-2"}`}>
              {/* 開いたときは理由の全文（下の詳しい欄で同じ文を繰り返さない） */}
              {openNo === s.no ? s.reason.text : (s.reason.clauses?.[0] ?? s.reason.text)}
            </span>
          )}
          {s.free_note && (
            <span className="block free-note" data-testid="plan-free-note">
              {s.free_note}
            </span>
          )}
        </span>
      </span>
    </button>
  );
}

// お昼の札と、空き時間の札。
function LunchOrFreeCard({
  s,
  image,
  openNo,
  busy,
  readOnly,
  onAction,
  onToggle,
  onOpenDetails,
}: {
  s: Slot;
  image: SlotImage | null;
  openNo: number | null;
  busy: boolean;
  readOnly: boolean;
  onAction: (action: PlanAction) => void;
  onToggle: (no: number) => void;
  onOpenDetails: (no: number) => void;
}) {
  const { t } = useLang();
  return (
    <div className="slot-layout">
      <div className="slot-content">
        {image && s.kind !== "lunch" && <SlotThumbnail image={image} />}
        {s.kind === "lunch" ? (
          // お昼の札の名前を押しても、体験と同じく地図のピンへ寄る（まとまったピンの2番目）
          <button
            type="button"
            className="w-full text-left"
            aria-expanded={openNo === s.no}
            onClick={() => onToggle(s.no)}
          >
            {image && <SlotThumbnail image={image} />}
            <span className="slot-title block">{keepHyphenated(s.title)}</span>
            <span className="block text-sm text-muted-foreground">{t("plan.lunch_tag")}</span>
            {s.lunch && !s.lunch.packed && (
              <span className="block text-sm text-body">
                {s.lunch.experience && <span className="block">{s.lunch.experience}</span>}
                {s.lunch.food && <span className="block">{t("plan.lunch_food", { food: s.lunch.food })}</span>}
                {showLunchHours(s.lunch) && (
                  <span className="block">{t("plan.lunch_hours", { hours: s.lunch.hours! })}</span>
                )}
              </span>
            )}
          </button>
        ) : (
          <p className={s.kind === "free" ? "free-note" : "slot-title"}>
            {s.kind === "free" && s.free_minutes
              ? t("plan.free_duration", {
                  title: freeSlotTitle(s.title),
                  duration: freeDuration(s.free_minutes),
                })
              : keepHyphenated(s.title)}
          </p>
        )}
        <LunchDetails
          slot={s}
          busy={busy || readOnly}
          readOnly={readOnly}
          onAction={onAction}
          withoutSummary={s.kind === "lunch"}
        />
        {/* 詳しく見るは本文と選択肢の後に1行で（「お昼」の札の横に並ぶと読みにくい） */}
        {hasLunchDetail(s) && (
          <div className="timeline-details">
            <button type="button" className="plan-action" onClick={() => onOpenDetails(s.no)}>
              {t("timeline.details")}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

// 注意の重さ（中止・注意・要確認）。出さないときは null。
function slotLevel(s: Slot): "stop" | "caution" | "check" | null {
  const levels = [...s.notices, ...s.access_notes].map((n) => n.level);
  const level = levels.includes("stop")
    ? "stop"
    : levels.includes("caution")
      ? "caution"
      : // 判定だけの「確認」（当日の確認が必要です、の一般論）は印にしない。全カードに付いて印にならないため。詳細には「要確認」の1行を残す。
        levels.length || s.tozan?.required
        ? "check"
        : null;
  return level;
}

// 札の写真。体験は体験の写真、お昼の詳細があるときは店の写真。
function slotImage(s: Slot) {
  return s.kind === "activity"
    ? activityImage(s.activity_id, s.title)
    : hasLunchDetail(s)
      ? lunchImage(s.lunch?.spot_id, s.lunch?.name ?? s.title)
      : null;
}

export function TimelineSlotRow({
  s,
  openNo,
  busy,
  readOnly,
  onAction,
  registerCard,
  onToggle,
  onOpenDetails,
}: {
  s: Slot;
  openNo: number | null;
  busy: boolean;
  readOnly: boolean;
  onAction: (action: PlanAction) => void;
  registerCard?: (no: number, el: HTMLElement | null) => void;
  onToggle: (no: number) => void;
  onOpenDetails: (no: number) => void;
}) {
  const { t } = useLang();
  const level = slotLevel(s);
  const image = slotImage(s);
  const activity = s.kind === "activity" && !!s.activity_id;
  return (
    <div
      className="timeline-row"
      data-testid="timeline-row"
      data-kind={s.kind === "activity" ? "activity" : s.kind === "lunch" ? "lunch" : "free"}
      data-no={s.no}
    >
      <time>{s.start}</time>
      <div className="timeline-card-wrap">
        {(activity || s.kind === "lunch") && (
          <span className="timeline-dot" aria-hidden>
            {s.no}
          </span>
        )}
        <article
          ref={(el) => registerCard?.(s.no, el)}
          className={`itinerary-row ${activity || s.kind === "lunch" ? "slot-card" : "text-muted-foreground text-sm"} ${openNo === s.no ? "is-active" : ""}`}
          data-testid="plan-slot-card"
          data-no={s.no}
          data-slot={s.slot}
        >
          {activity ? (
            <ActivityCardButton s={s} level={level} image={image} openNo={openNo} onToggle={onToggle} />
          ) : (
            <LunchOrFreeCard
              s={s}
              image={image}
              openNo={openNo}
              busy={busy}
              readOnly={readOnly}
              onAction={onAction}
              onToggle={onToggle}
              onOpenDetails={onOpenDetails}
            />
          )}
          {activity && openNo === s.no && (
            <div className="timeline-details">
              {s.duration_label && <p>{t("timeline.duration", { d: s.duration_label })}</p>}
              {[...s.notices, ...s.access_notes].map((n, i) => (
                <p key={i}>
                  {n.what} {n.do}
                </p>
              ))}
              <button type="button" className="plan-action" onClick={() => onOpenDetails(s.no)}>
                {t("timeline.details")}
              </button>
            </div>
          )}
        </article>
      </div>
    </div>
  );
}

// お昼の選択肢と確認事項。
function LunchDetails({
  slot,
  busy,
  readOnly,
  onAction,
  withoutSummary = false,
}: {
  slot: Slot;
  busy: boolean;
  readOnly: boolean;
  onAction: (action: PlanAction) => void;
  withoutSummary?: boolean;
}) {
  const { t } = useLang();
  const lunch = slot.lunch;
  if (!lunch) return null;
  const choose = (index: number) => {
    if (!busy && !lunch.options[index]!.selected)
      onAction({
        kind: "set_condition",
        key: "lunch_position",
        value: lunch.options[index]!.position,
      });
  };
  return (
    <div className="flex flex-col gap-2 text-sm text-body">
      {slot.kind === "lunch" && !lunch.packed && !withoutSummary && (
        <>
          {lunch.experience && <p>{lunch.experience}</p>}
          {lunch.food && <p>{t("plan.lunch_food", { food: lunch.food })}</p>}
          {showLunchHours(lunch) && <p>{t("plan.lunch_hours", { hours: lunch.hours! })}</p>}
        </>
      )}
      {lunch.checks.map((check, i) => (
        <p key={i}>{check}</p>
      ))}
      {readOnly && !lunch.packed && <p>{t("plan.lunch_current")}</p>}
      {!readOnly && !lunch.packed && lunch.options.length >= 2 && (
        <div role="radiogroup" aria-label={t("plan.lunch_position")} className="flex flex-col gap-2">
          <p>{t("plan.lunch_position")}</p>
          {lunch.options.map((option, index) => (
            <button
              key={option.position}
              type="button"
              role="radio"
              aria-checked={option.selected}
              disabled={busy}
              tabIndex={option.selected || (!lunch.options.some((o) => o.selected) && index === 0) ? 0 : -1}
              className={`plan-action lunch-option w-full text-left min-h-[44px] ${option.selected ? "is-on" : ""}`}
              onClick={() => choose(index)}
              onKeyDown={(event) => {
                const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
                  ? 1
                  : ["ArrowLeft", "ArrowUp"].includes(event.key)
                    ? -1
                    : 0;
                if (!direction && event.key !== "Home" && event.key !== "End") return;
                event.preventDefault();
                const next =
                  event.key === "Home"
                    ? 0
                    : event.key === "End"
                      ? lunch.options.length - 1
                      : (index + direction + lunch.options.length) % lunch.options.length;
                event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[next]?.focus();
                choose(next);
              }}
            >
              <span>
                <span className="block">{option.label}</span>
                <span className="block text-sm text-muted-foreground">
                  {option.spot_name ?? t("plan.lunch_no_spot")}
                </span>
              </span>
              <span className="lunch-option-status">
                {t(option.selected ? "plan.lunch_current" : "plan.lunch_switch")}
                {!option.selected && <ChevronRight size={16} aria-hidden />}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
