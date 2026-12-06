import { Component, lazy, useState, type ComponentProps, type ReactNode } from "react";
import { useLang } from "../lib/i18n";

type MapProps = ComponentProps<typeof import("./PlanMap").default>;
type MapLoader = () => Promise<{ default: typeof import("./PlanMap").default }>;

function MapFailure({ retry }: { retry: () => void }) {
  const { t } = useLang();
  return <div role="alert" className="flex flex-col items-center justify-center gap-1 p-4 text-sm text-[var(--foreground)]">
    <p>{t("map.chunk_load_failed")}</p>
    <button type="button" onClick={retry} className="min-h-[44px] px-3 font-bold text-[var(--primary)]">{t("map.retry")}</button>
  </div>;
}

class MapErrorBoundary extends Component<{ children: ReactNode; retry: () => void }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  override render() {
    return this.state.failed ? <MapFailure retry={this.props.retry} /> : this.props.children;
  }
}

/** 再試行では失敗した lazy の Promise も作り直す。 */
export function createLazyMap(load: MapLoader) {
  const InitialMap = lazy(load);
  return function LazyMap(props: MapProps) {
    const [{ Map, attempt }, setMap] = useState(() => ({ Map: InitialMap, attempt: 0 }));
    return <MapErrorBoundary key={attempt} retry={() => setMap({ Map: lazy(load), attempt: attempt + 1 })}>
      <Map {...props} />
    </MapErrorBoundary>;
  };
}

export default createLazyMap(() => import("./PlanMap"));
