// ChatScreen のレイアウト計算とタイプライターの純粋関数（oc2026 ChatScreen.tsx から抽出）。
// DOM とタイマーから切り離してあるので、jsdom でも境界値をそのまま固定できる。

/** 最下部ボタンを出す距離。composer の高さより少し大きく取り、誤表示を防ぐ。 */
export const SCROLL_BOTTOM_THRESHOLD = 120;

/** 最後の発話を上端へ寄せるため、末尾に確保するスクロール余地を返す。 */
export function calculateChatTailSpacerHeight(
  containerClientHeight: number,
  topOffset: number,
  tailHeight: number,
): number {
  return Math.max(0, containerClientHeight - topOffset - tailHeight);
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
