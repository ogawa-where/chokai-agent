// ChatScreen の表示だけの小さな部品。state・effect は持たず、props だけで描く
// （文言の t は ChatScreen の useLang のものを props で受ける）。
import type { RefObject } from "react";
import { ArrowDown } from "lucide-react";
import { HomeForest } from "./HomeForest";
import type { TKey, useLang } from "../lib/i18n";

type Translate = ReturnType<typeof useLang>["t"];

// 質問の入口を選んだ後の例文。押すとそのまま送信する。
const QUESTION_EXAMPLES: TKey[] = ["chat.starter3", "chat.starter4", "chat.season_question"];

export function GreetingBlock({ t, showRidge }: { t: Translate; showRidge: boolean }) {
  return (
    <div className="empty-greeting w-full text-center">
      <HomeForest showRidge={showRidge}>
        <h1 className="text-foreground balanced-text font-bold" style={{ fontSize: "1.5rem" }}>
          {t("app.name")}
        </h1>
        <p
          className="empty-guidance mt-3 text-muted-foreground leading-[1.8] whitespace-pre-line balanced-text"
          style={{ fontSize: "1rem" }}
        >
          {t("chat.greeting")}
        </p>
        <p
          data-testid="empty-scope"
          className="empty-scope mt-2 text-muted-foreground leading-[1.7] balanced-text"
          style={{ fontSize: "0.875rem" }}
        >
          {t("chat.scope")}
        </p>
      </HomeForest>
    </div>
  );
}

export function StartersBlock({
  t,
  inputLocked,
  askMode,
  onPlanEntry,
  onAskEntry,
  onExample,
}: {
  t: Translate;
  inputLocked: boolean;
  askMode: boolean;
  onPlanEntry: () => void;
  onAskEntry: () => void;
  onExample: (text: string) => void;
}) {
  return (
    <div className="mt-8 w-full">
      <div className="starters" role="group" aria-label={t("chat.examples")}>
        <button className="starter" disabled={inputLocked} onClick={onPlanEntry}>
          <span>{t("chat.plan_entry")}</span>
          <span className="entry-description">{t("chat.plan_description")}</span>
        </button>
        <button className="starter" disabled={inputLocked} onClick={onAskEntry}>
          <span>{t("chat.ask_entry")}</span>
          <span className="entry-description">{t("chat.ask_description")}</span>
        </button>
      </div>
      {askMode && (
        <div className="question-examples" role="group" aria-label={t("chat.ask_entry")}>
          {QUESTION_EXAMPLES.map((key) => (
            <button key={key} className="starter" disabled={inputLocked} onClick={() => onExample(t(key))}>
              {t(key)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// 最新の会話を読めなかった（401 以外）。空の会話に見せず、読み直しを促す。
export function LoadFailedBlock({ t, onReload }: { t: Translate; onReload: () => void }) {
  return (
    <div className="flex flex-col items-center gap-3" data-testid="chat-load-failed">
      <p role="alert" className="text-muted-foreground" style={{ fontSize: "0.875rem" }}>
        {t("chat.load_failed")}
      </p>
      <button
        type="button"
        onClick={onReload}
        className="rounded-lg border border-border bg-card text-foreground px-4 py-2"
        style={{ fontSize: "0.875rem" }}
      >
        {t("chat.reload")}
      </button>
    </div>
  );
}

// 入力欄の上の「最下部へ」。矢印の下地（本文の文字に矢印が重ならないよう、背景色へ溶ける帯）つき。
export function ScrollBottomButton({
  t,
  scrollContainerRef,
}: {
  t: Translate;
  scrollContainerRef: RefObject<HTMLDivElement | null>;
}) {
  return (
    <>
      {/* 矢印の下地：本文の文字に矢印が重ならないよう、入力欄の上に背景色へ溶ける帯を重ねる */}
      <div
        aria-hidden="true"
        data-testid="chat-scroll-fade"
        className="pointer-events-none absolute bottom-full left-0 right-0 h-[80px] max-lg:group-focus-within/composer:hidden"
        style={{ background: "linear-gradient(to top, var(--background) 72%, transparent)" }}
      />
      <button
        type="button"
        onClick={() =>
          scrollContainerRef.current?.scrollTo({
            top: scrollContainerRef.current.scrollHeight,
            behavior: "smooth",
          })
        }
        aria-label={t("chat.scroll_bottom")}
        data-testid="chat-scroll-bottom"
        className="absolute bottom-[calc(100%+16px)] left-1/2 -translate-x-1/2 flex h-11 w-11 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--input-background)] text-foreground max-lg:group-focus-within/composer:hidden"
      >
        <ArrowDown size={18} />
      </button>
    </>
  );
}
