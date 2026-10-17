// 関心のオンボーディング（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.2）。
//
// 登録直後に1回だけ出す画面。関心8種のチップをいくつでも選び、「はじめる」で
// PUT /auth/interests に送る（サーバはチップの観測として inferred で保存する）。
// 0個でも進める：「あとで決める」は何も送らずに先へ（計画2 Review Focus 3）。
//
// 送るのは「はじめる」1回につき1回（送信中は無効、同じ tick の2回目は ref で止める）。
// サーバは呼ぶたびに観測を足すので、/onboarding を再読込してもう一度送ると観測が1回分
// 増える。§3.2 の関心は「推定」で正確な回数を数えるものではなく、会話の反応で動くので、
// これは受け入れる（バックエンドは変えない）。
import { useRef, useState } from "react";

import { AuthError, authErrorMessage, setInterests } from "../lib/auth";
import { INTEREST_TAGS, type InterestTag } from "../lib/plan";

export function OnboardingScreen({
  onDone,
  onAuthError,
}: {
  onDone: () => void;
  /** 401（セッション切れ）。App が /login へ戻す。 */
  onAuthError: () => void;
}) {
  const [selected, setSelected] = useState<ReadonlySet<InterestTag>>(new Set());
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);

  const toggle = (id: InterestTag) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const submit = async () => {
    if (inFlight.current || selected.size === 0) return;
    inFlight.current = true;
    setPending(true);
    setError(null);
    try {
      // 押した順ではなく一覧の順で送る。
      await setInterests(INTEREST_TAGS.map((t) => t.id).filter((id) => selected.has(id)));
      onDone();
    } catch (e) {
      if (e instanceof AuthError) onAuthError();
      else setError(authErrorMessage(e));
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto bg-background px-5">
      <div className="mx-auto flex min-h-full w-full max-w-[400px] flex-col justify-center gap-4 py-10">
        <h1 className="text-foreground" style={{ fontSize: "24px" }}>
          どんなことに関心がありますか？（いくつでも）
        </h1>
        <p className="text-muted-foreground leading-relaxed" style={{ fontSize: "14px" }}>
          気になるものを選んでください（あとで会話の中でも変えられます）
        </p>
        <div className="flex flex-wrap gap-2">
          {INTEREST_TAGS.map((t) => {
            const on = selected.has(t.id);
            return (
              <button
                key={t.id}
                type="button"
                aria-pressed={on}
                disabled={pending}
                onClick={() => toggle(t.id)}
                className={
                  "rounded-full border px-4 disabled:opacity-60 " +
                  (on
                    ? "border-transparent bg-surface-dark text-on-dark"
                    : "border-border text-foreground")
                }
                style={{ fontSize: "15px", minHeight: "44px" }}
              >
                {t.label}
              </button>
            );
          })}
        </div>
        <p className="text-muted-foreground" style={{ fontSize: "13px" }}>
          選んだ数：<span data-testid="selected-count">{selected.size}</span>
        </p>
        {error && (
          <p role="alert" className="text-destructive" style={{ fontSize: "13px" }}>
            {error}
          </p>
        )}
        <button
          type="button"
          onClick={() => void submit()}
          disabled={pending || selected.size === 0}
          className="rounded-full bg-surface-dark text-on-dark px-4 py-3 disabled:opacity-30"
          style={{ fontSize: "15px" }}
        >
          はじめる
        </button>
        <button
          type="button"
          onClick={onDone}
          disabled={pending}
          className="self-center py-2 text-muted-foreground underline disabled:opacity-60"
          style={{ fontSize: "13px", minHeight: "44px" }}
        >
          あとで決める
        </button>
      </div>
    </div>
  );
}
