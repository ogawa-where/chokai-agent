import { Component, type ReactNode } from "react";
import { useLang } from "../lib/i18n";

export function MapFailure({ retry }: { retry: () => void }) {
  const { t } = useLang();
  return (
    <div role="alert" className="flex flex-col items-center justify-center gap-1 p-4 text-sm text-[var(--foreground)]">
      <p>{t("map.chunk_load_failed")}</p>
      <button type="button" onClick={retry} className="min-h-[44px] px-3 font-bold text-[var(--primary)]">
        {t("map.retry")}
      </button>
    </div>
  );
}

export class MapErrorBoundary extends Component<{ children: ReactNode; retry: () => void }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  override render() {
    return this.state.failed ? <MapFailure retry={this.props.retry} /> : this.props.children;
  }
}
