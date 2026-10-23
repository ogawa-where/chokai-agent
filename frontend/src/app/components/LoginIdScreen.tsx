// ログイン ID の表示（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。
//
// 登録の直後に発行された ID を大きく見せ、控えてもらう（アンケートにも書く）。
// コピーボタンは、navigator.clipboard があれば書き込み、無い（HTTP の携帯など）か
// 失敗したときは ID の文字を選択して「長押しでコピーできます」と出す。無反応にはしない
// （計画2 Review Focus 1）。
import { useRef, useState } from "react";

import { useLang } from "../lib/i18n";

type CopyState = "idle" | "copied" | "selected";

export function LoginIdScreen({
  loginId,
  onNext,
}: {
  loginId: string;
  onNext: () => void;
}) {
  const { t } = useLang();
  const idRef = useRef<HTMLParagraphElement>(null);
  const [copy, setCopy] = useState<CopyState>("idle");

  const selectId = () => {
    const el = idRef.current;
    const sel = window.getSelection();
    if (el && sel) {
      const range = document.createRange();
      range.selectNodeContents(el);
      sel.removeAllRanges();
      sel.addRange(range);
    }
    setCopy("selected");
  };

  const onCopy = async () => {
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(loginId);
        setCopy("copied");
        return;
      } catch {
        // 権限なしなど → 選択にフォールバック。
      }
    }
    selectId();
  };

  return (
    <div className="h-full overflow-y-auto bg-background px-5">
      <div className="mx-auto flex min-h-full w-full max-w-[400px] flex-col justify-center gap-4 py-10">
        <h1 className="text-foreground" style={{ fontSize: "24px" }}>
          {t("loginid.title")}
        </h1>
        <p className="text-foreground leading-relaxed" style={{ fontSize: "14px" }}>
          {t("loginid.keep")}
        </p>
        <p
          ref={idRef}
          data-testid="login-id"
          className="rounded-sm border border-border bg-card text-foreground px-4 py-6 text-center font-sans select-all selection:bg-primary-foreground selection:text-primary"
          style={{ fontSize: "28px", letterSpacing: "0.08em" }}
        >
          {loginId}
        </p>
        <button
          type="button"
          onClick={() => void onCopy()}
          className="rounded-[6px] border border-primary bg-card text-primary px-4 py-3"
          style={{ fontSize: "16px" }}
        >
          {t("loginid.copy")}
        </button>
        <p
          role="status"
          className="text-muted-foreground text-center"
          style={{ fontSize: "14px", minHeight: "1.25em" }}
        >
          {copy === "copied" && t("loginid.copied")}
          {copy === "selected" && t("loginid.long_press")}
        </p>
        <button
          type="button"
          onClick={onNext}
          className="rounded-[6px] bg-primary text-primary-foreground px-4 py-3"
          style={{ fontSize: "16px" }}
        >
          {t("loginid.next")}
        </button>
      </div>
    </div>
  );
}
