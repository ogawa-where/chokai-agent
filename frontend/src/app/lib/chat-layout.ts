// ChatScreen のレイアウト計算とタイプライターの純粋関数（oc2026 ChatScreen.tsx から抽出）。
// DOM とタイマーから切り離してあるので、jsdom でも境界値をそのまま固定できる。

/** 最下部ボタンを出す距離。composer の高さより少し大きく取り、誤表示を防ぐ。 */
export const SCROLL_BOTTOM_THRESHOLD = 120;

/** 固定ヘッダー（56px）の下へ発話をアンカーするための上端余白。 */
export const CHAT_ANCHOR_TOP_OFFSET = 68;

/** composer を実測できるまでの下端余白の既定値（composer 約112px＋余白16px）。 */
export const DEFAULT_COMPOSER_INSET = 128;

/** composer と会話ログのあいだに残す余白。 */
export const COMPOSER_GAP = 16;

/**
 * 最後の発話を上端へ寄せるため、末尾に確保するスクロール余地を返す。
 *
 * 送信した発話を「ヘッダー直下 = topOffset」に置くには、そこから下へ
 * `clientHeight - topOffset` 分の内容が要る。実際にある最終ターンの高さ
 * （tailHeight）と、composer が覆う下端（bottomInset。padding-bottom として
 * すでに内容高さに入っている分）を差し引いた残りがスペーサーの高さになる。
 * 応答が伸びて tailHeight が増えるほどスペーサーは縮み、最終ターンが画面を
 * 超えたところで 0 になる（＝スクロール余地の作り過ぎを防ぐ）。
 */
export function calculateChatTailSpacerHeight(
  containerClientHeight: number,
  topOffset: number,
  tailHeight: number,
  bottomInset = 0,
): number {
  return Math.max(0, containerClientHeight - topOffset - bottomInset - tailHeight);
}

/**
 * アンカリングのスクロール挙動。OS が「視差効果を減らす」設定なら即時に飛ばす
 * （WCAG 2.3.3 / prefers-reduced-motion）。
 */
export function resolveScrollBehavior(reducedMotion: boolean): ScrollBehavior {
  return reducedMotion ? "auto" : "smooth";
}

/** prefers-reduced-motion: reduce の現在値。matchMedia が無い環境では false。 */
export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** jsdom でも境界値を固定できるよう、最下部からの距離判定を DOM から分離する。 */
export function isFarFromChatBottom(
  scrollHeight: number,
  clientHeight: number,
  scrollTop: number,
  threshold = SCROLL_BOTTOM_THRESHOLD,
): boolean {
  return scrollHeight - clientHeight - scrollTop >= threshold;
}

/**
 * タイプライターの一回分（16ms tick）。
 *
 * oc2026 は固定 3字/tick だった。あちらのバックエンドは確定本文を40字ずつ流す
 * 疑似ストリームなので固定速度で破綻しなかったが、本システムはローカル LLM の
 * 実トークン出力で到着レートが大きく変動する。バッファが溜まるほど速く吐く
 * 適応式にして、追いつかない／追い越すの両方を避ける（06編 F7 / §4.2）。
 * `buffer.length / 8` は「約8tick（≒130ms）で溜まりを吐き切る」目安の調整弁。
 */
export function takeTypewriterStep(buffer: string, fast = false): [string, string] {
  const count = fast ? 24 : Math.max(3, Math.ceil(buffer.length / 8));
  return [buffer.slice(0, count), buffer.slice(count)];
}

/** 末尾の余白（chat-tail-spacer）を除いた高さ。余白だけが下に残っているときは「下に内容がある」と見なさない。 */
export function contentScrollHeight(container: HTMLElement): number {
  const spacer = container.querySelector<HTMLElement>('[data-testid="chat-tail-spacer"]');
  return container.scrollHeight - (spacer?.offsetHeight ?? 0);
}
