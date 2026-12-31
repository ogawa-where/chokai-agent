// 体験の詳細シート（注意・外す理由・リンク）と、その部品
import { activityImage, useImageManifest } from "../lib/images";
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { ExternalLink } from "lucide-react";
import { t, useLang } from "../lib/i18n";
import { REMOVE_REASONS, levelLabel, type Link, type Notice, type PlanAction, type Slot } from "../lib/plan";
import { BottomSheet } from "./BottomSheet";
// 既存の安全情報と外す理由を詳細シートに保つ。
export function ExtLink({ link, className }: { link: Link; className?: string }) {
  return (
    <a href={link.url} target="_blank" rel="noopener noreferrer" className={`plan-link ${className ?? ""}`}>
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
    <li className={`notice notice-${notice.level}`} data-testid="plan-notice" data-level={notice.level}>
      <div className="flex items-start gap-2">
        <LevelTag level={notice.level} />
        <div className="min-w-0 flex-1">
          <p className="text-foreground" style={{ fontSize: "0.875rem", lineHeight: 1.8 }}>
            {notice.what}
          </p>
          <p className="text-body" style={{ fontSize: "0.875rem", lineHeight: 1.8 }}>
            {notice.do}
          </p>
          {notice.why && (
            <details className="plan-why mt-0.5">
              <summary>{t("plan.why")}</summary>
              <p>{notice.why}</p>
            </details>
          )}
          {notice.link && (
            <p className="mt-0.5" style={{ fontSize: "0.875rem" }}>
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
      {shown.length > 0 && <ul className="flex flex-col gap-1.5">{shown.map(noticeEl)}</ul>}
      {folded.length > 0 && (
        <details className="plan-fold mt-1.5">
          <summary>
            {t(shown.length > 0 ? "plan.fold_other" : "plan.fold_all", {
              n: folded.length,
            })}
          </summary>
          <ul className="flex flex-col gap-1.5 mt-1.5">{folded.map(noticeEl)}</ul>
        </details>
      )}
    </div>
  );
}

const noticeEl = (n: Notice) => <NoticeItem key={n.rule_id} notice={n} />;

// 理由に合う条件（✓ の一覧）。
function ReasonFits({ fits }: { fits: { key: string; label: string }[] }) {
  return (
    <div className="mt-2">
      <p className="text-sm text-muted-foreground">{t("plan.reason_matches")}</p>
      <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-sm text-body" data-testid="plan-reason-fits">
        {fits.map((fit) => (
          <li key={fit.key} data-key={fit.key}>
            ✓ {fit.label}
          </li>
        ))}
      </ul>
    </div>
  );
}

// 登山の届け出の案内。
function TozanBox({ tozan }: { tozan: NonNullable<Slot["tozan"]> }) {
  return (
    <div className="tozan-box mt-2" data-testid="plan-tozan">
      <p className="text-foreground" style={{ fontSize: "0.875rem" }}>
        {t("plan.tozan")}
      </p>
      {tozan.note && (
        <p className="text-body" style={{ fontSize: "0.875rem" }}>
          {tozan.note}
        </p>
      )}
      <ul className="mt-1 flex flex-col gap-0.5" style={{ fontSize: "0.875rem" }}>
        {tozan.links.map((l) => (
          <li key={l.url}>
            <ExtLink link={l} />
          </li>
        ))}
      </ul>
    </div>
  );
}

// 公式ページと地図へのリンク。
function ActivityLinks({ slot }: { slot: Slot }) {
  if (!(slot.links.length > 0 || slot.maps_url)) return null;
  return (
    <div className="mt-2" style={{ fontSize: "0.875rem" }}>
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
        <a href={slot.maps_url} target="_blank" rel="noopener noreferrer" className="plan-link inline-block mt-1">
          {t("plan.gmaps")}
          <span className="sr-only">{t("plan.new_tab")}</span>
        </a>
      )}
      {slot.maps_url && slot.point?.label && (
        <span className="ml-1 text-muted-foreground">{t("paren", { x: slot.point.label })}</span>
      )}
    </div>
  );
}

