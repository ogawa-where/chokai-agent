// 画面の言語の選び直しを、登録・ログイン・再読み込み・ログアウトをまたいで保つ。
//
// 言語は2か所にある：サーバの利用者設定（users.lang。/auth/me・ログインの応答で来る）と、この端末の記憶。
// 規則は「利用者が最後に選んだものが勝つ」：
//  - ログイン前に選んだ言語（トップの JA | EN）は端末にだけある。ログインでサーバの言語（登録時の既定）に上書きされないよう、
//    「まだサーバに送っていない選択」（pending）として残し、ログイン後にそれを使い、サーバへ送って pending を消す。
//  - pending が無ければサーバの値が勝つ（別の端末で選んだ言語に追いつく）。
//  - ログイン中の切り替え（UserMenu）はサーバに送れたあとの値を端末にも写す（pending なし）。
// 端末の記憶が使えなくても（プライベート窓など）動く：記憶は無いものとして扱う。
import { asLang, type Lang } from "./i18n";

const KEY = "chokai.lang";
const PENDING_KEY = "chokai.lang.pending";

export function readStoredLang(): Lang | null {
  try {
    return asLang(localStorage.getItem(KEY));
  } catch {
    return null;
  }
}

function readPending(): Lang | null {
  try {
    return localStorage.getItem(PENDING_KEY) === "1" ? readStoredLang() : null;
  } catch {
    return null;
  }
}

/** 選んだ言語を端末に残す。pending は「まだサーバに送っていない」。 */
export function rememberLang(lang: Lang, pending: boolean): void {
  try {
    localStorage.setItem(KEY, lang);
    if (pending) localStorage.setItem(PENDING_KEY, "1");
    else localStorage.removeItem(PENDING_KEY);
  } catch {
    /* 記憶できなくても画面の言語は替わる */
  }
}

/**
 * サーバの言語（/auth/me・ログインの応答）と端末の選択をそろえる。戻りは画面に使う言語。
 * 端末にサーバ未送信の選択があればそれを使い、送る（失敗したら pending のまま残して次の機会に送る）。
 */
export function reconcileLang(serverLang: unknown, send: (lang: Lang) => Promise<void>): Lang | null {
  const server = asLang(serverLang);
  const pending = readPending();
  if (pending) {
    if (pending !== server) {
      send(pending).then(
        () => rememberLang(pending, false),
        () => {
          /* 通信できなければ次のログインで送る */
        },
      );
    } else {
      rememberLang(pending, false);
    }
    return pending;
  }
  if (server) rememberLang(server, false);
  return server;
}
