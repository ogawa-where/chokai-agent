// お昼の店の詳細シート
import { useLang } from "../lib/i18n";
import { lunchImage, useImageManifest } from "../lib/images";
import { showLunchHours, type Slot } from "../lib/plan";
import { ExtLink } from "./ActivitySheet";
import { BottomSheet } from "./BottomSheet";

export function LunchSheet({ slot, onClose }: { slot: Slot; onClose: () => void }) {
  const { t } = useLang();
  useImageManifest();
  const lunch = slot.lunch!;
  const image = lunchImage(lunch.spot_id, lunch.name ?? slot.title);
  return (
    <BottomSheet open placeTitle title={lunch.name ?? slot.title} onClose={onClose}>
      <div className="sheet-body sheet-details">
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
        {lunch.kind_label && <p className="text-sm text-muted-foreground">{lunch.kind_label}</p>}
        <p className="text-sm text-muted-foreground">{t("plan.range", { a: slot.start, b: slot.end })}</p>
        <div className="sheet-details-content text-sm text-body">
          {lunch.experience && (
            <section className="mt-3">
              <h3 className="plan-section-label">{t("plan.lunch_experience")}</h3>
              <p>{lunch.experience}</p>
            </section>
          )}
          {lunch.food && <p className="mt-3">{t("plan.lunch_food", { food: lunch.food })}</p>}
          {showLunchHours(lunch) && <p className="mt-3">{t("plan.lunch_hours", { hours: lunch.hours! })}</p>}
          {lunch.closed && (
            <section className="mt-3">
              <h3 className="plan-section-label">{t("plan.lunch_closed")}</h3>
              <p>{lunch.closed}</p>
            </section>
          )}
          {lunch.checks.length > 0 && (
            <section className="mt-3">
              <h3 className="plan-section-label">{t("plan.lunch_checks")}</h3>
              <ul>
                {lunch.checks.map((check, i) => (
                  <li key={i}>{check}</li>
                ))}
              </ul>
            </section>
          )}
          <ul className="mt-3">
            {lunch.links?.map((link) => (
              <li key={link.url}>
                <ExtLink link={link} />
              </li>
            ))}
          </ul>
          {slot.maps_url && (
            <p className="mt-2">
              <ExtLink link={{ url: slot.maps_url, label: t("plan.gmaps") }} />
              {slot.point?.label && (
                <span className="ml-1 text-muted-foreground">{t("paren", { x: slot.point.label })}</span>
              )}
            </p>
          )}
        </div>
      </div>
    </BottomSheet>
  );
}
