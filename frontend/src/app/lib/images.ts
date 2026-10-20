import { useEffect, useSyncExternalStore } from "react";
import { t } from "./i18n";

let ids: ReadonlySet<string> = new Set();
let request: Promise<void> | undefined;
const listeners = new Set<() => void>();

/** Load once, including on failure: unavailable illustrations never block a plan. */
export function loadImageManifest(): Promise<void> {
  request ??= (async () => {
    try {
      const response = await fetch("/images/activities/manifest.json");
      if (!response.ok) return;
      const data: unknown = await response.json();
      if (!data || typeof data !== "object" || Array.isArray(data)) return;
      ids = new Set(
        Object.entries(data)
          .filter(
            ([id, entry]) =>
              /^ACT-[A-Za-z0-9-]+$/.test(id) &&
              entry &&
              typeof entry === "object" &&
              "alt" in entry &&
              typeof entry.alt === "string" &&
              !("ok" in entry && entry.ok === false),
          )
          .map(([id]) => id),
      );
      listeners.forEach((listener) => listener());
    } catch {
      // Static assets are optional; keep the existing text-only experience.
    }
  })();
  return request;
}

export function activityImage(
  id: string | null | undefined,
): { url: string; alt: string } | null {
  return id && ids.has(id)
    ? { url: `/images/activities/${id}.jpg`, alt: t("image.ai_generated") }
    : null;
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
const snapshot = () => ids;

export function useImageManifest(): void {
  useSyncExternalStore(subscribe, snapshot, snapshot);
  useEffect(() => {
    void loadImageManifest();
  }, []);
}