// 外す理由の選択。
function RemovePicker({
  boxRef,
  slot,
  disabled,
  onAction,
  onClose,
}: {
  boxRef: RefObject<HTMLDivElement>;
  slot: Slot;
  disabled: boolean;
  onAction: (action: PlanAction) => void;
  onClose: () => void;
}) {
  return (
    <div
      ref={boxRef}
      className="remove-box mt-2"
      role="group"
      aria-label={t("plan.remove_reasons")}
      data-testid="plan-remove-reasons"
    >
      <p className="text-body" style={{ fontSize: "0.875rem" }}>
        {t("plan.remove_lead")}
      </p>
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {REMOVE_REASONS.map((r) => (
          <button
            key={r.reason}
            type="button"
            className="min-h-11 rounded-[12px] border border-destructive bg-card px-3 py-1 text-sm text-destructive hover:bg-destructive hover:text-destructive-foreground active:bg-destructive active:text-destructive-foreground disabled:opacity-50"
            disabled={disabled}
            onClick={() => {
              onClose();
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
        <button type="button" className="plan-chip is-small is-ghost" onClick={() => onClose()}>
          {t("plan.cancel")}
        </button>
      </div>
    </div>
  );
}

// 時間帯・所要・関心の見出し行。
function activityMeta(slot: Slot) {
  return [
    // 答えの場所カードから開くときは時刻が無い
    slot.start ? t("plan.range", { a: slot.start, b: slot.end }) : null,
    slot.duration_label,
    slot.interest_label,
  ].filter(Boolean);
}

function ActivityDetails({
  slot,
  disabled,
  onAction,
  readOnly = false,
}: {
  slot: Slot;
  disabled: boolean;
  onAction: (action: PlanAction) => void;
  readOnly?: boolean;
}) {
  const [removing, setRemoving] = useState(false);
  const removeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (disabled) setRemoving(false);
  }, [disabled]);

  // 理由のチップがスクロール領域の下に隠れないように寄せる。
  useEffect(() => {
    if (removing) removeRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [removing]);

  const meta = activityMeta(slot);
  return (
    <div className="sheet-details">
      <p className="text-muted-foreground text-sm">{meta.join(` ${t("sep")} `)}</p>
      {slot.reason && <p className="text-body text-sm mt-2">{slot.reason.text}</p>}
      {!!slot.reason?.fits?.length && <ReasonFits fits={slot.reason.fits} />}
      {slot.verdict === "check" && (
        <p className="text-body text-sm mt-2" data-testid="plan-verdict-detail">
          {t("plan.verdict_check")}
          {t("colon")}
          {t("plan.verdict_check_title")}
        </p>
      )}
      <div className="sheet-details-content">
        <NoticeList notices={slot.notices} label={t("plan.notices")} />

        {slot.access_notes.length > 0 && (
          <div className="mt-2">
            <p className="plan-section-label">{t("plan.access")}</p>
            <NoticeList notices={slot.access_notes} label={t("plan.access")} />
          </div>
        )}

        {slot.tozan?.required && <TozanBox tozan={slot.tozan} />}

        <div className="sheet-actions">
          <ActivityLinks slot={slot} />

          <div className="mt-3 flex flex-wrap items-center gap-2" hidden={readOnly}>
            <button
              type="button"
              className={`plan-action ${slot.pinned ? "is-on" : ""}`}
              aria-pressed={slot.pinned}
              aria-label={t(slot.pinned ? "plan.unpin_aria" : "plan.pin_aria", {
                title: slot.title,
              })}
              disabled={disabled}
              onClick={() =>
                onAction(
                  slot.pinned
                    ? { kind: "unpin", slot: slot.slot }
                    : { kind: "pin", slot: slot.slot, activity_id: slot.activity_id! },
                )
              }
            >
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
              {t("plan.remove")}
            </button>
          </div>

          {removing && !readOnly && (
            <RemovePicker
              boxRef={removeRef}
              slot={slot}
              disabled={disabled}
              onAction={onAction}
              onClose={() => setRemoving(false)}
            />
          )}
        </div>
      </div>
    </div>
  );
}

export function ActivitySheet({
  slot,
  busy = false,
  readOnly = false,
  lead,
  onAction,
  onClose,
}: {
  slot: Slot;
  busy?: boolean;
  readOnly?: boolean;
  /** 詳細の前に置く短い説明（答えの場所カードから開くとき）。 */
  lead?: ReactNode;
  onAction: (action: PlanAction) => void;
  onClose: () => void;
}) {
  useLang();
  useImageManifest();
  const image = activityImage(slot.activity_id, slot.title);
  return (
    <BottomSheet open placeTitle title={slot.title} onClose={onClose}>
      <div className="sheet-body">
        {image && (
          <figure className="mb-3">
            <img
              src={image.url}
              alt={image.alt}
              loading="lazy"
              className="activity-hero w-full aspect-[4/3] rounded-[16px] object-cover"
            />
          </figure>
        )}
        {lead}
        <ActivityDetails
          slot={slot}
          disabled={busy}
          readOnly={readOnly}
          onAction={(action) => {
            onAction(action);
            onClose();
          }}
        />
      </div>
    </BottomSheet>
  );
}
