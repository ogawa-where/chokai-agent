// 描画の例外 1 つで画面全体が真っ白にならないための境界。
// アプリ全体（読み込み直す・ログアウト）と、部分（吹き出し・プランのカード・プランのシート）に置く。
import { Component, type ReactNode } from "react";
import { logout } from "../lib/auth";
import { useLang } from "../lib/i18n";

type BoundaryProps = { children: ReactNode; fallback: ReactNode; resetKey?: string | number | null };

class Boundary extends Component<BoundaryProps, { failed: boolean; resetKey: BoundaryProps["resetKey"] }> {
  override state = { failed: false, resetKey: this.props.resetKey };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  // resetKey が変わったら（会話の切り替え・吹き出しの本文の更新）もう一度描く。壊れたままを引きずらない
  static getDerivedStateFromProps(
    props: BoundaryProps,
    state: { failed: boolean; resetKey: BoundaryProps["resetKey"] },
  ) {
    return props.resetKey === state.resetKey ? null : { failed: false, resetKey: props.resetKey };
  }
  override componentDidCatch(error: unknown) {
    console.error("render failed", error);
  }
  override render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function AppCrash() {
  const { t } = useLang();
  const reload = () => window.location.reload();
  const leave = async () => {
    try {
      await logout();
    } catch {
      /* ログアウトできなくても読み込み直す */
    }
    reload();
  };
  return (
    <div role="alert" className="flex h-full flex-col items-center justify-center gap-4 bg-background px-5 text-center">
      <p className="text-foreground font-bold" style={{ fontSize: "1.25rem" }}>
        {t("crash.title")}
      </p>
      <p className="text-muted-foreground" style={{ fontSize: "0.875rem" }}>
        {t("crash.hint")}
      </p>
      <button
        type="button"
        onClick={reload}
        className="min-h-11 rounded-full bg-primary px-6 py-3 text-primary-foreground"
      >
        {t("crash.reload")}
      </button>
      <button type="button" onClick={() => void leave()} className="plan-chip inline-flex items-center px-4">
        {t("chat.logout")}
      </button>
    </div>
  );
}

function PartCrash() {
  const { t } = useLang();
  return (
    <p role="status" className="text-muted-foreground" style={{ fontSize: "0.875rem" }}>
      {t("crash.part")}
    </p>
  );
}

export function AppErrorBoundary({ children }: { children: ReactNode }) {
  return <Boundary fallback={<AppCrash />}>{children}</Boundary>;
}

export function PartErrorBoundary({ children, resetKey }: { children: ReactNode; resetKey?: string | number | null }) {
  return (
    <Boundary fallback={<PartCrash />} resetKey={resetKey}>
      {children}
    </Boundary>
  );
}
