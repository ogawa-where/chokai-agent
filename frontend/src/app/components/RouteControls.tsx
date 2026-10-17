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
import { Loader2 } from "lucide-react";

import type { RouteSearch } from "../lib/useRouteSearch";

/** 地図の上のボタン群と、選んでいる間の案内。 */
export function RouteControls({ route }: { route: RouteSearch }) {
  if (!route.enabled) return null;
  const { busy } = route;
  return (
    <div className="route-controls" data-testid="route-controls">
      <span className="route-controls-label" aria-hidden>
        ルートを出す
      </span>
      <div role="group" aria-label="ルートを出す" className="route-buttons">
        <button
          type="button"
          className="route-button"
          onClick={route.fromHere}
          disabled={busy}
        >
          現在地から
        </button>
        <button
          type="button"
          className="route-button"
          onClick={route.startPicking}
          disabled={busy}
          aria-pressed={route.picking}
        >
          地図をタップして選ぶ
        </button>
        <button
          type="button"
          className="route-button"
          onClick={route.fromStation}
          disabled={busy}
        >
          道の駅から
        </button>
      </div>
      {route.stationId && route.origins && (
        <div className="route-station mt-1.5 flex flex-wrap items-center gap-2">
          <label className="flex min-w-0 flex-1 items-center gap-2">
            <span className="text-muted-foreground" style={{ fontSize: "12px" }}>
              出発点
            </span>
            <select
              aria-label="出発点"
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
            この道の駅から出す
          </button>
        </div>
      )}
      {busy && (
        <p className="route-line flex items-center gap-1.5 text-muted-foreground" role="status">
          <Loader2 size={14} className="animate-spin" aria-hidden />
          {route.locating ? "現在地を確かめています…" : "道順を出しています…"}
        </p>
      )}
      {route.picking && route.hint && (
        <p className="route-line route-hint" role="status">
          {route.hint}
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
function stopName(no: number): string {
  if (no === 0) return "出発";
  return no >= 1 && no <= 20 ? String.fromCharCode(0x2460 + no - 1) : String(no);
}

/** 道順が出たときの区間の一覧と注記（§6.3）。地図の上のラベルの全文はここ。 */
export function RouteNotes({ route }: { route: RouteSearch }) {
  if (route.legs.length === 0) return null;
  return (
    <div className="route-notes" data-testid="route-notes">
      <ol aria-label="区間ごとの移動時間">
        {route.legs.map((l) => (
          <li key={`${l.from_no}-${l.to_no}`}>
            {stopName(l.from_no)} → {stopName(l.to_no)}{" "}
            <span className="text-foreground">
              車 約{Math.round(l.duration_s / 60)}分（渋滞・規制は含みません）
            </span>
          </li>
        ))}
      </ol>
      <ul className="mt-1">
        <li>※ 移動時間はプランの時間に含めていません</li>
      </ul>
    </div>
  );
}
