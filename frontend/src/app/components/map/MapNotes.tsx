// 地図の上の案内（位置が取れない・地図が読めない・出発点が範囲外）。
import { useLang } from "../../lib/i18n";

export function MapNotes({
  originOutside,
  tilesFailed,
  locationError,
  onRetryTiles,
  onShowWhole,
}: {
  originOutside: boolean;
  tilesFailed: boolean;
  locationError: boolean;
  onRetryTiles: () => void;
  onShowWhole: () => void;
}) {
  const { t } = useLang();
  return (
    <div className="plan-map-overlay">
      {locationError && (
        <div className="plan-map-note" role="status">
          {t("map.location_error")}
        </div>
      )}
      {tilesFailed && (
        <div className="plan-map-note" role="status">
          <span>{t("map.load_failed")}</span>
          <button type="button" className="plan-map-button" onClick={onRetryTiles}>
            {t("map.retry")}
          </button>
        </div>
      )}
      {originOutside && (
        <button type="button" className="plan-map-button plan-map-note" onClick={onShowWhole}>
          {t("map.show_whole")}
        </button>
      )}
    </div>
  );
}
