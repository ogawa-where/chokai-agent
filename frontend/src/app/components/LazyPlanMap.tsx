import { createLazyMap } from "../lib/lazyMap";

const LazyPlanMap = createLazyMap(() => import("./PlanMap"));
export default LazyPlanMap;
