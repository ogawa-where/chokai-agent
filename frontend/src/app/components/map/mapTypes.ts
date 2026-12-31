// 地図の部品が共有する型。
import type { useLang } from "../../lib/i18n";

export type Translate = ReturnType<typeof useLang>["t"];
