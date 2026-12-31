// 出発地・到着地の選び方（現在地・登山口・道の駅・検索・地図をタップ）。
import { useLang } from "../lib/i18n";
import type { RouteOrigin } from "../lib/plan";
import { PlaceSearch } from "./PlaceSearch";

const kinds = ["trailhead", "michinoeki"];

export function RouteFieldPicker({
  field,
  fieldName,
  locating,
  origins,
  onCurrentLocation,
  onSave,
  onTapMap,
}: {
  field: "origin" | "destination";
  fieldName: string;
  locating: boolean;
  origins: RouteOrigin[];
  onCurrentLocation: () => void;
  onSave: (value: string) => void;
  onTapMap: () => void;
}) {
  const { t, lang } = useLang();
  const en = lang === "en";
  const groupName = (kind: string) =>
    kind === "trailhead" ? (en ? "Trailheads" : "登山口") : en ? "Roadside stations" : "道の駅";
  return (
    <section aria-label={fieldName}>
      <button className="route-choice" disabled={locating} onClick={onCurrentLocation}>
        {en ? "current location" : "現在地"}
      </button>
      <div className="route-candidates">
        {kinds.map((kind) => {
          const list = origins.filter((o) => o.kind === kind);
          return (
            list.length > 0 && (
              <section key={kind}>
                <h3>{groupName(kind)}</h3>
                {list.map((o) => (
                  <button key={o.id} className="route-choice" style={{ minHeight: 44 }} onClick={() => onSave(o.id)}>
                    <span>{en ? o.name_en || o.id : o.label}</span>
                    <small>{groupName(kind)}</small>
                  </button>
                ))}
              </section>
            )
          );
        })}
      </div>
      <PlaceSearch key={field} onSelect={(p) => onSave(p.id)} />
      <button className="route-choice" onClick={onTapMap}>
        {t("route.tap")}
      </button>
    </section>
  );
}
