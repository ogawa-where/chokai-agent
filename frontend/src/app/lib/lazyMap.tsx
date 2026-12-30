import { lazy, useState, type ComponentProps } from "react";
import { MapErrorBoundary } from "../components/MapErrorBoundary";

type MapProps = ComponentProps<typeof import("../components/PlanMap").default>;
type MapLoader = () => Promise<{ default: typeof import("../components/PlanMap").default }>;

/** 再試行では失敗した lazy の Promise も作り直す。 */
export function createLazyMap(load: MapLoader) {
  const InitialMap = lazy(load);
  return function LazyMap(props: MapProps) {
    const [{ Map, attempt }, setMap] = useState(() => ({ Map: InitialMap, attempt: 0 }));
    return (
      <MapErrorBoundary key={attempt} retry={() => setMap({ Map: lazy(load), attempt: attempt + 1 })}>
        <Map {...props} />
      </MapErrorBoundary>
    );
  };
}
