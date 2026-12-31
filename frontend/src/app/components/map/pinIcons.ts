// 地図のピンの見た目（札・出発の札・経路の線の書式）と、フォーカスの控え・戻し。
import { t } from "../../lib/i18n";
import { PIN_OVERLAP, PIN_SIZE, distanceMeters } from "../../lib/pinGroups";
import { L } from "./leafletRuntime";

// 地図の表示範囲の余白（上・左）。左は 44px のズームボタンの列（左端 10px から）に番号のピンが隠れないよう、列の幅＋ピンの半径＋余白ぶん取る。
export const MAP_PAD_TOP_LEFT: [number, number] = [72, 64];

export const routeStyle = () => ({
  color: getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() || "#2F6A4A",
  weight: 5,
  opacity: 0.85,
  interactive: false,
  // 暗い画面では地図（明るい地を少し落としただけ）の上で淡い緑の線が沈むので、CSS で濃い緑にする。
  className: "route-line",
});

/** 出発地と同じ敷地（約 300m 以内。区間の「同じ場所」と同じ距離）の札は、Start の後ろに隠れないよう横に並べる。 */
export const BESIDE_ORIGIN_METERS = 300;
const BESIDE_GAP = 4;

export function besideOriginOf(
  origin: { lat: number; lon: number } | null | undefined,
  p?: { lat: number; lon: number },
) {
  return !!(p && origin && distanceMeters(p, origin) <= BESIDE_ORIGIN_METERS);
}

export function originIcon(beside = false) {
  return L.divIcon({
    className: "plan-pin plan-pin-origin",
    html: `<span>${t("route.start")}</span>`,
    iconSize: [48, 28],
    // 同じ敷地に札があるときは、Start を地点の左へ寄せる（札は右へ）。
    iconAnchor: [beside ? 48 + BESIDE_GAP : 24, 34],
  });
}

const PIN_HEIGHT = 38;

const escapeAttr = (v: string) =>
  v.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function pinIcon(
  nos: number[],
  activeNo: number | null | undefined,
  lunchNos: number[],
  pulse?: number,
  titleOf?: (no: number) => string,
  beside = false,
) {
  const active = activeNo != null && nos.includes(activeNo);
  // 丸い札を1つずつ。同じ場所の札は少し重ねて並べる（PIN_SIZE / PIN_OVERLAP は CSS と合わせる）。
  const width = PIN_SIZE + (nos.length - 1) * (PIN_SIZE - PIN_OVERLAP);
  return L.divIcon({
    className: `plan-pin${active ? " is-active" : ""}`,
    html: `<span class="plan-pin-body${active && pulse != null ? ` plan-pin-pulse-${pulse % 2}` : ""}">${nos.map((no) => `<span class="plan-pin-number${lunchNos.includes(no) ? " is-lunch" : ""}${activeNo === no ? " is-selected" : ""}" data-no="${no}"${nos.length > 1 ? ` tabindex="0" role="button" aria-label="${escapeAttr(`${no} ${titleOf?.(no) ?? ""}`.trim())}"` : ""}>${no}</span>`).join("")}</span>`,
    iconSize: [width, PIN_HEIGHT],
    iconAnchor: [beside ? -BESIDE_GAP : width / 2, PIN_HEIGHT],
  });
}

/** 地図の中でフォーカスが当たっている番号（札・まとめた札のどちらでも）。無ければ null。 */
export function focusedPinNo(container: HTMLElement | null): number | null {
  const el = document.activeElement as HTMLElement | null;
  if (!container || !el || !container.contains(el)) return null;
  const number = el.closest?.(".plan-pin-number");
  const holder = number ?? el.querySelector?.(".plan-pin-number");
  const no = Number(holder?.getAttribute("data-no"));
  return holder && Number.isFinite(no) ? no : null;
}

/** 作り直したあとの同じ番号の札へフォーカスを戻す（まとめが解けて単独になった札はピン本体へ）。 */
export function restorePinFocus(container: HTMLElement | null, no: number | null) {
  if (no == null || !container) return;
  const el = container.querySelector<HTMLElement>(`.plan-pin-number[data-no="${no}"]`);
  const target = el?.hasAttribute("tabindex") ? el : el?.closest<HTMLElement>(".plan-pin");
  target?.focus({ preventScroll: true });
}
