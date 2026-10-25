import type { PlanPayload } from "../lib/plan";
// 「ルートを出す」（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §6.3）。
//
// 地図の上の3つのボタン：
// - 「現在地から」: getCurrentPosition。使えない（非対応・HTTP・拒否・10秒）ときはタップのモードへ
//   切り替えて「位置情報が使えないので、地図をタップして出発点を選んでください」（Review Focus 4）
// - 「地図をタップして選ぶ」: 地図のタップ → 出発点 → 道順
// - 「道の駅から」: GET /route/origins の先頭（道の駅象潟）を選んだ <select> と「この道の駅から出す」を
//   出す。押すまで送らない（開いただけの候補を events に残さない。最終レビュー Minor #5）
// 出発点が決まったら POST /route。線は表示だけ（移動時間はプランの時間に含めない。§6.1）。
// 取れなければサーバの1行（通信の失敗は「経路を取得できませんでした」）で、地図は直線のまま。
// 「線は目安です」は地図の下の MAP_CAPTION にあるので、ここでは移動時間の注記だけ。
// マイプラン（読み取り専用）でも使う（会話と snapshot の id は登録の行から）。
// 英語（計画6 Task 5）: 文は lib/i18n の辞書（「出発」→ "Start"、「車 約N分」→ "approx. N min by car"）。
// 道の駅の select と「この道の駅から出す」は 400px 未満で2行に分ける（英語のボタンが長く、候補名が切れる）。
import { Loader2 } from "lucide-react";

import { t, useLang } from "../lib/i18n";
import type { RouteSearch } from "../lib/useRouteSearch";

/** 地図の上のボタン群と、選んでいる間の案内。 */
export function RouteControls({ route }: { route: RouteSearch }) {
  const { t } = useLang();
  if (!route.enabled) return null;
  const { busy } = route;
  return (
    <div className="route-controls" data-testid="route-controls">
      {/* 設計書 2026-10-20 §5：手段を2択で示す。 */}
      <div className="route-buttons">
        {(["driving", "foot"] as const).map((mode) => (
          <button
            key={mode}
            type="button"
            className="route-button"
            aria-pressed={route.profile === mode}
            onClick={() => route.setProfile(mode)}
          >
            {t(mode === "foot" ? "route.mode_walk" : "route.mode_car")}
          </button>
        ))}
      </div>
      <span className="route-controls-label" aria-hidden>
        {t("route.title")}
      </span>
      <div role="group" aria-label={t("route.title")} className="route-buttons">
        <button
          type="button"
          className="route-button"
          onClick={route.fromHere}
          disabled={busy}
        >
          {t("route.here")}
        </button>
        <button
          type="button"
          className="route-button"
          onClick={route.startPicking}
          disabled={busy}
          aria-pressed={route.picking}
        >
          {t("route.tap")}
        </button>
        <button
          type="button"
          className="route-button"
          onClick={route.fromStation}
          disabled={busy}
        >
          {t("route.station")}
        </button>
      </div>
      {route.stationId && route.origins && (
        <div className="route-station mt-1.5 flex flex-wrap items-center gap-2">
          <label className="flex min-w-0 flex-1 items-center gap-2 max-[400px]:basis-full">
            <span className="text-muted-foreground" style={{ fontSize: "14px" }}>
              {t("route.origin")}
            </span>
            <select
              aria-label={t("route.origin")}
              value={route.stationId}
              disabled={busy}
              onChange={(e) => route.chooseStation(e.target.value)}
            >
              {route.origins.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="route-button"
            onClick={route.confirmStation}
            disabled={busy}
          >
            {t("route.confirm_station")}
          </button>
        </div>
      )}
      {busy && (
        <p
          className="route-line flex items-center gap-1.5 text-muted-foreground"
          role="status"
        >
          <Loader2 size={14} className="animate-spin" aria-hidden />
          {route.locating ? t("route.locating") : t("route.loading")}
        </p>
      )}
      {route.picking && route.hint && (
        <p className="route-line route-hint" role="status">
          {route.hint}
        </p>
      )}
      {route.warnings.includes("walk_long") && (
        <p className="route-line" role="status">
          {t("route.walk_long")}
        </p>
      )}
      {route.error && (
        <p className="route-line text-destructive" role="alert">
          {route.error}
        </p>
      )}
    </div>
  );
}

/** 区間の端の呼び名（0 は出発点、1以降はカードの番号の丸数字）。 */
function stopName(no: number, plan?: PlanPayload): string {
  if (plan?.slots.some(s => s.no === no && s.kind === "lunch" && s.point)) return t("plan.lunch_pin");
  if (no === 0) return t("route.start");
  return no >= 1 && no <= 20 ? String.fromCharCode(0x2460 + no - 1) : String(no);
}

/** 道順が出たときの区間の一覧と注記（§6.3）。地図の上のラベルの全文はここ。 */
export function RouteNotes({ route, plan }: { route: Pick<RouteSearch, "legs">; plan?: PlanPayload }) {
  const { t } = useLang();
  if (route.legs.length === 0) return null;
  return (
    <div className="route-notes" data-testid="route-notes">
      <ol aria-label={t("route.legs")}>
        {route.legs.map((l) => (
          <li key={`${l.from_no}-${l.to_no}`}>
            {stopName(l.from_no, plan)} → {stopName(l.to_no, plan)}{" "}
            <span className="text-foreground">
              {t(l.profile === "foot" ? "route.leg_label_walk" : "route.leg_full", {
                min: Math.round(l.duration_s / 60),
              })}
            </span>
          </li>
        ))}
      </ol>
      <ul className="mt-1">
        <li>※ {t("route.not_in_plan")}</li>
      </ul>
    </div>
  );
}
