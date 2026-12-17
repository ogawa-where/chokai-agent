// 最後に開いていた会話の id を、この端末に覚える（再読み込みで、空の新しい会話ではなくそこへ戻る）。
//
// サーバの「最新の会話」は last_at が新しいもの。「新しい相談」で作った空の会話は、過去の会話を開いても
// 最新のままなので、画面が開いていた会話を覚えておく。利用者ごとに分ける（同じ端末で別の人が使っても混ざらない）。
// 端末の記憶が使えなくても（プライベート窓など）動く：記憶は無いものとして扱い、最新の会話を開く。
const key = (loginId: string) => `chokai.conversation.${loginId}`;

export function readLastConversation(loginId: string): number | null {
  try {
    const n = Number(localStorage.getItem(key(loginId)));
    return Number.isInteger(n) && n > 0 ? n : null;
  } catch {
    return null;
  }
}

export function rememberLastConversation(loginId: string, id: number): void {
  try {
    localStorage.setItem(key(loginId), String(id));
  } catch {
    /* 覚えられなくても、会話は開ける */
  }
}
