import type { Boundaries } from "./areaMapLayers";
import { useLang } from "../../lib/i18n";

const SOURCE_NAMES_EN: Record<string, string> = {
  国土地理院: "GSI (Geospatial Information Authority of Japan)",
  "e-Stat 国勢調査（2020年）小地域境界データ": "e-Stat 2020 Census small-area boundaries",
  "国土地理院 標高タイル（dem, z=13）": "GSI elevation tiles",
};

// 地図の出典の一覧（OpenStreetMap と、境界データの出どころ）。
export function AreaSourcesLine({
  sources,
  lang,
}: {
  sources: Boundaries["sources"] | undefined;
  lang: string;
}): JSX.Element {
  return (
    <p className="text-sm">
      ©OpenStreetMap ·{" "}
      {sources?.map((source, i) => (
        <span key={source.url}>
          {i > 0 && " · "}
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer"
            title={lang === "en" ? (SOURCE_NAMES_EN[source.name] ?? source.name) : source.name}
          >
            {lang === "en" ? (SOURCE_NAMES_EN[source.name] ?? source.name) : source.name.split(" ")[0]}
          </a>
        </span>
      ))}
    </p>
  );
}

// エリアごとの選択ボタンの並び。
export function AreaToggles({
  features,
  selected,
  lang,
  toggle,
}: {
  features: Boundaries["features"] | undefined;
  selected: string[];
  lang: string;
  toggle: (id: string) => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <div className="area-map-toggles" role="group" aria-label={t("area.names")}>
      {features?.map(({ properties: { id, name_ja, name_en } }) => (
        <button
          type="button"
          key={id}
          className="area-map-toggle"
          aria-label={t(selected.includes(id) ? "area.remove" : "area.select", {
            name: lang === "en" ? name_en : name_ja,
          })}
          aria-pressed={selected.includes(id)}
          onClick={() => toggle(id)}
        >
          {lang === "en" ? name_en : name_ja}
        </button>
      ))}
    </div>
  );
}

// 本土と飛島の表示を切り替えるボタン。
export function AreaIslandButton({ islandView, onClick }: { islandView: boolean; onClick: () => void }): JSX.Element {
  const { t } = useLang();
  return (
    <button type="button" className="area-map-island" onClick={onClick}>
      {t(islandView ? "area.whole" : "area.island")}
    </button>
  );
}
